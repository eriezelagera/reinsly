import json

from .config import ConfigError, PARENTS


def explain(config, key=None, overrides=False, risk=None):
    if key and key not in config.history:
        raise ConfigError("Unknown or unset setting")
    settings = {}
    for name, history in sorted(config.history.items()):
        if key and key != name:
            continue
        if overrides and history[-1]["source"] != "project":
            continue
        settings[name] = {**history[-1], "history": history}
        if name in PARENTS:
            active = config.hook_setting(name)
            settings[name].update(effective=active, event=PARENTS[name],
                                  owner="core" if active and active != "off" else "unassigned")
    report = {"schema_version": config.version, "layers": config.sources, "settings": settings,
            "external_policy": "unknown", "approval_mode": config.get("governance.approval.mode"),
            "required_capabilities": config.get("policy.required_capabilities")}
    if risk is not None:
        report.update(risk=risk, requirements=config.requirements(risk), policy_digest=config.policy_digest(),
                      mode=config.get("governance.mode", "off"))
    return report


def render(report):
    lines = [" → ".join(report["layers"]), "External policy: unknown"]
    for name, item in report["settings"].items():
        changes = (step["source"] + "=" + json.dumps(step["value"]) for step in item["history"])
        lines.append(f"{name:36} " + " → ".join(changes))
        if "effective" in item:
            lines[-1] += f" ({item['event']}, {item['owner']}, effective={json.dumps(item['effective'])})"
    if "requirements" in report:
        lines.append(f'{report["risk"]} ({report["mode"]}) · policy {report["policy_digest"]}')
        for phase, ids in report["requirements"].items():
            lines.append(f"{phase:12} " + (", ".join(ids) or "none"))
    return "\n".join(lines)
