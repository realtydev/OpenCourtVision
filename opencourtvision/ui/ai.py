"""Thin, stubbed, off-by-default AI hook for `ocv ui` (phase 1).

There is no model, no key, and no network behind this hook. It exists only
so phase 2 (coach assistant, insights, natural-language search) has a seam
to land in without a rewrite. The core UI works with the hook off.
"""


class AIHook:
    """Disabled AI hook. Every capability reports itself as unavailable."""

    def __init__(self, enabled=False):
        self.enabled = False
        self._requested = bool(enabled)

    def status(self):
        return {"enabled": False, "reason": "AI hook is stubbed in phase 1 (no model, no keys, no network)"}

    def summarize(self, match):
        raise RuntimeError("AI hook is disabled in phase 1")

    def search(self, match, query):
        raise RuntimeError("AI hook is disabled in phase 1")
