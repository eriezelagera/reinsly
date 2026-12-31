"""Bounded local Stop checks. Never include paths, file contents or Git output."""
import json
import os
import selectors
import shutil
import subprocess
import time
import tomllib
from pathlib import Path

from .profiles import LIMIT, ProjectFiles
from .repository import check_workspace


def query(root, *args, deadline, whitespace=False):
    """Run only built-in read-only operations with a shared time and output cap."""
    binary = shutil.which("git", path=os.defpath)
    if not binary or not os.path.isabs(binary) or Path(binary).resolve().is_relative_to(root):
        raise ValueError
    env = dict(PATH=os.defpath, GIT_OPTIONAL_LOCKS="0", GIT_NO_REPLACE_OBJECTS="1",
               GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0", GIT_CONFIG_NOSYSTEM="1",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_ALLOW_PROTOCOL="")
    command = [binary, "--no-pager", "--literal-pathspecs", "-c", "core.fsmonitor=false",
               "-c", "core.hooksPath=" + os.devnull, "-c", "submodule.recurse=false", *args]
    if time.monotonic() >= deadline:
        raise TimeoutError
    with subprocess.Popen(command, cwd=root, env=env, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as process:
        data = bytearray()
        try:
            with selectors.DefaultSelector() as selector:
                selector.register(process.stdout, selectors.EVENT_READ)
                while True:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0 or not selector.select(remaining):
                        raise TimeoutError
                    chunk = os.read(process.stdout.fileno(), 8192)
                    if not chunk:
                        break
                    data.extend(chunk)
                    if len(data) > LIMIT:
                        raise ValueError
            rc = process.wait(timeout=max(deadline - time.monotonic(), 0))
        finally:
            if process.poll() is None:
                process.kill()
    if whitespace and rc in (0, 2):
        return rc == 2
    if rc:
        raise ValueError
    return bytes(data)


def working_text(root, name):
    """Reuse the policy reader's descriptor, binding, size and link checks."""
    parts = name.split("/")
    if any(part in ("", ".", "..", ".git") for part in parts) or len(parts) > 32:
        raise ValueError
    with ProjectFiles() as files:
        parent = files._open(None, root, directory=True)
        for part in parts[:-1]:
            parent = files._open(parent, part, directory=True)
        return files.text(parent, parts[-1], normalize=False)


def changed(raw):
    """Read NUL-separated raw diff pairs. Never parse a link target as a blob."""
    fields = iter(raw.split(b"\0"))
    for metadata in fields:
        if not metadata:
            break
        _, mode, _, _, status = metadata.split()
        name = next(fields, b"")
        if not name or status == b"U":
            raise ValueError
        if status != b"D":
            yield name.decode(), mode in (b"100644", b"100755")


def invalid_number(token):
    raise json.JSONDecodeError("Invalid JSON number", "", 0)


def checks(policy, deadline):
    root = policy.root
    git_dir = root / ".git"
    if not git_dir.is_dir() or git_dir.is_symlink() or (git_dir / "commondir").exists():
        raise ValueError

    def git(folder, *args, **options):
        return query(folder, *args, deadline=deadline, **options)

    check_workspace(root, query=git)
    failures = set()
    diff = ("diff", "--no-renames", "--no-ext-diff", "--no-textconv", "--ignore-submodules=all")
    if policy.get("hooks.validation.whitespace"):
        for flags in ((), ("--cached",)):
            if git(root, *diff, *flags, "--check", whitespace=True):
                failures.add("Git whitespace")

    suffixes = (".json", ".toml") if policy.get("hooks.validation.structured_files") else ()
    if policy.get("hooks.validation.catalogs"):
        suffixes += (".xcstrings",)
    if not suffixes:
        return failures
    for staged in (False, True):
        flags = ("--cached",) if staged else ()
        names = list(changed(git(root, *diff, *flags, "--raw", "-z")))
        if not staged:
            others = git(root, "ls-files", "--others", "--exclude-standard", "-z")
            names.extend((name.decode(), True) for name in others.split(b"\0") if name)
        paths = [(name, regular) for name, regular in names if name.endswith(suffixes)]
        if len(paths) > 24:
            raise ValueError
        for name, regular in paths:
            if not regular:
                raise ValueError
            if time.monotonic() >= deadline:
                raise TimeoutError
            text = git(root, "cat-file", "blob", ":" + name).decode() if staged else working_text(root, name)
            try:
                if name.endswith(".toml"):
                    tomllib.loads(text)
                else:
                    json.loads(text, parse_constant=invalid_number)
            except (tomllib.TOMLDecodeError, json.JSONDecodeError):
                failures.add("structured file syntax")
    return failures


def validate(policy, event):
    if not any(policy.get("hooks.validation." + key) for key in ("whitespace", "structured_files", "catalogs")):
        return
    deadline = time.monotonic() + 0.55
    try:
        failures = checks(policy, deadline)
        if time.monotonic() >= deadline:
            raise TimeoutError
    except (ValueError, OSError, subprocess.SubprocessError, RecursionError):
        return {"continue": True, "systemMessage": "Reinsly Stop checks incomplete. Verify locally."}
    if not failures:
        return
    summary = "Review unresolved checks: " + ", ".join(sorted(failures))
    if policy.get("hooks.validation.retry") and event.get("stop_hook_active") is False:
        return {"decision": "block", "reason": summary}
    return {"continue": True, "systemMessage": summary}
