"""Read tunable rules from the Setting table, falling back to these defaults.

Add new keys to DEFAULTS (ask Nelson) so every screen agrees on the same value.
"""

from typing import Any

DEFAULTS: dict[str, tuple[Any, str]] = {
    # Resolver bands (0-100). Owner: Ian.
    "resolver.band_likely": (85, "Score at or above this is 'likely same person'"),
    "resolver.band_review": (60, "Score at or above this is 'needs review'"),
    # Staffing. Owner: Arthur.
    "staffing.rest_hours": (11, "Minimum rest hours between shifts (assumption)"),
    "staffing.weekly_cap_hours": (52, "Maximum hours per week (assumption)"),
    # Lab status. Owner: Nelson.
    "lab.default_stale_hours": (24, "Hours before a lab step is flagged stale if the test has no turnaround"),
    # Follow-up. Owner: Rich.
    "followup.max_attempts": (2, "No-answer attempts before escalation"),
    # Claude is off unless the hospital turns it on.
    "claude.enabled": (False, "Allow Claude drafts for visit notes"),
}


def get(key: str) -> Any:
    from core.models import Setting

    row = Setting.objects.filter(key=key).first()
    if row is not None:
        return row.value
    if key not in DEFAULTS:
        raise KeyError(f"Unknown setting '{key}'. Add it to core.settings_store.DEFAULTS.")
    return DEFAULTS[key][0]
