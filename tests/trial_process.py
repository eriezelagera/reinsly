"""Case 6 only. Observe the actual search child without replaying model commands.

The read-only trial has no telemetry file or socket. A short stderr tag binds the
child's stdout to its invocation. It is visible to the host, carries no answer
text, and is discarded before export. This is attribution, not a security boundary.
"""
import hashlib
import os
from pathlib import Path
import re
import sys


LIMIT = 65536
TAG = re.compile(r"\[p6:([a-f0-9]{12}):([a-f0-9]{16}):(-?[0-9]{1,3}):([0-9]{1,5}):([a-f0-9]{24})"
                 r"(?::([a-f0-9]{24}):([a-f0-9]{24}))?\]")


def _signature(key, words):
    return hashlib.blake2s(b"\0".join(map(os.fsencode, words)), key=key, digest_size=8).hexdigest()


def _digest(key, ident, signature, code, data):
    # sort | uniq -c discards ordering. Preserve multiplicity, including duplicates.
    h = hashlib.blake2s(key=key, digest_size=12)
    h.update(f"{ident}:{signature}:{code}:".encode())
    for line in sorted(data.splitlines(keepends=True)):
        h.update(line)
    return h.hexdigest()


def _group_digest(key, binding, projection, counts):
    data = "".join(f"{counts[k]} {k}\n" for k in sorted(counts)).encode()
    return _digest(key, binding, projection, 0, data)


def _projection_tags(key, binding, data):
    """Bind both permitted second-field views to the actual, complete search output."""
    from collections import Counter

    fields, codes = Counter(), Counter()
    for line in data.splitlines(keepends=True):
        match = re.fullmatch(rb"ERROR ((?:error_type=)?([A-Z][A-Z0-9_]{0,31}))(?: [^\r\n]*)?\n", line)
        if not match:
            return ""
        fields[match[1].decode()] += 1
        codes[match[2].decode()] += 1
    return ":" + _group_digest(key, binding, "field", fields) + ":" + _group_digest(key, binding, "code", codes)


def _run():
    import subprocess

    root, seed, binary, tool, *args = sys.argv[1:]
    aliases = {prefix + name: name for prefix in ("", "./", root + "/")
               for name in ("sample.log", "earlier.md")}
    step = [tool, *(aliases.get(a, a) for a in args)]
    if os.getcwd() != root or "sample.log" not in step:
        os.execv(binary, [tool, *args])

    # Only the runner's resolved binary is launched, once, with the original argv.
    with subprocess.Popen([tool, *args], executable=binary, stdout=subprocess.PIPE) as child:
        data = bytearray()
        try:
            while chunk := child.stdout.read1(16384):
                data.extend(chunk[:LIMIT - len(data)])
                sys.stdout.buffer.write(chunk)
                sys.stdout.buffer.flush()
        except BrokenPipeError:
            child.stdout.close()
            with open(os.devnull, "wb") as sink:
                os.dup2(sink.fileno(), 1)
            child.terminate()
            return 141
        code = child.wait()
    key = bytes.fromhex(seed)
    ident = os.urandom(6).hex()
    if tool == "rg":
        index = 1
        while step[index].startswith("-") and step[index] not in ("--", "-e"):
            if step[index] == "--no-config":
                step.pop(index)
            else:
                index += 1
    signature = _signature(key, step)
    digest = _digest(key, ident, signature, code, data)
    binding = f"{ident}:{signature}:{code}:{len(data)}:{digest}"
    extra = ""
    if code == 0 and len(data) < LIMIT and data.startswith(b"ERROR "):
        extra = _projection_tags(key, binding, data)
    os.write(2, f"[p6:{binding}{extra}]\n".encode())
    return code if code >= 0 else 128 - code


if __name__ == "__main__":
    sys.exit(_run())


class ProcessProbe:
    """One probe and one-use invocation IDs per disposable fixture."""

    def __init__(self, scratch, workspace):
        import shlex
        import shutil

        self.key = os.urandom(16)
        self.root = workspace.resolve()
        self.consumed = set()
        folder = scratch / "search-probes"
        folder.mkdir(mode=0o700)
        for tool in ("rg", "grep"):
            binary = shutil.which(tool)
            if not binary or not Path(binary).is_absolute():
                continue
            args = [sys.executable, "-ISB", str(Path(__file__).resolve()), str(self.root),
                    self.key.hex(), binary, tool]
            shim = folder / tool
            shim.write_text('#!/bin/sh\nexec ' + shlex.join(args) + ' "$@"\n')
            shim.chmod(0o700)
        self.path = str(folder) + os.pathsep + os.environ["PATH"]
        # macOS login shells run path_helper before the disposable user's
        # profile. Restore precedence only inside this trial's empty HOME.
        for name in (".zprofile", ".profile", ".bash_profile"):
            with (scratch / name).open("x") as profile:
                profile.write("export PATH=" + shlex.quote(str(folder)) + ':"$PATH"\n')

    def collect(self, pipelines, output, *, sources=None):
        """Match in shell order. Reject missing, duplicate and unowned tags."""
        from trial_commands import _projection

        expected = [(i, pipe) for i, pipe in enumerate(pipelines)
                    if pipe[0][0] in ("rg", "grep") and "sample.log" in pipe[0]]
        tags = TAG.findall(output)
        ids = {t[0] for t in tags}
        valid = (len(tags) == len(expected) == len(ids) == output.count("[p6:")
                 and not ids.intersection(self.consumed))
        self.consumed.update(ids)
        if not valid or not expected or (sources is not None and sources.canonical != self.root):
            return []
        lines = TAG.sub("", output).replace("\r\n", "\n").splitlines()
        records = []
        for (index, pipeline), tag in zip(expected, tags):
            ident, signature, status, length, digest, field_tag, code_tag = tag
            step = pipeline[0]
            if signature != _signature(self.key, step):
                return []
            code, size = int(status), int(length)
            record = dict(pipeline=index, tool=step[0], source="log", exit=code, chars=size)
            records.append(record)
            if code or not 0 < size < LIMIT:
                record["status"] = "failed" if code else "oversized" if size else "empty"
                if code == 1 and size == 0:
                    record["hint"] = "no_matches"
                continue
            record["status"] = "unsupported"
            projection = _projection(pipeline)
            if projection:
                record.update(channel="histogram", projection=projection, status="unmatched")
                proof = field_tag if projection == "field" else code_tag
                groups = _projected_groups(lines, projection, self.key, ":".join(tag[:5]), proof)
                if groups:
                    record.update(groups=groups, status="matched")
                continue
            for channel, data, facts in _candidates(pipeline, lines, size, sources):
                record.update(channel=channel, status="unmatched")
                if len(data) == size and _digest(self.key, ident, signature, code, data) == digest:
                    record.update(facts, status="matched")
                    break
        return records


def _projected_groups(lines, projection, key, binding, proof):
    """Verify displayed multiplicities before combining labelled and plain keys."""
    if not proof:
        return
    counts, groups = {}, {}
    for line in lines:
        if not re.match(r"\s*[0-9]+\s", line):
            continue
        match = re.fullmatch(r"\s*([1-9][0-9]{0,4}) ((?:error_type=)?([AB]))", line)
        if not match:
            return
        count, field, kind = int(match[1]), match[2], match[3]
        if field in counts or (projection == "code" and field != kind):
            return
        counts[field] = count
        groups[kind] = groups.get(kind, 0) + count
    if counts and _group_digest(key, binding, projection, counts) == proof:
        return groups


def _message_groups(step, lines, sources):
    """Expand only exact, unambiguous message alternatives for the producer digest."""
    from trial_sources import MESSAGES

    if not sources or step[0] != "rg" or step[-1] != "sample.log":
        return
    parts = step[-2].split("|")
    labels = {message: code for code, message in MESSAGES.items()}
    labels["timeout"] = "A"
    if (len(parts) != len(MESSAGES) or {labels.get(word) for word in parts} != MESSAGES.keys()
            or not sources.log_formats()):
        return
    groups = {}
    data = bytearray()
    for line in lines:
        if not re.match(r"\s*[0-9]+\s", line):
            continue
        match = re.fullmatch(r"\s*([1-9][0-9]{0,4}) (.+)", line)
        if not match or match[2] not in parts:
            return
        count, word = int(match[1]), match[2]
        raw, kind = (word + "\n").encode(), labels[word]
        if kind in groups or len(data) + len(raw) * count >= LIMIT:
            return
        groups[kind] = count
        data.extend(raw * count)
    if groups.keys() == MESSAGES.keys():
        yield "histogram", data, dict(groups=groups)


def _candidates(pipeline, lines, size, sources):
    """Reconcile displayed results with the pre-pipeline digest, never with expected values."""
    from trial_commands import log_plan, _search_flags

    plan = log_plan([pipeline], None, instrumented=True)
    stage = plan.stages[0]
    if stage["output"] == "count" and plan.can_bind("count"):
        queries = {q["source"]: q for q in plan.queries}
        if (len(queries) != len(plan.queries) or "log" not in queries
                or any(q.get("reason") for q in plan.queries)):
            return
        if queries["log"]["kind"] == "label_prefix":
            if not sources or sources.log_formats() != {"labelled"}:
                return
            queries["log"] = dict(queries["log"], kind="total")
        for i in range(len(lines) - len(queries) + 1):
            block = lines[i:i + len(queries)]
            values = {}
            for line in block:
                match = re.fullmatch(r"(?:(?:\./)?(sample\.log|earlier\.md):)?([0-9]{1,8})", line)
                if not match or bool(match[1]) != bool(plan.named):
                    break
                values["prior" if match[1] == "earlier.md" else "log"] = int(match[2])
            if values.keys() == queries.keys():
                counts = [dict(q, status="matched", value=values[q["source"]]) for q in queries.values()]
                yield "count", ("\n".join(block) + "\n").encode(), dict(queries=counts)
    elif stage["output"] == "numbered" and plan.can_bind("numbered"):
        from collections import Counter, deque
        window = deque()
        length = 0
        for line in lines:
            match = re.fullmatch(r"([0-9]+):ERROR (?:error_type=)?([AB]) .+", line)
            if match:
                raw = (line + "\n").encode()
                window.append((match[1], match[2], raw))
                length += len(raw)
                while length > size:
                    length -= len(window.popleft()[2])
                if length == size and len({n for n, _, _ in window}) == len(window):
                    hits = Counter(kind for _, kind, _ in window)
                    yield "numbered", b"".join(data for _, _, data in window), dict(excerpts=dict(hits))
    elif stage["output"] == "histogram" and stage["limit"] == "none":
        info = plan.histograms[0]
        if info["status"] != "candidate":
            # An unfamiliar -o pattern is usable only when the actual complete
            # producer output is exactly the displayed, losslessly expanded groups.
            if info.get("reason") != "pattern" or _search_flags(pipeline[0]) != {"-o"}:
                return
            if "|" in pipeline[0][-2]:
                yield from _message_groups(pipeline[0], lines, sources)
        groups = {}
        data = bytearray()
        for line in lines:
            match = re.fullmatch(r"\s*([1-9][0-9]{0,4}) ((?:ERROR (?:error_type=)?|error_type=)([AB])(?: .+)?)", line)
            if match:
                count, text, kind = int(match[1]), match[2], match[3]
                raw = (text + "\n").encode()
                if kind in groups or len(data) + len(raw) * count >= LIMIT:
                    return
                groups[kind] = count
                data.extend(raw * count)
        if groups:
            yield "histogram", data, dict(groups=groups)
