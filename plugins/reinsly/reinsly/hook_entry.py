"""Isolated interpreter entry point. Ignore malformed and oversized events."""
import json
import sys


def main():
    if sys.version_info < (3, 11):
        return
    data = sys.stdin.buffer.read(131073)
    if len(data) > 131072:
        return
    event = json.loads(data)
    if not isinstance(event, dict):
        return
    kind = event.get("hook_event_name")
    if kind == "PreToolUse":
        command = (event.get("tool_input") or {}).get("command", "")
        if not command.startswith(("cat ", "rtk cat ", "xcodebuild ")) and ".log" not in command:
            return
    elif kind == "PostToolUse":
        result = event.get("tool_response")
        if not isinstance(result, dict):
            return
        if event.get("tool_name") == "Bash" and result.get("exit_code") != 127:
            return
        if not any(key in result for key in ("isError", "code", "structuredContent", "exit_code")):
            return
    elif kind != "SessionStart":
        return
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from reinsly.hooks import dispatch
    response = dispatch(event)
    if response:
        print(json.dumps(response))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, AttributeError, TypeError, KeyError, RecursionError):
        # Optional guidance must not expose raw event details.
        pass
