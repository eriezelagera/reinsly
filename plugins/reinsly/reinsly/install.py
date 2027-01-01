"""Offline verification of the marketplace and versioned Codex plugin cache."""
import hashlib
import json
import os
from pathlib import Path
import re
import tomllib

from .profiles import ProjectFiles
from .repository import check_workspace, content_gaps, git, revision, working_gaps
from .validation import contained, marketplace_sources


def marketplace_parts(root):
    # Private task records are siblings of the catalog, never package inputs.
    if any((root / part).is_symlink() for part in (".agents", ".agents/plugins", "plugins")):
        raise ValueError("Linked marketplace directory")
    return ".agents/plugins", "plugins"


def _bytecode(path):
    return path.parent.name == "__pycache__" and path.suffix == ".pyc"


def identity(folder, *, installed=False):
    files = {}
    for path in sorted(folder.rglob("*")):
        if path.is_symlink():
            raise ValueError("Linked package entry")
        # -B suppresses writes, but the interpreter can still load cached code.
        if installed and path.suffix.lower() == ".pyc":
            raise ValueError("Unexpected bytecode in installed cache")
        if path.is_file() and not _bytecode(path):
            files[str(path.relative_to(folder))] = (hashlib.sha256(path.read_bytes()).hexdigest(),
                                                    path.stat().st_mode & 0o111)
    return files


def fingerprint(root):
    """Bind the working payload, instructions, fixtures and evaluator, including new files."""
    digest = hashlib.sha256()
    for folder in (*marketplace_parts(root), "tests", "docs", "README.md", "AGENTS.md"):
        start = root / folder
        if start.is_symlink():
            raise ValueError("Linked candidate resource")
        for path in sorted(start.rglob("*")) if start.is_dir() else [start]:
            if path.is_symlink():
                raise ValueError("Linked candidate resource")
            if path.is_file() and not _bytecode(path) and path.name != ".DS_Store":
                digest.update(str(path.relative_to(root)).encode() + b"\0")
                digest.update(str(path.stat().st_mode & 0o777).encode() + b"\0")
                digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def marketplace(home):
    """Resolve the registered Git snapshot or local checkout without starting Codex."""
    try:
        with (home / "config.toml").open("rb") as stream:
            entry = tomllib.load(stream)["marketplaces"]["reinsly"]
        if entry["source_type"] == "git" and entry["source"]:
            return contained(home, ".tmp/marketplaces/reinsly"), entry
        if entry["source_type"] == "local":
            source = Path(entry["source"])
            if source.is_absolute() and not source.is_symlink():
                return source, entry
    except (OSError, KeyError, TypeError, ValueError, RecursionError):
        pass
    raise ValueError("Reinsly marketplace unavailable. Check the Codex registration and checkout.")


def verify(project=None, candidate=None, skill_path=None):
    """Return the two pin lines only after verifying both packages. Never update a project."""
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    market, registration = marketplace(home)
    cache = contained(home, "plugins/cache/reinsly")
    check_workspace(market)
    head = revision(market, "HEAD")
    if candidate is not None and candidate != head:
        raise ValueError("Marketplace HEAD differs from the requested full revision")
    hidden, links, tracked = working_gaps(market, head)
    status = git(market, "-c", "core.filemode=true", "status", "--porcelain", "-z", "--untracked-files=all")
    # Codex may record the Git installation alongside the checkout. Accept only
    # that single untracked file, and never use it as the source of the pin.
    if registration["source_type"] == "git" and status == b"?? .codex-marketplace-install.json\0":
        receipt = contained(market, ".codex-marketplace-install.json")
        if not receipt.is_file() or receipt.stat().st_size > 16384:
            raise ValueError("Invalid marketplace install receipt")
        saved = json.loads(receipt.read_bytes())
        if (not isinstance(saved, dict) or saved.get("source_type") != "git"
                or saved.get("source") != registration["source"] or saved.get("revision") != head
                or registration.get("ref") and saved.get("ref_name") != registration["ref"]):
            raise ValueError("Marketplace install receipt mismatch")
        status = b""
    if market.is_symlink() or hidden or links or status or any(content_gaps(market, tracked)):
        raise ValueError("Marketplace checkout has local changes or unverifiable files")

    fmt = git(market, "rev-parse", "--show-object-format").decode().strip()
    algorithm = {"sha1": "SHA-1", "sha256": "SHA-256"}[fmt]
    pins = [f"# Git {algorithm} {head}", f"# Offline SHA-256 {fingerprint(market)}"]
    if candidate is None:
        with ProjectFiles() as files:
            files.select(project or Path.cwd(), discover=project is None)
            if files.folder is None:
                raise ValueError("Missing .reinsly/config.toml")
            lines = files.text(files.folder, "config.toml").splitlines()
        saved = [line for line in lines if re.match(r"^\s*#\s*(Git|Offline)[\s-]*SHA(?=[\s\d-]|$)", line, re.I)]
        if saved and (lines[:2] != pins or saved != pins):
            raise ValueError("Project revision or offline fingerprint missing, ambiguous or mismatched")

    version = None
    skills = set()
    for name, source in marketplace_sources(market).items():
        meta = json.loads(contained(source, "plugin.json").read_text())
        if (meta["name"] != name or not re.fullmatch(r"\d+\.\d+\.\d+", meta["version"])
                or version is not None and version != meta["version"]):
            raise ValueError("Expected matching Core and Apple manifests")
        version = meta["version"]
        installed = contained(cache, f"{name}/{version}")
        inventory = identity(source)
        if inventory != identity(installed, installed=True):
            raise ValueError(f"{name} cache differs in files, contents or executable bits")
        if skill_path is not None:
            skills.update(installed / rel for rel in inventory if re.fullmatch(r"skills/[^/]+/SKILL\.md", rel))
    if skill_path is not None and (not skill_path.is_absolute() or skill_path not in skills):
        raise ValueError("Supplied skill path is outside the verified skill set")
    return "\n".join(pins)
