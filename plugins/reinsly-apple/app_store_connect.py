"""Read selected App Store Connect metadata for one app. No automatic actions."""

import argparse
from base64 import urlsafe_b64encode
from contextlib import contextmanager
import ctypes
import errno
from http.client import HTTPSConnection
import json
import os
from pathlib import Path
import pwd
import re
import ssl
import stat
import subprocess
import sys
import time


def require(ok):
    if not ok:
        raise ValueError("Invalid Apple credentials or incomplete evidence")


def require_no_acl(fd):
    """On macOS a missing extended ACL on an open descriptor reports ENOENT."""
    require(sys.platform == "darwin")
    libc = ctypes.CDLL("/usr/lib/libSystem.B.dylib", use_errno=True)
    libc.acl_get_fd_np.argtypes = [ctypes.c_int, ctypes.c_int]
    libc.acl_get_fd_np.restype = ctypes.c_void_p
    ctypes.set_errno(0)
    acl = libc.acl_get_fd_np(fd, 0x100)  # ACL_TYPE_EXTENDED in sys/acl.h
    if acl:
        libc.acl_free(ctypes.c_void_p(acl))
        raise ValueError("Extended ACL on private Apple configuration")
    require(ctypes.get_errno() == errno.ENOENT)


@contextmanager
def private(parent, name, directory=False):
    """Open one owned component without following links or blocking on FIFOs."""
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    fd = os.open(name, flags | (os.O_DIRECTORY if directory else 0), dir_fd=parent)
    try:
        info = os.fstat(fd)
        require(info.st_uid == os.getuid() and not info.st_mode & 0o077)
        require_no_acl(fd)
        if not directory:
            require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and 0 < info.st_size <= 4096)
        yield fd
    finally:
        os.close(fd)


def unique(pairs):
    require(len(pairs) == len(dict(pairs)))
    return dict(pairs)


def openssl(fd, *args, data=b""):
    """Use the system signer with an inherited descriptor and no interactive password prompt."""
    os.lseek(fd, 0, os.SEEK_SET)
    return subprocess.run(
        ["/usr/bin/openssl", *args, f"/dev/fd/{fd}"], input=data, pass_fds=(fd,),
        env={"PATH": os.defpath, "OPENSSL_CONF": os.devnull}, cwd="/",
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=5, check=True,
    ).stdout


@contextmanager
def credentials():
    """Resolve team metadata from the account home, never from the project or its environment."""
    require(os.geteuid() == os.getuid() != 0)
    home = Path(pwd.getpwuid(os.getuid()).pw_dir)
    with private(None, home / ".appstoreconnect", True) as root:
        with private(root, "reinsly.json") as source:
            config = json.loads(os.read(source, 4097), object_pairs_hook=unique)
        require(set(config) == {"ASC_KEY_ID", "ASC_ISSUER_ID"})
        kid, issuer = config["ASC_KEY_ID"], config["ASC_ISSUER_ID"]
        require(re.fullmatch("[A-Z0-9]{10}", kid))
        require(re.fullmatch(r"(?i)[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", issuer))
        with private(root, "private_keys", True) as keys, private(keys, f"AuthKey_{kid}.p8") as fd:
            public = openssl(fd, "pkey", "-passin", "pass:", "-pubout", "-outform", "DER", "-in")
            # SubjectPublicKeyInfo for an uncompressed prime256v1 point.
            require(len(public) == 91 and public.startswith(bytes.fromhex(
                "3059301306072a8648ce3d020106082a8648ce3d03010703420004")))
            yield kid, issuer, fd


def jose_signature(der):
    """Convert the system signer's two DER INTEGERs to the 64-byte ES256 wire format."""
    require(8 <= len(der) <= 72 and der[:2] == bytes([0x30, len(der) - 2]))
    pos, result = 2, b""
    for _ in range(2):
        require(pos + 2 <= len(der) and der[pos] == 2)
        size = der[pos + 1]
        pos += 2
        require(1 <= size <= 33 and pos + size <= len(der))
        number = int.from_bytes(der[pos:pos + size], "big", signed=True)
        require(0 < number < 1 << 256)
        result += number.to_bytes(32, "big")
        pos += size
    require(pos == len(der))
    return result


def encode(data):
    return urlsafe_b64encode(data).rstrip(b"=")


def authorization(auth, path):
    """Generate a fresh two-minute team token for exactly one GET."""
    kid, issuer, fd = auth
    now = int(time.time())
    header = dict(alg="ES256", kid=kid, typ="JWT")
    claims = dict(iss=issuer, iat=now, exp=now + 120, aud="appstoreconnect-v1", scope=["GET " + path])
    message = b".".join(encode(json.dumps(part).encode()) for part in (header, claims))
    signature = openssl(fd, "dgst", "-sha256", "-passin", "pass:", "-sign", data=message)
    return "Bearer " + (message + b"." + encode(jose_signature(signature))).decode("ascii")


def read(auth, path):
    """Contact Apple's API directly. Never follow a redirect or return a service error body."""
    require(re.fullmatch(r"/v1/[a-zA-Z0-9/?.=&_,\[\]-]+", path) and ".." not in path)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    # Explicit macOS roots avoid the inherited OpenSSL trust-store overrides.
    context.load_verify_locations(cafile="/etc/ssl/cert.pem")
    connection = HTTPSConnection("api.appstoreconnect.apple.com", timeout=20, context=context)
    try:
        connection.request("GET", path, headers={"Authorization": authorization(auth, path)})
        response = connection.getresponse()
        require(response.status == 200)
        length = response.length
        require(length is None or 0 < length <= 4_000_000)
        payload = response.read(4_000_001)
        require(len(payload) <= 4_000_000 and length in (None, len(payload)))
        return json.loads(payload, object_pairs_hook=unique)
    finally:
        connection.close()


def identity(row, kind):
    require(isinstance(row, dict) and row.get("type") == kind and isinstance(row.get("id"), str)
            and re.fullmatch("[A-Za-z0-9_-]{1,128}", row["id"]))
    return row["id"]


def document(page):
    """Validate the common response envelope before using a resource or its relationships."""
    require(isinstance(page, dict) and "errors" not in page and "data" in page)
    require(isinstance(page.get("links", {}), dict) and isinstance(page.get("meta", {}), dict))
    require(isinstance(page.get("included", []), list))
    require(isinstance(page.get("meta", {}).get("paging", {}), dict))
    return page["data"]


def has_more(page):
    """Recognize either pagination signal without following service-provided URLs."""
    paging = page.get("meta", {}).get("paging", {})
    signals = (page.get("links", {}).get("next"), paging.get("nextCursor"))
    for value in signals:
        require(value is None or (isinstance(value, str) and value.strip()))
    return any(signals)


def rows(page, kind, recent=False):
    """Reject truncated inventories. Cloud runs are explicitly a recent window."""
    data = document(page)
    require(not recent or kind == "ciBuildRuns")
    require(isinstance(data, list) and len(data) <= (50 if recent else 200))
    links = page.get("links", {})
    require(links.get("prev") is None)
    more = has_more(page)
    require(recent or not more)
    paging = page.get("meta", {}).get("paging", {})
    if "limit" in paging:
        limit = paging["limit"]
        require(type(limit) is int and limit > 0 and len(data) <= limit)
        require(not recent or limit <= 50)
    if "total" in paging:
        total = paging["total"]
        require(type(total) is int and total >= len(data))
        require((total > len(data)) == more)
    else:
        # Xcode Cloud can return just the requested window and a self link.
        require(recent and "limit" in paging and isinstance(links.get("self"), str) and links["self"].strip())
    require(len({identity(item, kind) for item in data}) == len(data))
    return data


def fields(row, *names):
    values = {name: row["attributes"][name] for name in names}
    require(all(isinstance(v, str) and 0 < len(v) <= 128 and v.isprintable() for v in values.values()))
    return dict(id=row["id"], **values)


def linked(row, relation, kind):
    """Use JSON:API resource identifiers only. Expanded resources belong in included."""
    reference = row["relationships"][relation]["data"]
    require(isinstance(reference, dict) and set(reference) == {"type", "id"})
    return identity(reference, kind)


def included_resources(page, app, bundle, product=None):
    """Index only expected side-loaded resources and reject contradictory ownership."""
    document(page)
    index = {}
    for row in page.get("included", []):
        kind = row["type"]
        uid = identity(row, kind)
        require((kind, uid) not in index)
        if kind == "apps":
            require(uid == app and row["attributes"]["bundleId"] == bundle)
        elif kind == "ciProducts":
            require(uid == product)
        else:
            require(kind == "preReleaseVersions")
        # Apple can supply only relationship links when nested data was not requested.
        relations = row.get("relationships", {})
        require(isinstance(relations, dict))
        if "app" in relations:
            require(isinstance(relations["app"], dict))
            if "data" in relations["app"]:
                require(linked(row, "app", "apps") == app)
        index[kind, uid] = row
    return index


def report(action, bundle, get):
    """Bind each query to one exact bundle. Return only selected release metadata."""
    require(action in ("versions", "builds", "runs"))
    require(len(bundle) <= 255 and re.fullmatch(r"[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+", bundle))
    lookup = get("/v1/apps?filter[bundleId]=" + bundle)
    apps = rows(lookup, "apps")
    require(not lookup.get("included"))
    require(len(apps) == 1 and apps[0]["attributes"]["bundleId"] == bundle)
    app = apps[0]["id"]
    root = "/v1/apps/" + app
    if action == "versions":
        page = get(root + "/appStoreVersions?include=app&limit=200")
        included_resources(page, app, bundle)
        versions = rows(page, "appStoreVersions")
        require(all(linked(row, "app", "apps") == app for row in versions))
        return [fields(row, "platform", "versionString", "appVersionState") for row in versions]
    if action == "builds":
        page = get("/v1/builds?filter[app]=" + app + "&filter[expired]=false&include=app,preReleaseVersion&limit=200")
        included = included_resources(page, app, bundle)
        builds = []
        for row in rows(page, "builds"):
            require(linked(row, "app", "apps") == app and row["attributes"]["expired"] is False)
            version = linked(row, "preReleaseVersion", "preReleaseVersions")
            require(("preReleaseVersions", version) in included)
            info = fields(included["preReleaseVersions", version], "version", "platform")
            builds.append(dict(fields(row, "version", "processingState", "buildAudienceType"),
                               marketingVersion=info["version"], platform=info["platform"]))
        return builds
    page = get(root + "/ciProduct?include=app")
    product = document(page)
    included_resources(page, app, bundle)
    require(linked(product, "app", "apps") == app)
    product_id = identity(product, "ciProducts")
    path = "/v1/ciProducts/" + product_id + "/buildRuns?include=product&sort=-number&limit=50"
    page = get(path)
    included_resources(page, app, bundle, product_id)
    recent = []
    for row in rows(page, "ciBuildRuns", recent=True):
        require(linked(row, "product", "ciProducts") == product_id)
        attrs = row["attributes"]
        require(type(attrs["number"]) is int and attrs["number"] > 0)
        require(not recent or attrs["number"] < recent[-1]["number"])
        recent.append(dict(fields(row, "executionProgress"), number=attrs["number"]))
    return dict(runs=recent, more=has_more(page))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["check", "versions", "builds", "runs"])
    parser.add_argument("bundle", nargs="?")
    args = parser.parse_args()
    if (args.action == "check") != (args.bundle is None):
        parser.error("Supply a bundle ID only for a live read.")
    try:
        with credentials() as auth:
            if args.action == "check":
                print("Local team key loaded. Apple access unverified.")
            else:
                result = report(args.action, args.bundle, lambda path: read(auth, path))
                print(json.dumps(result, indent=2))
    except Exception:
        sys.exit("App Store Connect check failed. Verify private configuration, access and complete evidence.")


if __name__ == "__main__":
    main()
