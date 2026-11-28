"""Medicine-request fix list — owner: Arthur.

Required fields are an ASSUMPTION (question for the hospital panel); label them so in the UI.
"""

REQUIRED_FIELDS = ("medicine", "strength", "form", "reason", "attachment")


def fix_list(request) -> list[str]:
    """Plain-language list of what must be fixed before submission. Empty list = ready."""
    raise NotImplementedError("Arthur: implement fix list")
