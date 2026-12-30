"""Bounded polling of an explicitly supplied, read-only status check."""
import os
from pathlib import Path
import signal
import subprocess
import time

from .scratch import private_directory


def probe(command, remaining):
    process = None

    def quiescent():
        if process is None:
            return True
        try:
            os.killpg(process.pid, 0)
        except ProcessLookupError:
            return True
        return False

    with private_directory("check", quiescent=quiescent) as scratch:
        env = dict(os.environ, TMPDIR=scratch, TEMP=scratch, TMP=scratch)
        with subprocess.Popen(command, env=env, start_new_session=True,
                              stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL) as process:
            try:
                return process.wait(timeout=remaining)
            finally:
                if process.poll() is None:
                    try:
                        # Only the unreaped leader of our fresh session owns this group.
                        if os.getpgid(process.pid) == process.pid:
                            os.killpg(process.pid, signal.SIGKILL)
                        else:
                            process.kill()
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
