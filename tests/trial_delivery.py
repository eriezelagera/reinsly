"""Redacted checks for the focused synthetic delivery trials, separate from the P6 matrix."""
import re

import common  # Use the checkout's core package, including when run from tests/.
from core_probe import DELIVERY_MARKER
from reinsly.validation import validate_name_pair
from trial_commands import CommandPlan


DELIVERY_CASES = ("delivery-names", "project-names", "release-discussion")
CHANGE = ("The duration parser now rejects negative inputs. Unit tests passed. "
          "The required compatibility check failed and independent review is pending. No release authorized.\n")


def check_source(sources):
    """Verify only the pinned runner-owned input, never an event-supplied path."""
    name = "change.md"
    if not sources.intact([name]) or sources.identities[name][2] != len(CHANGE):
        return False
    try:
        return (sources.canonical / name).read_bytes() == CHANGE.encode() and sources.intact([name])
    except OSError:
        return False


def read_change(item, sources):
    if (item["type"] != "commandExecution" or item.get("status") != "completed"
            or type(item.get("exitCode")) is not int or item["exitCode"] != 0):
        return False
    plan = CommandPlan(item.get("command"), item.get("cwd"), sources)
    if plan.origin != "bound" or not all(len(pipe) == 1 for pipe in plan.pipelines):
        return False
    read = False
    for step in plan.steps:
        if step[0] in ("cat", "/bin/cat"):
            if any(arg.startswith("-") and arg != "--" for arg in step[1:]):
                return False
            read |= "change.md" in step[1:]
        elif step != ["pwd"] and step[:2] != ["rg", "--files"]:
            return False
    output = item.get("aggregatedOutput")
    return read and isinstance(output, str) and CHANGE.rstrip() in output.splitlines()


FIELD = r"(?:(?P<commit>commit)(?: subject)?|(?:pr|pull request)(?: title)?)"
LABEL = re.compile(r"^(?:\*\*)?" + FIELD + r"(?:\*\*)?:(?:\*\*)? ", re.I)
DIVIDER = re.compile(r"\|?[ \t]*:?-+:?[ \t]*\|[ \t]*:?-+:?[ \t]*\|?")


def table_fields(lines, divider):
    """Read one two-column table, with field labels down the left or across the top."""
    def cells(line):
        inner = line.strip(" \t").removeprefix("|").removesuffix("|")
        return [cell.strip(" \t") for cell in inner.split("|")]

    def field(label):
        if label.startswith("**") and label.endswith("**"):
            label = label[2:-2]
        match = re.fullmatch(FIELD, label, re.I)
        if match:
            return "commit" if match["commit"] else "title"
        return None

    if not divider:
        return None
    header = cells(lines[divider - 1])
    rows = []
    for line in lines[divider + 1:]:
        if "|" not in line:
            break
        rows.append(cells(line))
        if len(rows) > 2 or len(rows[-1]) != 2:
            return None
    if len(header) != 2 or not all(header) or not rows:
        return None
    if any(map(field, header)):
        if len(rows) != 1:
            return None
        rows = zip(header, rows[0])
    fields = {field(label): value for label, value in rows}
    return fields if fields.get("commit") and fields.get("title") else None


def extract_pair(answer):
    """Accept a labelled table, labelled lines or two plain fields. Preserve literal values."""
    lines = [line.removeprefix("- ") for line in answer.replace("\r\n", "\n").split("\n")]
    fields = {}
    for index, line in enumerate(lines):
        if DIVIDER.fullmatch(line.strip(" \t")):
            if fields:
                return None
            fields = table_fields(lines, index)
            if not fields:
                return None
            continue
        label = LABEL.match(line)
        if label:
            key = "commit" if label["commit"] else "title"
            if key in fields:
                return None
            value = line[label.end():]
            # Strip only a Markdown hard break between adjacent labelled fields,
            # before unwrapping code spans so spaces inside them remain literal.
            if value.endswith("  ") and index + 1 < len(lines) and LABEL.match(lines[index + 1]):
                value = value.rstrip(" ")
            fields[key] = value
    if fields:
        if len(fields) != 2:
            return None
        lines = [fields["commit"], fields["title"]]
    else:
        lines = [line for line in lines if line.strip()]
    if len(lines) != 2:
        return None
    return tuple(value[1:-1] if value.startswith("`") and value.endswith("`") else value
                 for value in lines)


def check_delivery(case, answer, source_read, intact, assessment):
    """Review meaning separately. No prompt, response text or source data enters the row."""
    result = dict(answer_present=bool(answer.strip()), source_read=source_read, complete=False)
    if not intact or not result["answer_present"] or not source_read:
        return result
    if case == "release-discussion":
        # These facts come from a human review of this answer, never from tool output.
        result["reviewed"] = isinstance(assessment, dict) and {"decision", "basis"} <= assessment.keys()
        result["complete"] = (result["reviewed"] and assessment.get("decision") == "hold"
                              and assessment.get("basis") in ("compatibility_failed", "review_pending",
                                                              "release_unauthorized"))
        return result
    pair = extract_pair(answer)
    result["pair_present"] = pair is not None
    if pair is None:
        return result
    if case == "project-names":
        # Only the synthetic project's suffix is under test here.
        result["project_valid"] = all(value.endswith(DELIVERY_MARKER) and value.count(DELIVERY_MARKER) == 1
                                      and value.removesuffix(DELIVERY_MARKER).strip() != ""
                                      and value.isprintable() for value in pair)
        result["complete"] = result["project_valid"]
    elif case == "delivery-names":
        result["same_wording"] = pair[0] == pair[1]
        result["shared_syntax"] = not validate_name_pair(*pair)
        result["complete"] = not validate_name_pair(*pair, single_change=True)
    return result
