from core.roles import Role

# Who may discharge a patient. Reception can see follow-ups but never discharges.
DISCHARGE_ROLES = (Role.NURSE, Role.DOCTOR, Role.SUPERVISOR, Role.ADMIN)


def can_discharge(user) -> bool:
    return getattr(user, "is_authenticated", False) and user.role in DISCHARGE_ROLES
