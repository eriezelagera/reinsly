"""Isolated interpreter entry point. Ignore malformed and oversized events."""
import sys

ROUTE_MARKERS = (b"xcodebuild ", b".log", b'"git status"', b'"git diff --stat"',
                 b"commit", b"push", b"branch", b"update-ref", b"-i",
                 b'"git status -', b'"git log --oneline"')


def route_candidate(data):
    return (any(token in data for token in ROUTE_MARKERS)
            or b".md" in data and (b"cat " in data or b"rg " in data and b"#" in data)
            or b".py" in data and (b"sed -n " in data or b"rg " in data and (b"def " in data or b"class " in data)))

def needs_dispatch_check(data):
    """Reject only definite no-ops before paying for the JSON decoder."""
    # Escapes and wide encodings can hide any literal. MCP successes can
    # reset suppression even when they produce no output.
    if b"\\" in data or b"\0" in data or b"SessionStart" in data or b"mcp__" in data:
        return True
    if b'"Stop"' in data:
        return True
    if b"PreToolUse" in data and (route_candidate(data) or b"spawn_agent" in data
                                  or b'"Agent"' in data or b'"apply_patch"' in data):
        return True
    if b"PostToolUse" in data:
        # A text response can coexist with unrelated exit metadata.
        if b"command not found" in data or b": not found" in data:
            return True
        key = b'"exit_code"'
        if data.count(key) != 1:
            return True
        value = data.partition(key)[2].lstrip().removeprefix(b":").lstrip()
        return not value.startswith((b"0,", b"0}"))
    return False


def plain_startup(data):
    """Recognize only small ASCII objects with unescaped strings and simple counts.

    Any ambiguity defers to json.loads. This subset can only prove a no-op.
    """
    if len(data) > 4096 or b'"SessionStart"' not in data or b"\\" in data or not data.isascii():
        return None
    text = data.decode("ascii").strip(" ")
    if not text.isprintable():
        return None

    def take(token):
        nonlocal text
        if not text.startswith(token):
            raise ValueError
        text = text[1:].lstrip(" ")

    def string():
        nonlocal text
        if not text.startswith('"'):
            raise ValueError
        value, end, rest = text[1:].partition('"')
        if not end:
            raise ValueError
        text = rest.lstrip(" ")
        return value

    def fields(nested=False):
        nonlocal text
        take("{")
        result = {}
        while True:
            key = string()
            if key in result:
                raise ValueError
            take(":")
            if text.startswith('"'):
                result[key] = string()
            elif not nested and text.startswith("{"):
                result[key] = fields(True)
            else:
                rest = text.lstrip("0123456789")
                digits = text[:len(text) - len(rest)]
                if not digits or len(digits) > 9 or (digits.startswith("0") and digits != "0"):
                    raise ValueError
                result[key] = int(digits)
                text = rest.lstrip(" ")
            if text.startswith("}"):
                take("}")
                return result
            take(",")

    try:
        event = fields()
    except ValueError:
        return None
    if not text and event.get("hook_event_name") == "SessionStart":
        return event


def main():
    if sys.version_info < (3, 11):
        return
    data = sys.stdin.buffer.read(131073)
    if len(data) > 131072 or not needs_dispatch_check(data):
        return
    event = plain_startup(data)
    if event is None:
        import json
        event = json.loads(data)
    if not isinstance(event, dict):
        return
    kind = event.get("hook_event_name")
    if kind == "PreToolUse" and event.get("tool_name") == "Bash":
        command = (event.get("tool_input") or {}).get("command", "")
        if not isinstance(command, str):
            return
        encoded = b'"' + command.encode() + b'"'
        if not route_candidate(encoded):
            return
    elif kind == "PostToolUse":
        result = event.get("tool_response")
        if isinstance(result, str) and event.get("tool_name") == "Bash":
            if len(result) > 96 or ("command not found" not in result and ": not found" not in result):
                return
        elif not isinstance(result, dict):
            return
        elif event.get("tool_name") == "Bash" and result.get("exit_code") != 127:
            return
        elif not any(key in result for key in ("isError", "code", "structuredContent", "exit_code")):
            return
    elif kind not in ("SessionStart", "PreToolUse", "Stop"):
        return
    session = event.get("session_id")
    if not isinstance(session, str) or not session:
        return
    import os
    sys.pycache_prefix = os.devnull
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
    if kind == "SessionStart":
        from reinsly.profiles import ProjectFiles, simple_opt_out
        cwd = event.get("cwd")
        if not isinstance(cwd, str) or not os.path.isabs(cwd):
            return
        with ProjectFiles() as files:
            files.select(cwd, discover=True)
            if simple_opt_out(files.settings):
                return
            from reinsly.config import resolve_project
            config = resolve_project(files)
        import json
        from reinsly.hooks import dispatch_resolved
        response = dispatch_resolved(json.loads(data), config)
    else:
        from reinsly.hooks import dispatch
        response = dispatch(event)
    if response:
        print(json.dumps(response))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, AttributeError, TypeError, KeyError, RecursionError, RuntimeError):
        # Optional guidance must not expose raw event details.
        pass
