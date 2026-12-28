import json

from .config import ConfigError


def explain(config, key=None, overrides=False):
    if key and key not in config.history:
        raise ConfigError("Unknown or unset setting")
    settings = {}
    for name, history in sorted(config.history.items()):
        if key and key != name:
            continue
        if overrides and history[-1]["source"] != "project":
            continue
        settings[name] = {**history[-1], "history": history}
    return {"schema_version": 1, "layers": config.sources, "settings": settings,
            "external_policy": "unknown",
            "required_capabilities": config.get("policy.required_capabilities")}


def render(report):
    lines = [" → ".join(report["layers"]), "External policy: unknown"]
    for name, item in report["settings"].items():
        changes = (step["source"] + "=" + json.dumps(step["value"]) for step in item["history"])
        lines.append(f"{name:36} " + " → ".join(changes))
    return "\n".join(lines)
