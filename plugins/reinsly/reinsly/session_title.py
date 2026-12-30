"""Opt-in titles for the active local Codex thread. No model turns or transcript reads."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import threading
import time

from .hooks import session_scope
from .scratch import private_directory
from .profiles import project_root
from .state import digest, load_state, update_state


@contextmanager
def connection():
    binary = shutil.which("codex")
    if not binary or not Path(binary).is_absolute() or Path(binary).resolve().is_relative_to(project_root(Path.cwd())):
        raise ValueError("Unavailable host")
    with private_directory("title") as scratch, subprocess.Popen(
        [binary, "app-server", "--disable", "hooks"], cwd=scratch, text=True,
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
    ) as host:
        stopped = False
        lock = threading.Lock()

        def stop():
            nonlocal stopped
            with lock:
                if not stopped:
                    host.kill()
                    stopped = True

        timer = threading.Timer(10, stop)
        timer.start()
        sequence = 0

        def request(method, **params):
            nonlocal sequence
            sequence += 1
            host.stdin.write(json.dumps(dict(id=sequence, method=method, params=params)) + "\n")
            host.stdin.flush()
            for line in host.stdout:
                msg = json.loads(line)
                if not isinstance(msg, dict) or ("id" in msg and "method" in msg):
                    raise ValueError("Unexpected host request")
                if msg.get("id") == sequence:
                    if not isinstance(msg.get("result"), dict):
                        raise ValueError("Host request failed")
                    return msg["result"]
            raise ValueError("Host stopped")

        try:
            request("initialize", clientInfo=dict(name="reinsly_title", version="1"))
            host.stdin.write('{"method":"initialized"}\n')
            host.stdin.flush()
            yield request
        finally:
            timer.cancel()
            stop()


def current_thread(scope, request):
    data = request("thread/read", threadId=scope.session, includeTurns=False).get("thread")
    if (not isinstance(data, dict) or data.get("id") != scope.session or data.get("parentThreadId")
            or data.get("agentRole") or data.get("ephemeral") or "name" not in data
            or (data["name"] is not None and not isinstance(data["name"], str))
            or not isinstance(data.get("cwd"), str) or not Path(data["cwd"]).is_absolute()
            or project_root(Path(data["cwd"]).resolve()) != Path(scope.workspace).resolve()):
        raise ValueError("Thread or workspace mismatch")
    return data


def _current(scope, request):
    return current_thread(scope, request)["name"]


def apply_title(scope, task, request):
    previous = load_state(scope, time.time()).get("title", [])
    if "pending" in previous or "preserved" in previous:
        return "preserved"
    current = _current(scope, request)
    if (previous and previous != [digest(current)]) or (not previous and current):
        if not update_state(scope, {"title": ["preserved"]}, time.time()):
            raise ValueError("Unavailable title state")
        return "preserved"
    if current == task:
        return "unchanged"

    # Reserve before writing. An interrupted or ambiguous write leaves the guard in place.
    if not update_state(scope, {"title": ["pending"]}, time.time(), claim=True):
        return "preserved"
    if _current(scope, request) != current:
        return "preserved"
    request("thread/name/set", threadId=scope.session, name=task)
    if _current(scope, request) != task:
        raise ValueError("Unverified write")
    if not update_state(scope, {"title": [digest(task)]}, time.time(),
                        remove={"title": previous + ["pending"]}):
        raise ValueError("Title ownership unverified")
    return "updated"


def rename(root, config, task):
    if not config.get("session.auto_title"):
        return "disabled"
    thread = os.environ.get("CODEX_THREAD_ID")
    if (not thread or not task or len(task) > 64 or not task.isprintable() or task.strip() != task
            or not re.fullmatch(r"[\w][\w +.,()\-–—]*", task) or re.search(r"[\w-]{25,}", task)):
        raise ValueError("Expected an active thread and a short task label")
    scope = session_scope(root, thread, config)
    if not scope.session:
        raise ValueError("Unsafe scope")
    with connection() as request:
        return apply_title(scope, task, request)
