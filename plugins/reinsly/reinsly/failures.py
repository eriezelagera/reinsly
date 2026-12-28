"""Recognize infrastructure errors without capturing error text."""
CODES = {
    "rtk": ("shell", {"command_not_found", "unavailable"}),
    "mdq": ("markdown", {"command_not_found", "unavailable"}),
    "serena": ("semantic", {"project_mismatch", "not_connected", "no_active_project"}),
    "context-mode": ("context", {"invalid_scope", "not_connected"}),
    "mobilebuildmcp": ("apple_build", {"missing_defaults", "destination_unavailable", "not_connected"}),
}


def classify(event):
    provider, code = event.get("provider"), event.get("code")
    if not isinstance(provider, str) or not isinstance(code, str):
        return None
    capability, codes = CODES.get(provider, (None, ()))
    return capability if code in codes else None
