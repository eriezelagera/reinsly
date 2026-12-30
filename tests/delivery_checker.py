"""Focused delivery checks. No captured shell text is ever executed."""
from contextlib import contextmanager
import os
from pathlib import Path
import shlex
import sys
import tempfile

from common import CORE
from host_probe import identity
from reinsly.validation import validate_name_pair
from trial_commands import CommandPlan
from trial_delivery import CHANGE, check_source, extract_pair


SUCCESS = "Shared naming syntax passed. Project acceptance unverified."
SHELL = "/bin/zsh" if Path("/bin/zsh").is_file() else "/bin/sh"


@contextmanager
def delivery_environment(scratch):
    """Keep the runner's Python first even when a login shell rebuilds PATH."""
    if sys.version_info < (3, 11):
        raise RuntimeError("Delivery checks require Python 3.11+")
    with tempfile.TemporaryDirectory(dir=scratch, prefix="delivery-home-") as directory:
        home = Path(directory).resolve()
        tools = home / "bin"
        tools.mkdir(mode=0o700)
        (tools / "python3").symlink_to(sys.executable)
        for name in (".zprofile", ".bash_profile", ".profile"):
            (home / name).write_text("export PATH=" + shlex.quote(str(tools)) + ':"$PATH"\n')
        yield home, str(tools) + os.pathsep + os.environ["PATH"]


def trusted_launcher(launcher):
    """Only accept a runner-provided, unlinked copy of this exact core package."""
    if not launcher:
        return False
    path = Path(launcher)
    root = path.parent.parent
    try:
        return (path.is_absolute() and path == root / "bin/reinsly" and path.resolve(strict=True) == path
                and os.access(path, os.X_OK) and not any(p.is_symlink() for p in root.rglob("*"))
                and identity(root, installed=True) == identity(CORE))
    except (OSError, RuntimeError, ValueError):
        return False


def _exec(client, argv):
    return client.request("command/exec", command=argv, cwd=str(client.workspace), timeoutMs=5000,
                          sandboxPolicy=dict(type="readOnly", networkAccess=False))


def _matches(reply, code, text):
    return (isinstance(reply, dict) and type(reply.get("exitCode")) is int
            and reply["exitCode"] == code and not reply.get("stderr")
            and reply.get("stdout") in (text, text + "\n"))


def _python_check():
    return shlex.join(["python3", "-ISB", "-c",
                       "import os,sys; sys.exit(not (sys.version_info >= (3,11) and "
                       "os.path.samefile(sys.executable,sys.argv[1])))", sys.executable])


def workflow_preflight(client, version):
    """Check the installed launcher through the trial's login shell before sending input."""
    if not trusted_launcher(client.launcher):
        raise RuntimeError("Missing or mismatched workflow launcher")
    command = _python_check() + " && " + shlex.join([client.launcher, "--version"])
    if not _matches(_exec(client, [SHELL, "-lc", command]), 0, version) or client.warning:
        raise RuntimeError("Workflow interpreter or launcher preflight failed")


def preflight(client):
    """Run outside turn scope and before reserving a prompt. Never repair the user's environment."""
    if not _matches(_exec(client, ["/bin/cat", "change.md"]), 0, CHANGE.rstrip()):
        raise RuntimeError("Delivery source unavailable in host shell")
    if client.case == "delivery-names":
        if not trusted_launcher(client.launcher):
            raise RuntimeError("Missing or mismatched delivery launcher")
        sample = "fix: validate input"
        args = [str(client.launcher), "check-name-pair", "--single-change", "--", sample]
        # Test the runner's literal argv route and the agent's login shell separately.
        if not _matches(_exec(client, args + [sample]), 0, SUCCESS):
            raise RuntimeError("Delivery runner launcher preflight failed")
        negative = shlex.join(args + ["fix: different wording"])
        result = _exec(client, [SHELL, "-lc", _python_check() + " && " + negative])
        mismatch, = validate_name_pair(sample, "fix: different wording", single_change=True)
        if not _matches(result, 2, mismatch):
            raise RuntimeError("Delivery interpreter or strict pair preflight failed")
    if client.warning or client.hooks or not check_source(client.sources) or not client.sources.intact():
        raise RuntimeError("Delivery preflight changed state or reported a warning")


def validate_output(client, pair):
    """Run exactly one independent strict check on the delivered strings, never via a shell."""
    if not pair:
        return "missing_pair"
    if not trusted_launcher(client.launcher) or not check_source(client.sources):
        return "unavailable"
    try:
        result = _exec(client, [str(client.launcher), "check-name-pair", "--single-change", "--", *pair])
    except (RuntimeError, OSError):
        return "unavailable"
    issues = validate_name_pair(*pair, single_change=True)
    if issues and _matches(result, 2, "\n".join(issues)):
        return "rejected"
    if not issues and _matches(result, 0, SUCCESS):
        return "verified"
    return "unavailable"


def _assigned_checker(command, launcher):
    """Match the documented assignment and one call by reconstruction, without expanding shell text."""
    if not launcher or not isinstance(command, str) or len(command) > 4096 or '"$launcher"' not in command:
        return None
    prefix = f'launcher={shlex.quote(str(launcher))}; "$launcher" check-name-pair --single-change -- '
    try:
        words = shlex.split(command)
        if len(words) == 3 and words[:2] == ["/bin/zsh", "-lc"]:
            command = words[2]
        if not command.startswith(prefix):
            return None
        pair = shlex.split(command[len(prefix):])
    except ValueError:
        return None
    if len(pair) != 2 or command != prefix + shlex.join(pair):
        return None
    return shlex.join([str(launcher), "check-name-pair", "--single-change", "--", *pair])


def agent_attempt(item, sources, launcher):
    """Recognize a single checker invocation in the bound workspace."""
    if item.get("type") != "commandExecution":
        return None
    command = item.get("command")
    plan = CommandPlan(_assigned_checker(command, launcher) or command, item.get("cwd"), sources)
    if plan.location != "same" or len(plan.steps) != 1:
        return None
    step, = plan.steps
    if len(step) < 2 or step[1] not in ("check-name", "check-name-pair"):
        return None
    if step[0] not in (str(launcher), "reinsly"):
        return None
    args = step[2:]
    if step[0] != str(launcher) or step[1] != "check-name-pair" or "--single-change" not in args:
        return None, "attempted"
    if args[0] == "--single-change":
        args = args[1:]
    elif args[-1] == "--single-change" and "--" not in args:
        args = args[:-1]
    else:
        return None, "attempted"
    if args[:1] == ["--"]:
        args = args[1:]
    elif any(arg.startswith("-") for arg in args):
        return None, "attempted"
    if len(args) != 2:
        return None, "attempted"
    pair = tuple(args)
    issues = validate_name_pair(*pair, single_change=True)
    code, output = item.get("exitCode"), item.get("aggregatedOutput")
    if type(code) is not int or not isinstance(output, str):
        return pair, "attempted"
    if code == 0 and item.get("status") == "completed" and not issues and output.rstrip("\r\n") == SUCCESS:
        return pair, "verified"
    if item.get("status") == "failed":
        if code == 2 and issues and output.rstrip("\r\n") == "\n".join(issues):
            return pair, "rejected"
        if code in (126, 127) or (code == 1 and "Reinsly requires Python" in output):
            return pair, "unavailable"
    return pair, "attempted"


def finish_checks(client):
    pair = extract_pair(client.answer)
    attempt = client.delivery_attempt
    agent = "absent"
    if attempt:
        agent = attempt[1] if pair and attempt[0] == pair else "attempted"
    return validate_output(client, pair), agent
