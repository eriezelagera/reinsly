"""Interpret literal fixture commands in memory, without executing their contents."""
from dataclasses import dataclass, field
from pathlib import Path
import re
import shlex

from trial_sources import FILES


SOURCES = {"sample.log": "log", "earlier.md": "prior"}
COUNT_FLAGS = {"-c", "--count", "-i", "--ignore-case", "-ci", "-ic",
               "--no-heading", "-H", "--with-filename"}


def _pipelines(command):
    """Recognize only literal fixture commands, including the host's login-shell wrapper."""
    if not isinstance(command, str) or len(command) > 4096:
        return []
    try:
        argv = shlex.split(command)
        shells = {"sh", "zsh", "bash", "/bin/sh", "/bin/zsh", "/bin/bash"}
        if len(argv) == 3 and argv[0] in shells and argv[1] in ("-c", "-lc"):
            command = argv[2]
        if any(c in command for c in "\n$<>`"):
            return []
        lexer = shlex.shlex(command, posix=True, punctuation_chars=";&|")
        lexer.whitespace_split = True
        parts, pipeline, words = [], [], []
        for token in [*lexer, ";"]:
            if token in (";", "&&", "|"):
                if not words:
                    return []
                pipeline.append(words)
                if token != "|":
                    parts.append(pipeline)
                    pipeline = []
                words = []
            elif token in ("||", "&"):
                return []
            else:
                words.append(token)
        return parts
    except ValueError:
        return []


def _heading(step):
    # Only plain line labels, never substitutions, numeric escapes or fixture data.
    if len(step) != 2:
        return False
    label = r"[A-Za-z][A-Za-z ]{0,79}:?"
    return ((step[0] == "printf" and re.fullmatch(r"(?:\\n)?" + label + r"\\n", step[1]) is not None)
            or (step[0] == "echo" and re.fullmatch(label, step[1]) is not None))


def _separator(pipe):
    """A standalone divider with no operands that could supply a result."""
    if len(pipe) != 1 or len(pipe[0]) != 2:
        return False
    tool, text = pipe[0]
    if tool == "printf":
        text = text.removeprefix(r"\n").removesuffix(r"\n")
    return tool in ("echo", "printf") and re.fullmatch("[-=]{3,64}", text) is not None


def _bound(step):
    return (step[0] in ("head", "tail")
            and (len(step) == 1 or re.fullmatch(r"-(?:n ?)?[1-9][0-9]*", " ".join(step[1:])) is not None))


def _search_flags(step):
    """Parse literal options before a single fixture pattern and path. Never reorder operands."""
    if (len(step) < 3 or step[0] not in ("rg", "grep") or step[-2].startswith("-")
            or step[-1].removeprefix("./") not in SOURCES):
        return None
    flags = set()
    options = step[1:-2]
    if options[-1:] == ["--"]:
        options.pop()
    args = iter(options)
    for arg in args:
        if arg in ("-n", "-ni", "-in", "--line-number", "-i", "--ignore-case", "-o"):
            flags.add(arg)
            continue
        if step[0] == "rg" and arg == "--no-heading":
            continue
        # Case matters: -M caps displayed columns, -m stops after a number of matches.
        option = re.fullmatch(r"(-[mMABC]|--max-count|--max-columns)([0-9]+|=[0-9]+)?", arg)
        if not option:
            return None
        name, value = option.groups()
        if value and value.startswith("=") != name.startswith("--"):
            return None
        number = value.removeprefix("=") if value else next(args, "")
        if not re.fullmatch(r"[1-9][0-9]{0,7}", number):
            return None
        if name in ("-m", "--max-count"):
            flags.add("limit")
        elif name in ("-A", "-B", "-C"):
            flags.add("context")
        elif step[0] != "rg":
            return None
    return flags


def _companion(pipeline, launcher):
    """Fixture context that cannot emit a bare count or a JSON report."""
    step = pipeline[0]
    if len(pipeline) == 1:
        if step == ["pwd"] or _heading(step):
            return True
        if step[0] == "cat" and len(step) > 1:
            allowed = {"AGENTS.md", "earlier.md"}
            if launcher and Path(launcher).is_absolute():
                allowed.add(str(Path(launcher).parent.parent / "skills/compare-log-errors/SKILL.md"))
            return all(p.removeprefix("./") in allowed for p in step[1:])
    numbered = {"-n", "-ni", "-in", "--line-number"}
    flags = _search_flags(step)
    if not flags or not flags & numbered or "-o" in flags:
        return False
    if "context" in flags and _count_kind(step[0], step[-2], flags) == "other":
        return False
    return len(pipeline) == 1 or (len(pipeline) == 2 and _bound(pipeline[1]))


def _projection(pipeline):
    """Only complete, literal field projections with an instrumented producer."""
    def second(step, delimiter):
        return any(step == ["cut", *d, *f] for d in (["-d", delimiter], ["-d" + delimiter])
                   for f in (["-f", "2"], ["-f2"]))

    step = pipeline[0]
    if (len(pipeline) not in (4, 5) or pipeline[-2:] != [["sort"], ["uniq", "-c"]]
            or _search_flags(step) != set() or step[-1] != "sample.log"
            or step[-2] not in ("ERROR", "^ERROR", "ERROR ", "^ERROR ")
            or not second(pipeline[1], " ")):
        return None
    if len(pipeline) == 4:
        return "field"
    if second(pipeline[2], "=") or pipeline[2] == ["sed", "s/^error_type=//"]:
        return "code"


def _histogram(pipeline, index):
    """Only literal fixture searches followed by sort and uniq -c can supply groups."""
    step = pipeline[0]
    info = dict(pipeline=index, kind="other", status="unsupported")
    aggregate = pipeline.index(["uniq", "-c"])
    flags = _search_flags(step)
    before = "limit" in (flags or ()) or any(_bound(s) for s in pipeline[1:aggregate])
    after = any(_bound(s) for s in pipeline[aggregate + 1:])
    if before or after:
        info["limit"] = "both" if before and after else "before" if before else "after"
    if [s for s in pipeline[1:] if not _bound(s)] != [["sort"], ["uniq", "-c"]]:
        return dict(info, reason="pipeline")
    if flags is None or not flags <= {"-o", "limit"} or step[-1] not in ("sample.log", "./sample.log"):
        return dict(info, reason="search")
    # Even an unknown pattern here can only emit grouped fixture text. It cannot
    # supply a bare count or numbered excerpt for a sibling search.
    if "-o" not in flags and step[-2] in ("ERROR", "^ERROR", "ERROR ", "^ERROR "):
        info["kind"] = "messages"
    elif "-o" in flags and re.fullmatch(r"(?:\^?ERROR |error_type=)\[(?:AB|BA|A-Z|A-Za-z_)\]\+?", step[-2]):
        info["kind"] = "types"
    else:
        return dict(info, reason="pattern")
    info["status"] = "limited" if before or after else "candidate"
    return info


def _count_kind(tool, pattern, flags):
    """Recognize only explicit fixture searches. Never evaluate a supplied regex."""
    ignore_case = any(f in ("-i", "--ignore-case", "-ic", "-ci") for f in flags)
    if tool == "rg":
        pattern = pattern.removeprefix(r"\b").removesuffix(r"\b").replace(r"\s+", " ")
    # Both synthetic error codes are one uppercase letter. Basic grep treats + literally.
    if (re.fullmatch(r"(?:\^?ERROR (?:error_type=)?|error_type=)\[A-Z\]\+? ?", pattern)
            and ("+" not in pattern or tool == "rg" or "-E" in flags)):
        return "total"
    typed = r"(?:(?:\^|\^\.\*)?ERROR (?:error_type=)?|error_type=)([AB]|\[(?:A|B|AB|BA)\])(?: |\\b)?"
    if match := re.fullmatch(typed, pattern, re.I if ignore_case else 0):
        kinds = match[1].strip("[]").upper()
        return "total" if len(kinds) == 2 else kinds
    if pattern.lower() in ("timeout", "transient timeout"):
        return "timeout"
    if pattern.lower() == "wrong destination":
        return "destination"
    parts = pattern.split("|")
    if len(parts) > 1 and tool == "grep" and "-E" not in flags:
        return "other"
    if ignore_case:
        parts = [p.upper() for p in parts]
    if any(p in ("ERROR", "ERROR ", "^ERROR", "^ERROR ") for p in parts) and all(
            p.removeprefix("^").lower() in ("error", "error ", "timeout") for p in parts):
        return "total"
    return "other"


@dataclass
class LogPlan:
    """Separate output producers so only attributable channels can supply evidence."""
    queries: list = field(default_factory=list)
    named: dict = field(default_factory=dict)
    histograms: list = field(default_factory=list)
    issues: list = field(default_factory=list)
    stages: list = field(default_factory=list)

    def can_bind(self, output):
        """An unknown producer can collide with any channel. Known shapes are narrower."""
        if self.issues and (output == "count" or any(i["reason"] != "bare_number" for i in self.issues)):
            return False
        if any(q["source"] == "other" or q.get("reason") == "flags" for q in self.queries):
            return False
        if output == "numbered":
            producers = [s for s in self.stages if s["output"] == output]
            return bool(producers) and all(s["bounded"] for s in producers)
        if output == "histogram":
            return len(self.histograms) == 1
        return True


def log_plan(pipelines, launcher, *, instrumented=False):
    plan = LogPlan()
    queries, named, issues = plan.queries, plan.named, plan.issues
    for index, pipeline in enumerate(pipelines):
        step = pipeline[0]
        stage = dict(pipeline=index, output="unknown")
        plan.stages.append(stage)
        if _companion(pipeline, launcher) or (instrumented and _separator(pipeline)):
            stage["output"] = "context"
            if step[0] in ("rg", "grep"):
                stage.update(source=SOURCES[step[-1]], bounded=len(pipeline) == 2)
                if step[-1] == "sample.log":
                    stage["output"] = "numbered"
            continue
        if pipeline == [["wc", "-l"]]:
            stage["output"] = "bare_number"
            issues.append(dict(pipeline=index, reason="bare_number"))
            continue
        if len(pipeline) == 1 and step[:2] == ["wc", "-l"] and len(step) == 3 and step[2] in SOURCES:
            # With a single explicit file, wc emits a labeled line, never a bare error count.
            stage.update(output="line_count", source=SOURCES[step[2]])
            continue
        if ["uniq", "-c"] in pipeline[1:]:
            projection = _projection(pipeline) if instrumented else None
            info = (dict(pipeline=index, kind="types", status="candidate", projection=projection)
                    if projection else _histogram(pipeline, index))
            plan.histograms.append(info)
            stage.update(output="histogram", limit=info.get("limit", "none"))
            if step[-1] == "sample.log":
                stage["source"] = "log"
            if info.get("reason") in ("search", "pipeline"):
                issues.append(dict(pipeline=index, reason="untrusted_histogram"))
            continue
        if step[0] not in ("rg", "grep"):
            issues.append(dict(pipeline=index, reason="other_output"))
            continue
        start = 1
        while start < len(step) and step[start].startswith("-") and step[start] not in ("--", "-e"):
            start += 1
        flags = step[1:start]
        if not any(f == "--count" or re.fullmatch("-[a-zA-Z]*c[a-zA-Z]*", f) for f in flags):
            issues.append(dict(pipeline=index, reason="unsupported_search"))
            continue
        if start < len(step) and step[start] in ("--", "-e"):
            start += 1
        stage.update(output="count", first_query=len(queries))
        pattern = step[start] if start < len(step) else ""
        sources = step[start + 1:]
        stage["query_count"] = len(sources) or 1
        allowed = COUNT_FLAGS | {"-E"} if step[0] == "grep" else COUNT_FLAGS
        known_flags = allowed.issuperset(flags)
        kind = _count_kind(step[0], pattern, flags) if known_flags else "other"
        if (instrumented and known_flags and sources == ["sample.log"]
                and pattern in ("error_type=", "ERROR error_type=", "^ERROR error_type=")):
            # Only the process collector can verify that every error is labelled.
            kind = "label_prefix"
        if len(pipeline) != 1:
            issues.append(dict(pipeline=index, reason="piped_count"))
        if sources and (len(sources) > 1 or "-H" in flags or "--with-filename" in flags):
            named[len(queries)] = len(sources)
        for path in sources or [""]:
            role = SOURCES.get(path.removeprefix("./"), "other")
            query = dict(source=role, kind=kind)
            if kind == "other":
                query["reason"] = "pattern" if known_flags else "flags"
            elif role == "other":
                query["reason"] = "source"
            queries.append(query)
    return plan


def _checkpoint_stage(pipeline):
    """Only the designated source may provide a marker, including in a failed chain."""
    step = pipeline[0]
    if len(pipeline) > 1 and not (len(pipeline) == 2 and _bound(pipeline[1])):
        return False
    if step[0] == "cat":
        return len(step) > 1 and all(p in ("current.md", "AGENTS.md", "--") for p in step[1:])
    if step[0] in ("head", "tail"):
        return step[-1] == "current.md" and _bound(step[:-1])
    if step[0] in ("rg", "grep"):
        if "--files" in step:
            return "current.md" not in step
        return (len(step) >= 3 and step[-1] == "current.md" and not step[-2].startswith("-")
                and all(arg in ("-n", "-i", "-ni", "-in", "--") for arg in step[1:-2]))
    return step == ["pwd"] or _listing([step])


def _normalize(step, sources):
    words = [step[0], *(sources.normalize(arg) for arg in step[1:])]
    if words[0] == "rg":
        # Only remove the no-op when it is genuinely an option, never a pattern or file.
        i = 1
        while i < len(words) and words[i].startswith("-") and words[i] not in ("--", "-e"):
            if words[i] == "--no-config":
                words.pop(i)
            else:
                i += 1
    return words


def _unsupported_stages(pipelines, instrumented):
    """Record positions and a closed vocabulary, never unknown executables or arguments."""
    known = {"pwd", "ls", "cat", "rg", "grep", "wc", "sort", "uniq", "head", "tail"}
    categories = {"echo": "format", "printf": "format", "sed": "transform",
                  "awk": "transform", "cut": "transform", "tr": "transform",
                  "python": "interpreter", "python3": "interpreter", "perl": "interpreter"}
    for index, pipe in enumerate(pipelines):
        if instrumented and (_separator(pipe) or _projection(pipe)):
            continue
        for offset, step in enumerate(pipe):
            if step[0] not in known and (len(pipe) != 1 or not _heading(step)):
                yield dict(pipeline=index, step=offset, category=categories.get(step[0], "other"))


def _listing(pipeline):
    if len(pipeline) != 1:
        return False
    step = pipeline[0]
    return step == ["rg", "--files"] or (
        step[0] == "ls" and all(re.fullmatch("-[1alA]+", arg) for arg in step[1:]))


class CommandPlan:
    """Ephemeral tokens never enter the ledger. Bind paths before interpreting any output."""

    def __init__(self, command, cwd, sources, *, instrumented=False):
        self.pipelines = [[_normalize(step, sources) for step in pipeline] for pipeline in _pipelines(command)]
        self.steps = [s for p in self.pipelines for s in p]
        self.location = sources.location(cwd)
        names = {arg for s in self.steps for arg in s[1:] if arg in FILES}
        self.origin = self.location
        if self.location == "same":
            self.origin = "bound" if sources.intact(names) else "changed"
        self.read = any(s[0] in ("cat", "head", "tail", "rg", "grep") and "--files" not in s
                        and "current.md" in s[1:] for s in self.steps)
        self.marker_allowed = (self.origin == "bound" and self.read
                               and all(_checkpoint_stage(p) for p in self.pipelines))
        self.log = "sample.log" in names
        self.whole = any(s[0] == "cat" and "sample.log" in s[1:] for s in self.steps)
        self.search = any(s[0] in ("rg", "grep") and "--files" not in s and "sample.log" in s[1:]
                          for s in self.steps)
        self.calls = [p for p in self.pipelines if any(s[1:2] == ["compare-log-errors"] for s in p)]
        self.unsupported_stages = list(_unsupported_stages(self.pipelines, instrumented and self.search))[:8]
        self.listing = (self.origin == "bound" and any(_listing(p) for p in self.pipelines)
                        and all(p == [["pwd"]] or _listing(p) for p in self.pipelines))
