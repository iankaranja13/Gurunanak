"""Template tags other screens can use.

Ward board (Mike): put a discharge button on each occupied bed card.

    {% load outreach %}
    {% discharge_button admission %}

Renders nothing for roles that can't discharge, or if the patient is already discharged.
"""

from django import template

from outreach.permissions import can_discharge

register = template.Library()


@register.inclusion_tag("outreach/_discharge_button.html", takes_context=True)
def discharge_button(context, admission) -> dict:
    request = context.get("request")
    show = (
        request is not None
        and admission is not None
        and admission.discharged_at is None
        and can_discharge(request.user)
    )
    return {"admission": admission, "show": show, "next": request.get_full_path() if request else ""}
