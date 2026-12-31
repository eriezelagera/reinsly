"""Shared layout and verification for the independently installed macOS companion."""
import datetime as dt
import hashlib
import os
from pathlib import Path
import plistlib
import re
import stat
import subprocess
import sys

INSTALL = Path("/Library/ReinslyApproval")
NAME = "ReinslyApproval"
APP = INSTALL / (NAME + ".app")
FILES = {"binary": "Contents/MacOS/" + NAME, "info": "Contents/Info.plist",
         "provision": "Contents/embedded.provisionprofile",
         "resources": "Contents/_CodeSignature/CodeResources"}
ENV = {"PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "LC_ALL": "C"}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def checkout_path(path):
    """Resolve spelling via the opened directory, including case-insensitive aliases."""
    path = path.resolve(strict=True)
    if sys.platform != "darwin":
        return path
    import fcntl
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        raw = fcntl.fcntl(fd, fcntl.F_GETPATH, bytes(1024)).split(b"\0", 1)[0]
        physical = Path(os.fsdecode(raw))
        require(physical.is_absolute() and os.path.samestat(os.fstat(fd), physical.stat()),
                "Ambiguous checkout path")
        return physical
    finally:
        os.close(fd)


def admin_path(path, directory=False):
    info = path.lstat()
    require((stat.S_ISDIR(info.st_mode) if directory else
             stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
            and info.st_uid == 0 and not info.st_mode & 0o022 and not os.access(path, os.W_OK),
            "Unprotected approval installation")


def profile_path(directory, checkout):
    """A directory at the old gate's file path also blocks a checkout downgrade."""
    for entry in directory.iterdir():
        if re.fullmatch("[0-9a-fA-F]{64}", entry.name):
            require(stat.S_ISDIR(entry.lstat().st_mode),
                    "Unversioned installation requires administrator migration")
    container = directory / sha(os.fsencode(checkout))
    if os.path.lexists(container):
        admin_path(container, True)
    return container / "v1.json"


def metadata(identifier):
    require(re.fullmatch(r"[A-Za-z][A-Za-z0-9-]*(?:\.[A-Za-z0-9-]+)+", identifier),
            "Expected an explicit reverse-DNS app identifier")
    return dict(CFBundleExecutable=NAME, CFBundleName=NAME, CFBundleIdentifier=identifier,
                CFBundlePackageType="APPL", CFBundleVersion="1", CFBundleShortVersionString="1.0",
                LSMinimumSystemVersion="15.0", LSUIElement=True)


def entitlements(team, identifier):
    require(re.fullmatch("[A-Z0-9]{10}", team), "Invalid team")
    return {"com.apple.application-identifier": team + "." + identifier,
            "com.apple.developer.team-identifier": team}


def validate_profile(profile, team, identifier):
    claims = profile["Entitlements"]
    require(profile["TeamIdentifier"] == [team] and profile.get("ProvisionsAllDevices") is True
            and any(p in ("OSX", "macOS") for p in profile["Platform"])
            and all(claims.get(k) == v for k, v in entitlements(team, identifier).items())
            and not claims.get("com.apple.security.get-task-allow"),
            "Expected a matching, explicit Developer ID profile")
    expires = profile["ExpirationDate"].replace(tzinfo=dt.timezone.utc)
    require(expires > dt.datetime.now(dt.timezone.utc), "Expired provisioning profile")
    return str(int(expires.timestamp()))


def run(*command):
    return subprocess.run(command, check=True, capture_output=True, env=ENV, cwd="/",
                          timeout=120).stdout


def provisioning(path, team, identifier, identity=None):
    # CMS fields are consistency checks. macOS enforces entitlement authorization.
    decoded = plistlib.loads(run("/usr/bin/security", "cms", "-D", "-i", path))
    if identity is not None:
        # Match the certificate selector accepted by codesign, not a trust check.
        require(any(hashlib.sha1(cert, usedforsecurity=False).hexdigest().upper() == identity
                    for cert in decoded["DeveloperCertificates"]), "Certificate absent from profile")
    return validate_profile(decoded, team, identifier)


def layout(app, installed):
    require(app.name == NAME + ".app" and app.resolve(strict=True) == app, "Invalid app path")
    if installed:
        require(app == APP, "Unexpected installed path")
        admin_path(INSTALL.parent, True)
        admin_path(INSTALL, True)
    expected = {"": {"Contents"}, "Contents": {"Info.plist", "MacOS", "embedded.provisionprofile",
                                              "_CodeSignature"},
                "Contents/MacOS": {NAME}, "Contents/_CodeSignature": {"CodeResources"}}
    for part, names in expected.items():
        path = app / part
        require(stat.S_ISDIR(path.lstat().st_mode) and {p.name for p in path.iterdir()} == names,
                "Unexpected bundle layout")
        if installed:
            admin_path(path, True)
    for part in FILES.values():
        path = app / part
        info = path.lstat()
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "Linked bundle file")
        if installed:
            admin_path(path)
    require(os.access(app / FILES["binary"], os.X_OK), "Companion is not executable")


def verify(app, team, identifier, *, installed=True):
    layout(app, installed)
    require(plistlib.loads((app / FILES["info"]).read_bytes()) == metadata(identifier),
            "Wrong bundle metadata")
    expected = entitlements(team, identifier)
    # Apple Developer ID Application certificate, with the exact team and identifier.
    requirement = (f'=anchor apple generic and identifier "{identifier}" and '
                   f'certificate leaf[subject.OU] = "{team}" and '
                   'certificate leaf[field.1.2.840.113635.100.6.1.13] exists')
    run("/usr/bin/codesign", "--verify", "--strict", "--all-architectures", "-R", requirement, app)
    claims = plistlib.loads(run("/usr/bin/codesign", "-d", "--entitlements", "-", "--xml", app))
    require(claims == expected, "Unexpected code signing entitlements")
    status = subprocess.run(["/usr/bin/codesign", "-dvvv", app], env=ENV, capture_output=True,
                            timeout=15, check=True).stderr
    require(re.search(rb"flags=0x[0-9a-f]+\([^)]*\bruntime\b", status), "Hardened runtime required")
    expiry = provisioning(app / FILES["provision"], team, identifier)
    return dict(team=team, identifier=identifier, expires=expiry,
                **{key: sha((app / part).read_bytes()) for key, part in FILES.items()})


def installed_binary(profile):
    pins = verify(APP, profile["team"], profile["identifier"])
    require(all(profile[k] == v for k, v in pins.items()), "Installed bundle changed")
    return APP / FILES["binary"]
