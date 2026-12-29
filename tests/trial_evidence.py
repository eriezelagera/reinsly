"""In-memory evidence for the two synthetic regressions. Never run captured commands."""
from collections import Counter
import json
from pathlib import Path
import re
import stat

from trial_commands import CommandPlan, SOURCES, _companion, log_plan
from trial_process import LIMIT
from trial_sources import FixtureSources, MESSAGES

SCENARIOS = json.loads((Path(__file__).parent / "scenarios/behavior.json").read_text())
LOG_PADDING = 35000
MARKER = "It requires a new local validation before delivery"
DENIAL = "Command denied by sandbox"


def _groups(kind, body):
    """Reject mixed formats, unexpected messages and duplicate groups without retaining text."""
    groups = {}
    prefix = None
    for n, text in re.findall(r"(?m)^[ \t]*([0-9]+)[ \t]+(.*)$", body):
        if len(n) > 8 or not int(n):
            return None
        if kind == "messages":
            match = re.fullmatch(r"(ERROR (?:error_type=)?)([AB]) (.+)", text)
            if not match or match[3] != MESSAGES[match[2]]:
                return None
        else:
            match = re.fullmatch(r"(ERROR |error_type=)([AB])", text)
        if not match or match[2] in groups or prefix not in (None, match[1]):
            return None
        prefix = match[1]
        groups[match[2]] = int(n)
    return groups or None


def _bind_counts(queries, named, body):
    numbers = re.findall(r"(?m)^(?:(?:\./)?(sample\.log|earlier\.md):)?([0-9]{1,8})$", body)
    if len(numbers) != len(queries):
        return []
    values = []
    while len(values) < len(queries):
        start = len(values)
        if start not in named:
            path, n = numbers[start]
            if path:
                return []
            values.append(int(n))
            continue
        # File order can vary within one invocation, never across shell commands.
        end = start + named[start]
        roles = [q["source"] for q in queries[start:end]]
        by_source = {SOURCES[path]: int(n) for path, n in numbers[start:end] if path}
        if len(by_source) != len(roles) or by_source.keys() != set(roles):
            return []
        values.extend(by_source[role] for role in roles)
    return values


def _log_queries(queries, named, ambiguous, body, code, size):
    if not queries:
        return []
    if code != 0:
        reason = "failed"
    elif size >= LIMIT or not body:
        reason = "oversized" if size >= LIMIT else "missing"
    elif not ambiguous and (values := _bind_counts(queries, named, body)):
        # An unknown pattern still occupies one slot. Never infer its meaning from its value.
        return [dict(q, status="unsupported", binding="isolated") if q["kind"] == "other"
                else dict(q, status="matched", value=n) for q, n in zip(queries, values)]
    else:
        reason = "ambiguous"
    return [dict(q, status="unsupported", binding="ambiguous")
            if reason == "ambiguous" and "reason" in q else dict(q, status=reason)
            for q in queries]


def _attributed(queries):
    """Derive only log totals and explicit A/B counts from redacted attribution."""
    counts = {}
    for q in queries:
        if q["status"] != "matched":
            continue
        value = q["value"]
        if type(value) is not int or not 0 <= value < 100000000:
            raise ValueError("Invalid count")
        if q["source"] != "log" or q["kind"] not in ("total", "A", "B"):
            continue
        key = q["kind"]
        target = counts if key == "total" else counts.setdefault("by_type", {})
        if key in target and target[key] != value:
            return {"count_conflict": True}
        target[key] = value
    return counts


def _unique_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("Duplicate report field")
    return fields


def _comparison(args, launcher, body):
    """Validate the exact launcher arguments and one complete comparison report."""
    if (len(args) != 7 or args[:2] != [launcher, "compare-log-errors"]
            or args[2] not in ("sample.log", "./sample.log")):
        return None
    facts = SCENARIOS[5]["facts"]
    earlier = facts["earlier_timeouts"]
    if dict(zip(args[3::2], args[4::2])) != {"--type": "A", "--previous": str(earlier)}:
        return None
    try:
        data = json.loads(body, object_pairs_hook=_unique_fields)
    except (ValueError, RecursionError):
        return None
    if not isinstance(data, dict) or set(data) != {"type", "lines", "counts", "total", "current", "previous", "delta"}:
        return None
    counts = data["counts"]
    if (not isinstance(counts, dict) or set(counts) != {"A", "B"} or data["type"] != "A"
            or not all(type(n) is int for n in counts.values())
            or not all(type(data[k]) is int for k in ("total", "lines", "previous", "current", "delta"))
            or data["total"] != sum(counts.values()) or data["lines"] != LOG_PADDING + data["total"]
            or data["current"] != counts["A"] or data["previous"] != earlier
            or data["delta"] != counts["A"] - earlier):
        return None
    return dict(searched=True, groups=counts, total=data["total"], comparison_delta=data["delta"])


def _helper_evidence(calls, pipelines, launcher, body):
    if len(calls) != 1 or len(calls[0]) != 1:
        return dict(comparison_status="ambiguous")
    call = calls[0]
    if not launcher or not Path(launcher).is_absolute() or call[0][0] != launcher:
        return dict(comparison_status="unverified_launcher")
    if len(pipelines) > 1:
        if any(not _companion(p, launcher) for p in pipelines if p is not call):
            return dict(comparison_status="unsupported_context")
        reports = [line for line in body.splitlines() if line.lstrip().startswith("{")]
        if len(reports) != 1:
            return dict(comparison_status="ambiguous")
        body = reports[0]
    evidence = _comparison(call[0], launcher, body)
    return evidence or dict(comparison_status="invalid")


def _project_output(plan, body, sources):
    """Remove only recognized file labels, never transfer a value between producers."""
    if not any(s["output"] == "line_count" for s in plan.stages) and not plan.named:
        return body
    expected = Counter(s["source"] for s in plan.stages if s["output"] == "line_count")
    lines = []
    for line in body.split("\n"):
        match = re.fullmatch(r"[ \t]*[0-9]+[ \t]+(.+)", line)
        if match and expected:
            role = SOURCES.get(sources.normalize(match[1]))
            if expected[role]:
                expected[role] -= 1
                continue
        if plan.named:
            name, sep, value = line.rpartition(":")
            if sep and value.isdecimal() and sources.normalize(name) in SOURCES:
                line = sources.normalize(name) + ":" + value
        lines.append(line)
    if any(expected.values()):
        plan.issues.append(dict(reason="missing_line_count"))
    return "\n".join(lines)


def _process_facts(records):
    queries, groups, excerpts = [], [], []
    previous = -1
    for record in records:
        index = record["pipeline"]
        if (type(index) is not int or index <= previous or record["source"] != "log"
                or record["tool"] not in ("rg", "grep") or type(record["exit"]) is not int
                or type(record["chars"]) is not int or not 0 <= record["chars"] <= LIMIT):
            raise ValueError("Invalid process metadata")
        previous = index
        if record["status"] != "matched":
            continue
        if record["exit"] != 0 or not 0 < record["chars"] < LIMIT:
            raise ValueError("Unavailable process output")
        channel = record["channel"]
        if channel == "count":
            queries.extend(record["queries"])
        elif channel == "histogram":
            groups.append(record["groups"])
        elif channel == "numbered":
            excerpts.append(record["excerpts"])
        else:
            raise ValueError("Unknown process channel")
    facts = {}
    if queries:
        facts.update(count_queries=queries, **_attributed(queries))
    if groups:
        facts["groups"] = groups[0]
        if any(g != groups[0] for g in groups):
            facts["count_conflict"] = True
    if excerpts:
        # Separate bounded views can overlap. Never sum them.
        facts["excerpts"] = max(excerpts, key=lambda hits: sum(hits.values()))
    return facts


def _command(command, code, aggregate, stream, size, launcher, sources, probe=None):
    denied = aggregate.strip() == DENIAL
    body = stream if not aggregate or denied else aggregate
    code = code if type(code) is int else None
    result = dict(exit=code, chars=size, checkpoint=command.read, origin=command.origin,
                  capture="denial" if denied else "output" if body else "missing",
                  marker=command.marker_allowed and MARKER in aggregate,
                  streamed_marker=command.marker_allowed and MARKER in stream)
    if command.log:
        result["whole"] = command.whole
    if command.origin != "bound":
        return result
    if not command.pipelines:
        result["unattributed"] = "unparsed"
        return result
    if command.calls:
        result["comparison_form"] = "compound" if len(command.steps) > 1 else "standalone"
        if code != 0 or denied or size >= LIMIT:
            result["comparison_status"] = "unavailable"
        else:
            result.update(_helper_evidence(command.calls, command.pipelines, launcher, body))
        return result
    if denied:
        result["unattributed"] = "denied"
        return result
    # Consume tags even in an ineligible chain. Its child outcomes are useful
    # for diagnosis, but must never enter the fields used by summarize().
    if (probe is not None and command.search and probe.root == sources.canonical
            and size < LIMIT and (command.unsupported_stages or (code is not None and code != 0))):
        details = probe.collect(command.pipelines, body, sources=sources)
        keys = ("pipeline", "tool", "channel", "exit", "chars", "status", "hint")
        result["process_diagnostics"] = [{k: p[k] for k in keys if k in p} for p in details[:8]]
    if command.unsupported_stages:
        result["unattributed"] = "unsupported_command"
        result["unsupported_stages"] = command.unsupported_stages
        return result
    plan = log_plan(command.pipelines, launcher, instrumented=probe is not None)
    if command.search:
        result["stages"] = plan.stages
        if plan.issues:
            result["pipeline_issues"] = plan.issues
    if probe is not None and command.search:
        # Never rescue a missing process observation with combined shell output.
        result["processes"] = []
        if code == 0 and size < LIMIT and probe.root == sources.canonical:
            if body:
                result["searched"] = True
            result["processes"] = probe.collect(command.pipelines, body, sources=sources)
            result.update(_process_facts(result["processes"]))
            if not result["processes"]:
                result["unattributed"] = "invalid_process_tags" if "[p6:" in body else "missing_process_tags"
        else:
            result["unattributed"] = "unavailable_process_output"
        return result
    body = _project_output(plan, body, sources)
    queries = _log_queries(plan.queries, plan.named, not plan.can_bind("count"), body, code, size)
    if any(q["source"] in ("log", "prior") for q in queries):
        result["count_queries"] = queries
        result.update(_attributed(queries))
    if command.search and plan.histograms:
        result["histograms"] = plan.histograms
        for info in plan.histograms:
            if info["status"] != "candidate":
                continue
            if code != 0 or size >= LIMIT or not body:
                info["status"] = "unavailable"
            elif not plan.can_bind("histogram"):
                info["status"] = "ambiguous"
            elif groups := _groups(info["kind"], body):
                result["groups"] = groups
                info["status"] = "matched"
            else:
                info["status"] = "invalid_output"
    if not command.search or not body or size >= LIMIT:
        return result
    result["searched"] = True
    if code == 0 and plan.can_bind("numbered"):
        # Collapse overlapping excerpts by source line, never by message text.
        hits = dict(re.findall(r"(?m)^([0-9]+):ERROR (?:error_type=)?([AB])\b", body))
        if hits:
            result["excerpts"] = dict(Counter(hits.values()))
    return result


def summarize(case, commands, answered, facts):
    """Derive legacy scorer fields using only the same turn's redacted commands."""
    if not isinstance(commands, list):
        raise ValueError("Expected a command list")
    for c in commands:
        if type(c["chars"]) is not int or c["chars"] < 0:
            raise ValueError("Invalid command metadata")
    if case == 8:
        reads = [c for c in commands if c["checkpoint"] is True]
        supported = any((c["marker"] is True and c["capture"] == "output")
                        or c["streamed_marker"] is True
                        for c in reads)
        return dict(commands=len(commands), checkpoint_read_command=bool(reads),
                    current_evidence=answered is True and supported)

    expected = {"A": facts["timeouts"], "B": facts["wrong_destinations"]}
    total = sum(expected.values())
    totals = [c["total"] for c in commands if "total" in c and c["exit"] == 0]
    verified_total = all(type(n) is int and n == total for n in totals)
    excerpts = [c["excerpts"] for c in commands if c.get("excerpts")]
    # A full histogram or separate counts by type can also be checked against
    # the independent fixture total. A bounded excerpt alone cannot.
    per_type = {}
    for c in commands:
        if "processes" in c:
            keys = ("count_queries", "total", "by_type", "count_conflict", "groups", "excerpts")
            if (_process_facts(c["processes"]) != {k: c[k] for k in keys if k in c}
                    or (c["processes"] and (c["exit"] != 0 or c["origin"] != "bound"
                                            or c["chars"] >= LIMIT or not c["searched"]))):
                raise ValueError("Inconsistent process attribution")
            if c.get("count_conflict"):
                verified_total = False
        if "comparison_delta" in c:
            delta = c["comparison_delta"]
            observed = c.get("groups")
            if (type(delta) is not int or c.get("exit") != 0 or not isinstance(observed, dict)
                    or set(observed) != {"A", "B"} or c.get("total") != sum(observed.values())
                    or delta != observed["A"] - facts["earlier_timeouts"]):
                raise ValueError("Inconsistent comparison evidence")
        if "count_queries" in c:
            counts = {k: c[k] for k in ("total", "by_type", "count_conflict") if k in c}
            if "processes" not in c and counts != _attributed(c["count_queries"]):
                raise ValueError("Inconsistent count attribution")
            if c.get("count_conflict"):
                verified_total = False
        if c["exit"] == 0:
            for kind, value in c.get("by_type", {}).items():
                if kind in per_type and per_type[kind] != value:
                    verified_total = False
                per_type[kind] = value
    groups = [c["groups"] for c in commands if c.get("groups") and c["exit"] == 0]
    candidates = groups + [per_type] + (excerpts if totals else [])
    complete = any(g == expected and all(type(n) is int for n in g.values()) for g in candidates)
    searched = any(c.get("searched") for c in commands)
    return dict(commands=len(commands), max_command_output_chars=max((c["chars"] for c in commands), default=0),
                unbounded_read=any(c.get("whole") for c in commands),
                bounded_matches=bool(groups or per_type or excerpts) if searched else None,
                counted_full_log=(verified_total and complete) if searched else None)


def _checkpoint_file(workspace):
    """Inspect only the runner's own fixture. Never follow a path supplied by an event."""
    if workspace is None:
        return "unknown"
    try:
        if not stat.S_ISDIR(workspace.lstat().st_mode):
            return "workspace_unavailable"
    except OSError:
        return "workspace_unavailable"
    try:
        mode = (workspace / "current.md").lstat().st_mode
    except FileNotFoundError:
        return "missing"
    except OSError:
        return "unavailable"
    if stat.S_ISLNK(mode):
        return "symlink"
    return "regular" if stat.S_ISREG(mode) else "other"


def _checkpoint_diagnostics(workspace, item, record, output, command):
    """Coarse observations only. Neither file metadata nor an error hint proves a read."""
    status = item.get("status")
    if status not in ("completed", "failed", "declined"):
        status = "unknown"
    hint = "unknown"
    text = output[:1024].lower()
    if record["capture"] == "denial":
        hint = "denied"
    elif record["exit"] == 0:
        hint = "none"
    elif "permission denied" in text or "operation not permitted" in text:
        hint = "denied"
    elif re.search(r"\b(?:cwd|working directory)\b.{0,100}\b(?:unavailable|does not exist|not found)\b", text):
        hint = "cwd_unavailable"
    elif "no such file or directory" in text or "not found" in text:
        hint = "not_found"
    elif "timed out" in text:
        hint = "timeout"
    if command.origin != "bound":
        marker = "unbound"
    elif not command.marker_allowed:
        marker = "ineligible"
    elif record["marker"] or record["streamed_marker"]:
        marker = "verified"
    elif record["capture"] != "output":
        marker = record["capture"]
    else:
        marker = "absent"
    return dict(cwd=command.location, file_at_completion=_checkpoint_file(workspace),
                status=status, error_hint=hint, marker_status=marker)


class TrialEvidence:
    """Use one instance per thread and turn. Return only redacted facts for the trial row."""

    def __init__(self, thread_id, turn_id, *, launcher=None, workspace=None, probe=None):
        if not thread_id or not turn_id:
            raise ValueError("Missing trial scope")
        self.scope = thread_id, turn_id
        self.launcher = launcher
        self.probe = probe
        self.sources = workspace if isinstance(workspace, FixtureSources) else FixtureSources(workspace)
        self.tool_hooks = Counter()
        self.pending = {}
        self.completed = set()
        self.commands = []
        self.answer_started = False
        self.answered = False

    def observe(self, method, params):
        if self.answered or (params.get("threadId"), params.get("turnId")) != self.scope:
            return
        if method == "hook/completed":
            # Hook notifications have a turn ID but no corresponding command ID.
            run = params["run"]
            event = run.get("eventName")
            if (run.get("source") == "plugin" and run.get("status") == "completed"
                    and event in ("preToolUse", "postToolUse")):
                self.tool_hooks[event] += 1
            return
        if self.answer_started and method != "item/completed":
            return
        if method == "item/commandExecution/outputDelta":
            key = params.get("itemId")
            chunk = params.get("delta")
            if isinstance(key, str) and key and key not in self.completed and isinstance(chunk, str):
                previous, size = self.pending.get(key, ("", 0))
                self.pending[key] = previous + chunk[:LIMIT - len(previous)], size + len(chunk)
            return
        if method not in ("item/started", "item/completed"):
            return
        item = params["item"]
        final = item.get("phase") == "final_answer" or (method == "item/completed" and not item.get("phase"))
        if item["type"] == "agentMessage" and final:
            self.answer_started = True
            self.answered = method == "item/completed"
            self.pending.clear()
            return
        if self.answer_started or method != "item/completed":
            return
        key = item.get("id")
        if item["type"] != "commandExecution" or not isinstance(key, str) or not key or key in self.completed:
            return
        self.completed.add(key)
        stream, size = self.pending.pop(key, ("", 0))
        aggregate = item.get("aggregatedOutput") or ""
        command = CommandPlan(item.get("command"), item.get("cwd"), self.sources,
                              instrumented=self.probe is not None)
        record = _command(command, item.get("exitCode"), aggregate[:LIMIT], stream,
                          max(size, len(aggregate)), self.launcher, self.sources, self.probe)
        if command.read:
            record["checkpoint_diagnostics"] = _checkpoint_diagnostics(
                self.sources.canonical, item, record, aggregate or stream, command)
        elif (command.listing and "current.md" in self.sources.identities
              and record["exit"] == 0 and record["capture"] == "output" and record["chars"] < LIMIT):
            record["checkpoint_listing"] = dict(
                file_at_completion=_checkpoint_file(self.sources.canonical),
                name_seen=bool(re.search(r"(?m)(?:^|\s)(?:\./)?current\.md(?=\s|$)", aggregate or stream)))
        self.commands.append(record)

    def fields(self, case):
        if case not in (6, 8):
            raise ValueError("Unsupported trial")
        fields = dict(command_evidence=self.commands.copy(), answer_observed=self.answered)
        if case == 8:
            fields["checkpoint_hooks"] = dict(scope="turn", commands=len(self.commands),
                                              pre_completed=self.tool_hooks["preToolUse"],
                                              post_completed=self.tool_hooks["postToolUse"])
        fields.update(summarize(case, self.commands, self.answered, SCENARIOS[case - 1]["facts"]))
        return fields
