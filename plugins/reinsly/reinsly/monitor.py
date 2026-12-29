"""Bounded polling of an explicitly supplied, read-only status check."""
import os
from pathlib import Path
import signal
import subprocess
import tempfile
import time


def probe(command, remaining):
    with tempfile.TemporaryDirectory(prefix="reinsly-check-") as scratch:
        env = dict(os.environ, TMPDIR=scratch, TEMP=scratch, TMP=scratch)
        with subprocess.Popen(command, env=env, start_new_session=True,
                              stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL) as process:
            try:
                return process.wait(timeout=remaining)
            finally:
                if process.returncode is None:
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass


def wait_for(command, timeout, interval):
    if (not command or not Path(command[0]).is_absolute() or
            type(timeout) is not int or type(interval) is not int
            or not 1 <= timeout <= 86400 or interval < 1):
        raise ValueError("Expected an absolute check path and positive seconds, timeout up to one day")
    deadline = time.monotonic() + timeout
    while (remaining := deadline - time.monotonic()) > 0:
        try:
            status = probe(command, remaining)
        except subprocess.TimeoutExpired:
            break
        if status != 75:
            return 0 if status == 0 else 1
        if deadline - time.monotonic() <= interval:
            break
        time.sleep(interval)
    return 124
