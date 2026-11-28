"""Demo clinics, keywords, slots and booking requests — owner: Nelson. Called from seed_demo.

Synthetic data only. Deterministic so every reset looks the same.
"""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.utils import timezone

from clinical.models import Department
from core.roles import Role
from frontdesk.models import AppointmentSlot, BookingRequest, Channel, Clinic
from frontdesk.services import create_request
from identity.resolver import normalise_phone

CLINICS = {
    "Paediatrics": (
        ["child", "baby", "paediatric", "paediatrics", "son", "daughter"],
        ["watoto", "mtoto", "kliniki ya watoto"],
    ),
    "Maternity": (
        ["pregnant", "antenatal", "maternity", "pregnancy"],
        ["mjamzito", "kliniki ya akina mama", "uja uzito"],
    ),
    "Eye Clinic": (["eye", "eyes", "vision", "glasses"], ["macho", "miwani"]),
    "Dental": (["tooth", "teeth", "dental", "dentist"], ["meno", "jino"]),
    "Cardiology": (
        ["heart", "chest", "chest pain", "blood pressure", "cardiology"],
        ["moyo", "presha", "shinikizo la damu"],
    ),
    "General Outpatient": (["general", "fever", "check up", "checkup"], ["homa", "daktari wa kawaida"]),
}

REQUESTS = [
    (Channel.PHONE, "Amina Hassan", "0722 100 200", "Nataka kuleta mtoto kwa kliniki ya watoto, ana homa", 26),
    (Channel.WALK_IN, "Peter Mwangi", "0711 222 333", "I need my eyes checked, I can't read well", 6),
    (Channel.PHONE, "Grace Achieng", "+254 733 444 555", "Mimi ni mjamzito, nataka kuona daktari", 2),
    (Channel.PHONE, "John Kamau", "0700 999 888", "My chest hurts when I climb stairs", 1),
    (Channel.WALK_IN, "Fatuma Ali", "0799 111 000", "Nina maumivu ya jino", 0.5),
    (Channel.PHONE, "Samuel Otieno", "0712 765 432", "I want to talk to someone about my results", 3),
]

SLOT_MINUTES = 20
SLOTS_PER_DAY = 6
DAYS = 5


def seed() -> None:
    User = get_user_model()
    doctors = list(User.objects.filter(role=Role.DOCTOR))
    if not doctors:
        raise RuntimeError("Run create_demo_users first: slots need a doctor.")

    for name, (en, sw) in CLINICS.items():
        department, _ = Department.objects.get_or_create(name=name)
        Clinic.objects.update_or_create(
            name=name, defaults={"department": department, "keywords_en": en, "keywords_sw": sw}
        )

    today = timezone.localtime().replace(hour=9, minute=0, second=0, microsecond=0)
    for index, clinic in enumerate(Clinic.objects.order_by("name")):
        doctor = doctors[index % len(doctors)]
        for day in range(1, DAYS + 1):
            for n in range(SLOTS_PER_DAY):
                start = today + timedelta(days=day, minutes=n * SLOT_MINUTES * 2)
                AppointmentSlot.objects.get_or_create(
                    clinic=clinic,
                    start=start,
                    defaults={"doctor": doctor, "end": start + timedelta(minutes=SLOT_MINUTES)},
                )

    now = timezone.now()
    for channel, name, phone, text, hours_ago in REQUESTS:
        if BookingRequest.objects.filter(caller_name=name).exists():
            continue
        request = create_request(
            user=None, channel=channel, caller_name=name, caller_phone=normalise_phone(phone), raw_text=text
        )
        BookingRequest.objects.filter(pk=request.pk).update(created_at=now - timedelta(hours=hours_ago))
