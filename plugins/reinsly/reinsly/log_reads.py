"""Recognize a small subset of read-only shell commands without executing them."""
import re
import shlex
import stat
from pathlib import Path

LIMIT = 65536


def _paths(words):
    if not words:
        return []
    name, *args = words
    if name == "rg" and "--files" in args:
        # A literal filename in a discovery query allows advice before the read.
        return [v for flag, v in zip(args, args[1:]) if flag in ("-g", "--glob")]
    if name in ("cat", "head", "tail", "ls"):
        return args
    if name == "sed" and len(args) > 2 and args[0] == "-n" and re.fullmatch(r"1,\d+p", args[1]):
        return args[2:]
    return []


def _large_local(root, cwd, token):
    if not re.fullmatch(r"[\w ./-]+\.log", token) or token.startswith("-"):
        return False
    path = cwd / token
    if ".." in path.parts or path == root or not path.is_relative_to(root):
        return False
    current = root
    try:
        for part in path.relative_to(root).parts:
            current /= part
            info = current.lstat()
            if stat.S_ISLNK(info.st_mode):
                return False
        return stat.S_ISREG(info.st_mode) and info.st_size > LIMIT
    except OSError:
        return False


def _tokens(command):
    lexer = shlex.shlex(command, posix=True, punctuation_chars=";&")
    lexer.whitespace_split = True
    return list(lexer)


def large_log_read(command, root, cwd):
    """Check metadata only, skipping pipelines, expansions and directory changes."""
    if len(command) > 4096 or any(c in command for c in "|$<>\\\x60\n"):
        return False
    try:
        tokens = _tokens(command)
        if (len(tokens) == 3 and Path(tokens[0]).name in ("sh", "bash", "zsh")
                and tokens[1] in ("-c", "-lc")):
            tokens = _tokens(tokens[2])
    except ValueError:
        return False
    paths, discovered, searched, segment = [], [], set(), []
    for token in [*tokens, ";"]:
        if token == "&":
            return False
        if token in ("&&", ";"):
            if segment[:1] in (["cd"], ["pushd"], ["popd"]):
                return False
            words = segment[1:] if segment[:1] == ["rtk"] else segment
            if words[:1] == ["rg"] and "--files" in words:
                discovered.extend(_paths(words))
            elif words[:1] in (["rg"], ["grep"]):
                searched.update(words[1:])
            else:
                paths.extend(_paths(words))
            segment = []
        else:
            segment.append(token)
    paths.extend(name for name in discovered if name not in searched)
    return any(_large_local(root, cwd, name) for name in paths[:32])
