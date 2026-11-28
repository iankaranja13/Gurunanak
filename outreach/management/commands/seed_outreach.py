"""Synthetic outreach data: 2 camps with referrals, discharges with follow-ups. Owner: Rich.

Idempotent and safe to call from seed_demo (Delton): it reuses wards, clinics and patients that
already exist and only adds the minimum it needs. All names are synthetic.
"""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from clinical.models import Admission, Bed, Department, Ward
from core.roles import Role
from frontdesk.models import Clinic
from identity.models import Patient
from identity.services import create_patient
from outreach.models import Camp, CampReferral, ContactAttempt, FollowUp, FollowUpStatus, Outcome, ReferralStatus

PATIENTS = [  # first, middle, last, phone, sex
    ("Mary", "Wanjiru", "Kamau", "254712345678", "F"),
    ("John", "", "Otieno", "254722111222", "M"),
    ("Fatuma", "Abdi", "Hassan", "254733444555", "F"),
    ("Peter", "Kiprono", "Rotich", "254701987654", "M"),
    ("Grace", "Akinyi", "Odhiambo", "254711222333", "F"),
    ("Joseph", "", "Mutua", "254798765432", "M"),
    # Still on Ward B, to discharge live in the demo:
    ("Esther", "Njeri", "Wairimu", "254720555666", "F"),
    ("Ali", "", "Omar", "254741333444", "M"),
    ("Lucy", "Moraa", "Nyaboke", "", "F"),  # no phone: discharge screen asks staff to verify
]

# participant, phone as written at the camp, reason, clinic, status
CAMP_A = [
    ("Mary W. Kamau", "0712 345 678", "BP 168/104, recheck", "Medical Outpatient", ReferralStatus.WAITING),
    ("Kamau Mary", "+254712345678", "Random sugar 14.2", "Medical Outpatient", ReferralStatus.WAITING),
    ("Otieno John", "0722111222", "Cough > 3 weeks", "Medical Outpatient", ReferralStatus.BOOKED),
    ("Halima Noor", "0745 000 111", "Vision screening failed", "Eye Clinic", ReferralStatus.WAITING),
    ("Brian Kiplagat", "", "BMI 34, counselling", "Medical Outpatient", ReferralStatus.UNREACHABLE),
]
CAMP_B = [
    ("Baby Achieng Ouma", "0700 123 456", "Underweight for age", "Paediatrics", ReferralStatus.WAITING),
    ("Mtoto Wanjiku", "0711 999 888", "Not up to date on vaccines", "Paediatrics", ReferralStatus.WAITING),
    ("Fatuma Hassan", "0733444555", "Anaemia suspected", "Medical Outpatient", ReferralStatus.BOOKED),
]


class Command(BaseCommand):
    help = "Load synthetic camps, referrals and discharge follow-ups."

    @transaction.atomic
    def handle(self, *args, **options):
        if Camp.objects.exists():
            self.stdout.write("seed_outreach: camps already exist, skipping.")
            return
        User = get_user_model()
        doctor = User.objects.filter(role=Role.DOCTOR).first()
        nurse = User.objects.filter(role=Role.NURSE).first()
        if doctor is None or nurse is None:
            self.stderr.write("seed_outreach: run create_demo_users first.")
            return

        medicine, _ = Department.objects.get_or_create(name="Medicine")
        paeds, _ = Department.objects.get_or_create(name="Paediatrics")
        clinics = {
            "Medical Outpatient": Clinic.objects.get_or_create(
                name="Medical Outpatient", defaults={"department": medicine}
            )[0],
            "Paediatrics": Clinic.objects.get_or_create(name="Paediatrics", defaults={"department": paeds})[0],
            "Eye Clinic": Clinic.objects.get_or_create(name="Eye Clinic", defaults={"department": medicine})[0],
        }
        ward, _ = Ward.objects.get_or_create(name="Ward B", defaults={"department": medicine})
        beds = [Bed.objects.get_or_create(ward=ward, label=f"B-{n:02d}")[0] for n in range(10, 19)]

        patients = []
        for first, middle, last, phone, sex in PATIENTS:
            p = Patient.objects.filter(first_name=first, last_name=last, phone=phone).first()
            patients.append(
                p or create_patient(first_name=first, middle_name=middle, last_name=last, phone=phone, sex=sex)
            )

        now = timezone.now()
        # Discharges: the outreach signal creates the FollowUp for each one.
        plan = [  # patient, days since discharge, calls
            (0, 8, [Outcome.IMPROVED]),
            (1, 7, [Outcome.NO_ANSWER]),
            (2, 9, [Outcome.WORSE]),
            (3, 10, [Outcome.NO_ANSWER, Outcome.NO_ANSWER]),
            (4, 6, []),
            (5, 3, []),
        ]
        for (idx, days, calls), bed in zip(plan, beds[:6], strict=True):
            adm = Admission.objects.create(
                patient=patients[idx],
                bed=bed,
                doctor=doctor,
                admitted_at=now - timedelta(days=days + 4),
                discharged_at=now - timedelta(days=days),
            )
            follow_up = FollowUp.objects.get(admission=adm)
            for outcome in calls:
                ContactAttempt.objects.create(
                    follow_up=follow_up,
                    outcome=outcome,
                    staff=nurse,
                    service_rating=4 if outcome == Outcome.IMPROVED else None,
                )
            if Outcome.WORSE in calls or calls.count(Outcome.NO_ANSWER) >= 2:
                follow_up.status = FollowUpStatus.ESCALATED
            elif calls and calls[-1] != Outcome.NO_ANSWER:
                follow_up.status = FollowUpStatus.DONE
            follow_up.save(update_fields=["status"])

        for idx, bed, days in [(6, beds[6], 3), (7, beds[7], 2), (8, beds[8], 1)]:
            Admission.objects.create(
                patient=patients[idx], bed=bed, doctor=doctor, admitted_at=now - timedelta(days=days)
            )

        from identity.resolver import normalise_phone

        for camp_name, place, days_ago, rows in [
            ("Eastleigh community camp", "Eastleigh Social Hall", 12, CAMP_A),
            ("Kibera child health day", "Olympic Primary School", 5, CAMP_B),
        ]:
            camp = Camp.objects.create(
                name=camp_name, place=place, date=timezone.localdate() - timedelta(days=days_ago)
            )
            for name, phone, reason, clinic, status in rows:
                r = CampReferral.objects.create(
                    camp=camp,
                    participant_name=name,
                    participant_phone=normalise_phone(phone),
                    reason=reason,
                    referred_to=clinics[clinic],
                    status=status,
                )
                if status == ReferralStatus.UNREACHABLE:
                    for _ in range(2):
                        ContactAttempt.objects.create(referral=r, outcome=Outcome.NO_ANSWER, staff=nurse)
        self.stdout.write(
            self.style.SUCCESS("seed_outreach: 2 camps, 8 referrals, 6 discharges with follow-ups, 3 on the ward.")
        )
