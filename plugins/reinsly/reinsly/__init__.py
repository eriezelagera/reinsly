"""Local, offline engineering workflow helpers."""


def __getattr__(name):
    """Silent hooks do not need a package path or bundled profiles."""
    if name != "PACKAGE":
        raise AttributeError(name)
    from pathlib import Path
    global PACKAGE
    PACKAGE = Path(__file__).resolve().parents[1]
    return PACKAGE
