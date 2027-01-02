# Run one project check

Use `reinsly-flow` when a repository already defines its phases in an approved Python gate. Prefer a project's existing launcher if it has one. Skip this helper if `harness.enabled=false` or `harness.exclude` includes `reinsly-flow`. Required project checks still apply.

From the project root, set `CORE` to the active Reinsly plugin root. Use Python 3.11+ and keep the plugin together. Supply a relative path to an inspected, trusted Python file followed by a phase and its arguments.

```sh
python3 -IB "$CORE/helpers/reinsly-flow/helper.py" tools/checks.py verify --target api
```

For example, in a disposable project where `tools/checks.py` contains the following code, the command exits 0. Changing `verify` to `release` exits 7. A missing file or phase fails before launch.

```python
import sys

sys.exit(0 if sys.argv[1:] == ["verify", "--target", "api"] else 7)
```

The helper verifies the harness setting and file path, then replaces itself with the current Python interpreter using `-IB`. It passes arguments literally without a shell. The script must support isolated Python imports. The helper rejects paths outside the project, symlinks and non-Python targets. Launch and usage errors exit 2.

The gate inherits the working directory, environment and standard streams. It owns output limits, execution time, effects, evidence and exit status. Only run authorized phases. A name like `push` can have real effects in another project. This helper supplies no phases, risk rules, review requirements or delivery permission.
