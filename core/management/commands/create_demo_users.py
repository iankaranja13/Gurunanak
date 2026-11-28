from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from core.roles import Role

# One demo account per role. Synthetic people only.
DEMO_USERS = [
    ("reception", "Grace", "Wambui", Role.RECEPTIONIST),
    ("nurse", "Esther", "Chebet", Role.NURSE),
    ("doctor", "Daniel", "Ochieng", Role.DOCTOR),
    ("lab", "Faith", "Njeri", Role.LAB),
    ("pharmacist", "Samuel", "Kiprop", Role.PHARMACIST),
    ("supervisor", "Mercy", "Atieno", Role.SUPERVISOR),
    ("admin", "Admin", "User", Role.ADMIN),
]


class Command(BaseCommand):
    help = "Create or reset one demo login per role (password from KAMILISHA_DEMO_PASSWORD)."

    def handle(self, *args, **options):
        User = get_user_model()
        for username, first, last, role in DEMO_USERS:
            user, _ = User.objects.update_or_create(
                username=username,
                defaults={"first_name": first, "last_name": last, "role": role, "is_active": True},
            )
            user.is_staff = user.is_superuser = role == Role.ADMIN
            user.set_password(settings.DEMO_PASSWORD)
            user.save()
        self.stdout.write(self.style.SUCCESS(f"{len(DEMO_USERS)} demo users ready."))
