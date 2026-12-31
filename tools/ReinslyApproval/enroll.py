"""Build the companion and stage enrollment records. Never install or elevate."""
import argparse
import json
import os
from pathlib import Path
import plistlib
import re
import secrets
import stat
import subprocess
import sys

SOURCE = Path(__file__).resolve().parent
sys.path.insert(0, str(SOURCE.parents[1] / "scripts"))
import approval_bundle as bundle
from approval_bundle import APP, ENV, FILES, INSTALL, admin_path, require, run


def confirm(message):
    require(sys.stdin.isatty() and sys.stdout.isatty(), "Human terminal required")
    require(input(message + " [y/N] ").strip().lower() == "y", "Cancelled")


def private_folder(path):
    require(path.is_absolute() and path.resolve() == path, "Use an absolute, unlinked output path")
    parent = bundle.checkout_path(path.parent)
    require(parent == path.parent and not parent.is_relative_to(bundle.checkout_path(SOURCE.parents[1]))
            and not any(os.path.lexists(p / ".git") for p in (parent, *parent.parents)),
            "Keep output outside checkouts and use the physical parent spelling")
    path.mkdir(mode=0o700)


def write(path, data):
    with path.open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def build(out, identifier):
    info = bundle.metadata(identifier)
    private_folder(out)
    app = out / APP.name
    (app / "Contents/MacOS").mkdir(parents=True)
    write(app / FILES["info"], plistlib.dumps(info))
    run("/usr/bin/xcrun", "swiftc", "-swift-version", "6", "-warnings-as-errors", "-O",
        "-target", "arm64-apple-macos15.0", SOURCE / "Decision.swift", SOURCE / "Companion.swift",
        "-o", app / FILES["binary"])
    return app


def package(args):
    identity = args.identity.upper()
    require(re.fullmatch("[A-F0-9]{40}", identity), "Use a signing certificate SHA-1 identifier")
    claims = bundle.entitlements(args.team, args.identifier)
    require(stat.S_ISREG(args.profile.lstat().st_mode), "Expected a regular provisioning profile")
    app = build(args.out, args.identifier)
    profile = app / FILES["provision"]
    write(profile, args.profile.read_bytes())
    bundle.provisioning(profile, args.team, args.identifier, identity)
    ents = args.out / "entitlements.plist"
    write(ents, plistlib.dumps(claims))
    confirm(f"Sign {app} for {args.team}.{args.identifier} with {identity}?")
    run("/usr/bin/codesign", "--force", "--sign", identity, "--timestamp", "--options", "runtime",
        "--entitlements", ents, app)
    pins = bundle.verify(app, args.team, args.identifier, installed=False)
    write(args.out / "pins.json", json.dumps(pins, sort_keys=True).encode())
    print("Verified package. Compare the protected pins before preparing enrollment.")


def binding(record):
    keys = ("binary", "checkout", "epoch", "exclusive", "expires", "identifier",
            "info", "provision", "resources", "team", "uid")
    require(set(record) == set(keys) | {"key"} and all(isinstance(v, str)
            and re.fullmatch("[ -~]{1,512}", v) for v in record.values()), "Invalid enrollment fields")
    return bundle.sha(("Reinsly enrollment v1\n" + "\n".join(f"{k}={record[k]}" for k in keys)).encode())


def policy_path(checkout):
    require(checkout.is_absolute() and bundle.checkout_path(checkout) == checkout and checkout.is_dir()
            and (checkout / ".git").is_dir() and not (checkout / ".git").is_symlink()
            and re.fullmatch("[ -~]{1,512}", str(checkout)), "Use the canonical isolated Git checkout")
    admin_path(INSTALL.parent, True)
    admin_path(INSTALL, True)
    return bundle.profile_path(INSTALL, checkout)


def load_private(path):
    for item in (path.parent, path):
        info = item.lstat()
        require(item.resolve(strict=True) == item and info.st_uid == os.getuid()
                and not info.st_mode & 0o077, "Expected private administrator files")
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "Unexpected state file")
    return json.loads(path.read_bytes())


def prepare(args):
    target = policy_path(args.checkout)
    require(args.uid > 0 and args.uid == args.checkout.stat().st_uid, "Wrong owner UID")
    require(not os.path.lexists(target), "Existing enrollment. Stop for administrator recovery")
    pins = load_private(args.package / "pins.json")
    require(pins == bundle.verify(APP, pins["team"], pins["identifier"]), "Installed package mismatch")
    record = dict(pins, checkout=str(args.checkout), uid=str(args.uid), key="pending",
                  epoch=secrets.token_hex(32), exclusive="verified")
    token = binding(record)
    confirm(f"Verified owner UID {args.uid}, device, isolated checkout {args.checkout} and exclusive fingers?")
    private_folder(args.out)
    write(args.out / "pending.json", json.dumps(record, sort_keys=True).encode())
    print("Pending profile ID", token)
    print("Administrator destination", target)


def pending(checkout):
    target = policy_path(checkout)
    admin_path(target)
    record = json.loads(target.read_bytes())
    require(record["checkout"] == str(checkout) and record["key"] == "pending"
            and record["exclusive"] == "verified" and re.fullmatch("[a-f0-9]{64}", record["epoch"]),
            "Expected an administrator-provisioned pending profile")
    return record, binding(record), bundle.installed_binary(record)


def enroll(args):
    record, token, binary = pending(args.checkout)
    require(record["uid"] == str(os.getuid()), "Run in the owner's login session")
    require(token == args.binding, "Unexpected administrator profile")
    confirm(f"Verified profile {token} for {args.checkout}. Begin Touch ID enrollment?")
    payload = json.dumps(dict(checkout=str(args.checkout), binding=token)).encode()
    reply = subprocess.run([str(binary), "enroll"], env=ENV, cwd="/", input=payload,
                           stdout=subprocess.PIPE, timeout=300, check=True).stdout
    require(re.fullmatch(token.encode() + rb" [a-f0-9]{64}\n", reply), "Ambiguous response. Stop")
    print("Confirmed profile and public fingerprint", reply.decode().strip())


def finalize(args):
    original = load_private(args.state / "pending.json")
    current, token, _ = pending(args.checkout)
    require(current == original and token == args.binding, "Stale or changed pending enrollment")
    require(re.fullmatch("[a-f0-9]{64}", args.fingerprint), "Invalid public fingerprint")
    confirm(f"Independently matched profile {token} and fingerprint {args.fingerprint} in the native window?")
    write(args.state / "active.json", json.dumps(dict(original, key=args.fingerprint),
                                                sort_keys=True).encode())
    print("Active record staged. Administrator must recheck the pending record before atomic replacement.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for action in ("build", "package", "prepare", "enroll", "finalize"):
        p = sub.add_parser(action)
        if action in ("build", "package", "prepare"):
            p.add_argument("--out", required=True, type=Path)
        if action in ("build", "package"):
            p.add_argument("--identifier", required=True)
        if action in ("prepare", "enroll", "finalize"):
            p.add_argument("--checkout", required=True, type=Path)
        if action in ("enroll", "finalize"):
            p.add_argument("--binding", required=True)
        if action == "package":
            p.add_argument("--team", required=True)
            p.add_argument("--identity", required=True)
            p.add_argument("--profile", required=True, type=Path)
        if action == "prepare":
            p.add_argument("--package", required=True, type=Path)
            p.add_argument("--uid", required=True, type=int)
        if action == "finalize":
            p.add_argument("--state", required=True, type=Path)
            p.add_argument("--fingerprint", required=True)
    args = parser.parse_args()
    require(sys.platform == "darwin" and os.getuid() != 0 and os.geteuid() == os.getuid(),
            "Use a non-root macOS login session")
    os.umask(0o077)
    if args.action == "build":
        print("Compile check only. Do not install", build(args.out, args.identifier))
    else:
        {"package": package, "prepare": prepare, "enroll": enroll, "finalize": finalize}[args.action](args)


if __name__ == "__main__":
    try:
        main()
    except (OSError, EOFError, ValueError, KeyError, TypeError, AttributeError, plistlib.InvalidFileException,
            subprocess.SubprocessError) as error:
        reason = str(error) if type(error) is ValueError else type(error).__name__
        sys.exit("Stopped. Reconcile before retrying. " + reason)
