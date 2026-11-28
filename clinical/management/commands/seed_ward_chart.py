"""Demo fixture for the ward board and patient chart — owner: Mike.

Superseded by Delton's seed_demo (run by `make reset`), which now loads wards, both Ahmeds,
aliases, labs and shifts. Kept for an empty database or a quick standalone check: if the Ahmeds
already exist, nothing is created. Synthetic people only.

    python manage.py seed_ward_chart

Loads:
- Wards A, B, C with beds; both Ahmeds on Ward B (the demo banner), plus Otieno/Otiyeno on Ward A
  and Wanjiru/Wanjiro on Ward C. Fatuma/Fatma Hassan sit on different wards (amber, not red).
- Control names that must NOT alert: John/Jane Kamau, Mary Achieng/Mary Akinyi.
- Mary Wanjiku Kamau as two linked records: CBC on one, FBC on the other (one test on the chart),
  a result ready with no review, and an unsigned note.
- A duplicate pair awaiting review (amber score) and staff on shift now, with one uncovered shift.
"""

from datetime import date, datetime, timedelta

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from clinical.models import (
    Admission,
    Bed,
    ClinicalNote,
    Department,
    LabOrder,
    LabStatusEvent,
    LabStep,
    NoteStatus,
    ServiceAlias,
    ServiceCatalogue,
    Visit,
    Ward,
)
from core.roles import Role
from frontdesk.models import Clinic
from identity.models import Band, Decision, MatchCandidate, MatchDecision, Patient, PersonLink
from identity.services import create_patient
from staffing.models import Shift, ShiftStatus, Staff

SERVICES = [
    # code, standard name, department, turnaround hours, [(alias, language), ...]
    (
        "FBC",
        "Full Blood Count",
        "Laboratory",
        4,
        [
            ("CBC", "en"),
            ("FBC", "en"),
            ("Full Haemogram", "en"),
            ("Haemogram", "en"),
            ("Complete Blood Count", "en"),
            ("Hemogram", "en"),
        ],
    ),
    (
        "UEC",
        "Urea, Electrolytes and Creatinine",
        "Laboratory",
        6,
        [("U/E", "en"), ("UEC", "en"), ("U&E", "en"), ("Renal function", "en")],
    ),
    (
        "BSMPS",
        "Malaria Parasites (Blood Slide)",
        "Laboratory",
        2,
        [("BS for MPS", "en"), ("MPS", "en"), ("Malaria smear", "en"), ("Kipimo cha malaria", "sw")],
    ),
    ("RBS", "Random Blood Sugar", "Laboratory", 1, [("RBS", "en"), ("Random glucose", "en"), ("Sukari", "sw")]),
    ("CXR", "Chest X-ray", "Radiology", 12, [("CXR", "en"), ("Chest xray", "en")]),
]

DOCTORS = [
    ("doctor", "Daniel", "Ochieng"),
    ("dr.wekesa", "Amina", "Wekesa"),
    ("dr.mutua", "Kevin", "Mutua"),
]


class Command(BaseCommand):
    help = "Load the ward board and patient chart demo (idempotent)."

    @transaction.atomic
    def handle(self, *args, **options):
        if Patient.objects.filter(first_name="Mohammed", last_name="Ahmed").exists():
            self.stdout.write(self.style.WARNING("seed_ward_chart: demo patients already present, nothing to do."))
            return
        call_command("create_demo_users", verbosity=0)
        self.now = timezone.now()
        User = get_user_model()

        self.doctors = {}
        for username, first, last in DOCTORS:
            user, created = User.objects.get_or_create(
                username=username, defaults={"first_name": first, "last_name": last, "role": Role.DOCTOR}
            )
            if created:
                user.set_unusable_password()
                user.save()
            self.doctors[username] = user
        self.supervisor = User.objects.get(username="supervisor")
        self.lab_user = User.objects.get(username="lab")

        medicine, _ = Department.objects.get_or_create(name="Internal Medicine")
        surgery, _ = Department.objects.get_or_create(name="Surgery")
        self.depts = {"Laboratory": Department.objects.get_or_create(name="Laboratory")[0]}
        self.depts["Radiology"] = Department.objects.get_or_create(name="Radiology")[0]
        self.clinic, _ = Clinic.objects.get_or_create(
            name="General Outpatients",
            defaults={"department": medicine, "keywords_en": ["general"], "keywords_sw": ["kawaida"]},
        )

        self.services = {}
        for code, name, dept, hours, aliases in SERVICES:
            service, _ = ServiceCatalogue.objects.get_or_create(
                code=code,
                defaults={"standard_name": name, "department": self.depts[dept], "expected_turnaround_hours": hours},
            )
            self.services[code] = service
            for alias, language in aliases:
                ServiceAlias.objects.get_or_create(alias=alias, language=language, defaults={"service": service})

        wards = {
            "Ward A": (medicine, 8, ["adult_medical"]),
            "Ward B": (medicine, 10, ["adult_medical", "iv_cannulation"]),
            "Ward C": (surgery, 6, ["surgical"]),
        }
        self.beds = {}
        self.wards = {}
        for name, (dept, count, skills) in wards.items():
            ward, _ = Ward.objects.get_or_create(name=name, defaults={"department": dept, "required_skills": skills})
            self.wards[name] = ward
            letter = name[-1]
            for i in range(1, count + 1):
                label = f"{letter}-{i:02d}"
                self.beds[label], _ = Bed.objects.get_or_create(ward=ward, label=label)

        self._patients()
        self._linked_patient()
        self._shifts()
        self.stdout.write(
            self.style.SUCCESS("seed_ward_chart: wards, admissions, aliases, linked chart and shifts ready.")
        )

    # ------------------------------------------------------------------ helpers

    def ago(self, **kwargs) -> datetime:
        return self.now - timedelta(**kwargs)

    def admit(self, patient: Patient, bed: str, doctor: str, diagnosis: str, days: float) -> Admission:
        return Admission.objects.create(
            patient=patient,
            bed=self.beds[bed],
            doctor=self.doctors[doctor],
            diagnosis=diagnosis,
            admitted_at=self.ago(days=days),
        )

    def lab(
        self,
        patient: Patient,
        code: str,
        typed: str,
        hours_ago: float,
        steps: list[str],
        result: str = "",
        by: str = "doctor",
    ) -> LabOrder:
        ordered = self.ago(hours=hours_ago)
        order = LabOrder.objects.create(
            patient=patient,
            service=self.services[code],
            original_name=typed,
            ordered_by=self.doctors[by],
            ordered_at=ordered,
            result=result,
        )
        desks = {
            LabStep.ORDERED: "Ward",
            LabStep.COLLECTED: "Phlebotomy, ground floor",
            LabStep.PROCESSING: "Main lab, first floor",
            LabStep.READY: "Lab reception, ground floor",
            LabStep.REVIEWED: "Ward",
        }
        for i, step in enumerate(steps):
            LabStatusEvent.objects.create(
                order=order, step=step, time=ordered + timedelta(minutes=40 * i), desk=desks[step]
            )
        return order

    def person(
        self,
        first: str,
        last: str,
        dob: date | None,
        sex: str,
        middle: str = "",
        estimated: bool = False,
        phone: str = "",
    ) -> Patient:
        return create_patient(
            first_name=first,
            middle_name=middle,
            last_name=last,
            date_of_birth=dob,
            dob_is_estimated=estimated,
            sex=sex,
            phone=phone,
        )

    # ------------------------------------------------------------------ data

    def _patients(self) -> None:
        all_steps = [LabStep.ORDERED, LabStep.COLLECTED, LabStep.PROCESSING, LabStep.READY, LabStep.REVIEWED]

        # Ward B: the demo pair. Different ages, doctors and diagnoses.
        m1 = self.person("Mohammed", "Ahmed", date(1979, 3, 14), "M", phone="254712000101")
        m2 = self.person("Mohamed", "Ahmed", date(1984, 7, 2), "M", phone="254722000202")
        self.admit(m1, "B-04", "doctor", "Community-acquired pneumonia", 3)
        self.admit(m2, "B-07", "dr.wekesa", "Diabetic ketoacidosis", 1.5)
        self.lab(m1, "FBC", "CBC", 50, all_steps, "WBC 14.2 x10^9/L (high); Hb 13.1 g/dL; Plt 310 x10^9/L")
        self.lab(m1, "CXR", "Chest xray", 49, all_steps, "Right lower lobe consolidation.")
        self.lab(m2, "RBS", "RBS", 30, all_steps, "24.6 mmol/L (high)")
        self.lab(m2, "UEC", "U/E", 5, all_steps[:3])

        # Ward B: others, including names that must NOT alert.
        self.admit(self.person("John", "Kamau", date(1990, 1, 5), "M"), "B-01", "dr.mutua", "Cellulitis, left leg", 2)
        self.admit(self.person("Jane", "Kamau", date(1992, 6, 21), "F"), "B-02", "doctor", "Acute gastroenteritis", 1)
        self.admit(
            self.person("Mary", "Achieng", date(1968, 11, 30), "F"), "B-09", "dr.wekesa", "Hypertensive urgency", 4
        )
        estimated = self.person("Wambui", "Njeri", date(1950, 1, 1), "F", estimated=True)
        self.admit(estimated, "B-05", "dr.mutua", "Heart failure, decompensated", 6)

        # Ward B: possible duplicate awaiting review → amber score.
        peter = self.person("Peter", "Mwangi", date(1975, 9, 9), "M", phone="254733000303")
        peter_dup = self.person("Peter", "Mwangi", None, "M", middle="K.", phone="254733000303")
        self.admit(peter, "B-10", "doctor", "Malaria, uncomplicated", 1)
        MatchCandidate.objects.create(
            patient_a=peter,
            patient_b=peter_dup,
            score=78,
            band=Band.REVIEW,
            reasons={
                "name": {"points": 35, "note": "same first and last name"},
                "phone": {"points": 30, "note": "same phone"},
                "dob": {"points": 0, "note": "missing on one record"},
            },
        )

        # Ward A: Otieno / Otiyeno (spelling variant) and Mary Akinyi (different from Achieng).
        self.admit(self.person("Brian", "Otieno", date(1988, 4, 17), "M"), "A-03", "dr.mutua", "Asthma exacerbation", 2)
        self.admit(self.person("Brian", "Otiyeno", date(1959, 8, 3), "M"), "A-06", "doctor", "Stroke, ischaemic", 5)
        self.admit(self.person("Mary", "Akinyi", date(1971, 2, 11), "F"), "A-05", "dr.wekesa", "Pyelonephritis", 1)
        self.admit(
            self.person("Fatuma", "Hassan", date(1996, 10, 1), "F"), "A-07", "dr.wekesa", "Anaemia in pregnancy", 1
        )

        # Ward C: Wanjiru / Wanjiro, and Fatma Hassan (look-alike of Fatuma on Ward A).
        self.admit(
            self.person("Wanjiru", "Njoroge", date(2001, 5, 25), "F"), "C-01", "dr.mutua", "Appendicectomy, day 1", 1
        )
        self.admit(
            self.person("Wanjiro", "Njoroge", date(1964, 12, 12), "F"), "C-04", "dr.mutua", "Hernia repair, day 2", 2
        )
        self.admit(
            self.person("Fatma", "Hassan", date(1958, 3, 3), "F"), "C-02", "dr.mutua", "Cholecystectomy, day 1", 1
        )
        self.admit(
            self.person("Samuel", "Kiprotich", date(1980, 7, 7), "M"), "C-05", "dr.mutua", "Fractured tibia, post-op", 3
        )

        # One discharged patient so past admissions appear in history but not on the board.
        old = self.person("Grace", "Atieno", date(1985, 9, 19), "F")
        adm = self.admit(old, "B-03", "doctor", "Typhoid fever", 12)
        adm.discharged_at = self.ago(days=8)
        adm.save(update_fields=["discharged_at"])

    def _linked_patient(self) -> None:
        """Mary Wanjiku Kamau: registered twice, linked by a supervisor. CBC on one, FBC on the other."""
        first = self.person("Mary", "Kamau", date(1987, 4, 2), "F", middle="W.", phone="254711222333")
        second = self.person("Mary", "Kamau", date(1987, 4, 2), "F", middle="Wanjiku", phone="254711222333")
        candidate = MatchCandidate.objects.create(
            patient_a=first,
            patient_b=second,
            score=92,
            band=Band.LIKELY,
            reasons={
                "name": {"points": 35, "note": "middle initial matches Wanjiku"},
                "dob": {"points": 25, "note": "same date of birth"},
                "phone": {"points": 30, "note": "same phone"},
                "sex": {"points": 2, "note": "same sex"},
            },
        )
        decision = MatchDecision.objects.create(
            candidate=candidate,
            decision=Decision.LINK,
            reviewer=self.supervisor,
            note="Same phone and DOB, confirmed with patient",
        )
        key = PersonLink.objects.get(patient=first).person_key
        PersonLink.objects.filter(patient=second).update(person_key=key, decision=decision)
        PersonLink.objects.filter(patient=first).update(decision=decision)

        all_steps = [LabStep.ORDERED, LabStep.COLLECTED, LabStep.PROCESSING, LabStep.READY, LabStep.REVIEWED]

        # Record 1 (outpatient, a month ago): CBC reviewed, signed note.
        visit = Visit.objects.create(
            patient=first, clinic=self.clinic, clinician=self.doctors["dr.wekesa"], time=self.ago(days=30)
        )
        signed_note = ClinicalNote.objects.create(
            visit=visit,
            raw_text="tired 3 wks, heavy periods. pale. plan fbc, iron",
            sections={
                "complaint": "Tiredness for 3 weeks",
                "history": "Heavy menstrual periods",
                "examination": "Pale conjunctivae",
                "plan": "Full blood count; start oral iron",
            },
            status=NoteStatus.SIGNED,
            signed_by=self.doctors["dr.wekesa"],
            signed_at=self.ago(days=30),
        )
        # created_at is auto_now_add; set it to the visit time so the demo timeline is realistic.
        ClinicalNote.objects.filter(pk=signed_note.pk).update(created_at=visit.time + timedelta(minutes=20))
        self.lab(
            first,
            "FBC",
            "CBC",
            30 * 24 - 1,
            all_steps,
            "Hb 8.9 g/dL (low); MCV 71 fL (low); Plt 402 x10^9/L",
            by="dr.wekesa",
        )

        # Record 2 (admitted now): FBC ready with no review, U/E processing, unsigned note.
        self.admit(second, "A-02", "doctor", "Symptomatic anaemia", 1)
        self.lab(second, "FBC", "FBC", 20, all_steps[:4], "Hb 7.4 g/dL (low); MCV 69 fL (low)")
        self.lab(second, "FBC", "Full Haemogram", 26 * 24, all_steps, "Hb 8.1 g/dL (low)", by="dr.mutua")
        self.lab(second, "UEC", "U/E", 3, all_steps[:3])
        ward_visit = Visit.objects.create(
            patient=second, clinic=self.clinic, clinician=self.doctors["doctor"], time=self.ago(hours=18)
        )
        draft = ClinicalNote.objects.create(
            visit=ward_visit,
            raw_text="dizzy on standing, sob on exertion. hb 7.4. consider transfusion",
            sections={"complaint": "Dizziness on standing, breathless on exertion", "plan": "Consider transfusion"},
            status=NoteStatus.DRAFT,
        )
        ClinicalNote.objects.filter(pk=draft.pk).update(created_at=ward_visit.time + timedelta(minutes=25))

    def _shifts(self) -> None:
        local = timezone.localtime(self.now)
        day_start = local.replace(hour=7, minute=0, second=0, microsecond=0)
        if local.hour < 7:
            start = day_start - timedelta(hours=12)  # night shift from 19:00 yesterday
        elif local.hour < 19:
            start = day_start
        else:
            start = day_start + timedelta(hours=12)
        end = start + timedelta(hours=12)

        nurse_user = get_user_model().objects.filter(username="nurse").first()
        roster = {
            "Ward A": [("Lucy Wairimu", Role.NURSE), ("Joseph Kiptoo", Role.NURSE), ("Kevin Mutua", Role.DOCTOR)],
            "Ward B": [("Esther Chebet", Role.NURSE), ("Ruth Nyambura", Role.NURSE), ("Daniel Ochieng", Role.DOCTOR)],
            "Ward C": [("Hassan Abdi", Role.NURSE), (None, Role.NURSE)],
        }
        for ward_name, people in roster.items():
            ward = self.wards[ward_name]
            for name, role in people:
                if name is None:
                    Shift.objects.create(ward=ward, staff=None, start=start, end=end, status=ShiftStatus.UNCOVERED)
                    continue
                staff, _ = Staff.objects.get_or_create(
                    name=name,
                    defaults={
                        "role": role,
                        "ward": ward,
                        "skills": ward.required_skills,
                        "user": nurse_user if name == "Esther Chebet" else None,
                    },
                )
                Shift.objects.create(ward=ward, staff=staff, start=start, end=end)
