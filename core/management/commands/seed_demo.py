"""Seed data — owner: Delton.

Target (proposal): ~120 patients with 25 planted duplicates and known answers, 3 same-name ward
pairs (both Ahmeds on Ward B), mixed test names (CBC/FBC/Full Haemogram), lab orders at every step
including stale ones, 2 camps, discharges with follow-ups, booking requests in English and Kiswahili,
30 staff with 2 weeks of shifts and some leave, a few medicine requests with missing fields.

Rules: synthetic names only; deterministic (fixed random seed) so the demo is the same every reset;
create patients through identity.services.create_patient() so GNH IDs are real.

Times are relative to "now", so stale flags and due dates look the same whenever the demo is reset.
The known duplicate pairs are written to identity/data/planted_duplicates.csv for the accuracy page.
"""

import csv
import io
import random
import re
from dataclasses import dataclass, field, replace
from datetime import date, datetime, time, timedelta
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from rapidfuzz import fuzz

import identity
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
from clinical.notes import sort_into_sections
from core import settings_store
from core.audit import log
from core.roles import Role
from frontdesk.models import AppointmentSlot, BookingRequest, BookingStatus, Channel, Clinic
from identity import review
from identity.models import Decision, MatchCandidate, Patient, Sex
from identity.resolver import FieldScore, MatchResult, PersonFields, band_for, score_pair
from identity.services import create_patient
from outreach.models import Camp, CampReferral, ContactAttempt, FollowUp, FollowUpStatus, Outcome, ReferralStatus
from pharmacy.models import MedicineRequest, RequestStatus
from staffing.models import LeaveRequest, LeaveStatus, LeaveType, Shift, ShiftStatus, Staff

SEED = 20261129
DATA_DIR = Path(identity.__file__).resolve().parent / "data"
PLANTED_CSV = DATA_DIR / "planted_duplicates.csv"
VARIANTS_CSV = DATA_DIR / "name_variants.csv"

# --------------------------------------------------------------------------------------------
# Reference data (all synthetic)
# --------------------------------------------------------------------------------------------

EXTRA_DOCTORS = [
    ("dr.wanyama", "Ruth", "Wanyama"),
    ("dr.patel", "Anil", "Patel"),
    ("dr.kosgei", "Brenda", "Kosgei"),
    ("dr.mutua", "Joseph", "Mutua"),
]

DEPARTMENTS = [
    "Medicine",
    "Surgery",
    "Paediatrics",
    "Obstetrics and Gynaecology",
    "Laboratory",
    "Outpatients",
    "Ophthalmology",
    "Dental",
]

# name, department, required skills, bed prefix
WARDS = [
    ("Ward A", "Surgery", ["adult_surgical", "wound_care"], "A"),
    ("Ward B", "Medicine", ["adult_medical", "iv_cannulation"], "B"),
    ("Ward C", "Paediatrics", ["paediatric", "iv_cannulation"], "C"),
    ("Maternity", "Obstetrics and Gynaecology", ["midwifery", "neonatal"], "M"),
]
BEDS_PER_WARD = 8

CLINICS = [
    (
        "Paediatrics",
        "Paediatrics",
        ["child", "children", "baby", "paediatric", "kid"],
        ["watoto", "mtoto", "kliniki ya watoto"],
    ),
    (
        "General OPD",
        "Outpatients",
        ["fever", "cough", "general", "check-up", "headache"],
        ["homa", "kikohozi", "kichwa"],
    ),
    (
        "Antenatal",
        "Obstetrics and Gynaecology",
        ["pregnant", "pregnancy", "antenatal"],
        ["mjamzito", "mimba", "kliniki ya akina mama"],
    ),
    ("Diabetes", "Medicine", ["diabetes", "diabetic", "sugar"], ["kisukari", "sukari"]),
    ("Eye", "Ophthalmology", ["eye", "eyes", "vision", "glasses"], ["macho", "jicho"]),
    ("Dental", "Dental", ["tooth", "teeth", "toothache", "dentist"], ["jino", "meno"]),
    ("Surgical OPD", "Surgery", ["wound", "stitches", "dressing", "hernia"], ["kidonda", "kushona"]),
]

# code, standard name, turnaround hours, aliases [(alias, language)], sample results
SERVICES = [
    (
        "FBC",
        "Full Blood Count",
        4,
        [("CBC", "en"), ("FBC", "en"), ("Full Haemogram", "en"), ("Haemogram", "en"), ("Complete Blood Count", "en")],
        ["Hb 11.2 g/dL, WBC 12.4 x10^9/L, Plt 210 x10^9/L", "Hb 13.8 g/dL, WBC 6.1 x10^9/L, Plt 254 x10^9/L"],
    ),
    (
        "MAL",
        "Malaria Test",
        2,
        [("BS for MPS", "en"), ("mRDT", "en"), ("Malaria RDT", "en"), ("kipimo cha malaria", "sw")],
        ["mRDT positive (P. falciparum)", "mRDT negative"],
    ),
    (
        "URI",
        "Urinalysis",
        4,
        [("U/A", "en"), ("Urine routine", "en"), ("kipimo cha mkojo", "sw")],
        ["Leucocytes ++, nitrites positive", "No abnormality detected"],
    ),
    (
        "RBS",
        "Random Blood Sugar",
        1,
        [("RBS", "en"), ("Blood sugar", "en"), ("kipimo cha sukari", "sw")],
        ["RBS 14.6 mmol/L", "RBS 6.2 mmol/L"],
    ),
    (
        "UEC",
        "Urea, Electrolytes and Creatinine",
        6,
        [("UEC", "en"), ("UECs", "en"), ("U&E", "en"), ("Renal function", "en")],
        ["Na 138, K 4.1, Urea 5.2, Creat 88", "Na 131, K 5.6, Urea 14.1, Creat 210"],
    ),
    (
        "LFT",
        "Liver Function Tests",
        24,
        [("LFT", "en"), ("LFTs", "en"), ("Liver function", "en")],
        ["ALT 32, AST 28, Bili 12", "ALT 140, AST 118, Bili 38"],
    ),
    (
        "HBA1C",
        "HbA1c",
        48,
        [("A1c", "en"), ("Glycated haemoglobin", "en")],
        ["HbA1c 9.4%", "HbA1c 6.1%"],
    ),
]
DESKS = {
    LabStep.ORDERED: "Ward nurses' station",
    LabStep.COLLECTED: "Lab reception, ground floor",
    LabStep.PROCESSING: "Main lab, ground floor",
    LabStep.READY: "Lab reception, ground floor",
    LabStep.REVIEWED: "Requesting doctor",
}
STEPS = [LabStep.ORDERED, LabStep.COLLECTED, LabStep.PROCESSING, LabStep.READY, LabStep.REVIEWED]

NURSES = {
    "Ward A": ["Lilian Wairimu", "Dorcas Nafula", "Kennedy Omondi", "Rose Mutheu", "Agnes Jepkoech"],
    "Ward B": ["Esther Chebet", "Joyce Akoth", "Peter Kimani", "Nancy Moraa", "Sharon Wangari"],
    "Ward C": ["Beatrice Nekesa", "Irene Kanini", "Lucy Adhiambo", "Mary Njambi", "Ann Chepkemoi"],
    "Maternity": ["Hellen Awuor", "Purity Wambui", "Gladys Kerubo", "Eunice Mwende", "Winnie Jeruto"],
}
FLOAT_NURSES = ["Caroline Muthoni", "Victor Kiplagat"]
FLOAT_SKILLS = ["adult_medical", "adult_surgical", "wound_care", "iv_cannulation", "paediatric"]
EXTRA_SKILLS = {"Kennedy Omondi": ["adult_medical", "iv_cannulation"], "Lucy Adhiambo": ["adult_medical"]}
PART_TIME = {"Nancy Moraa": 36}
ROSTER_DAYS = range(-6, 8)  # two weeks: last 6 days, today, next 7
# name, start offset, end offset, type, status
LEAVE = [
    ("Joyce Akoth", -1, 3, LeaveType.ANNUAL, LeaveStatus.APPROVED),  # Ward B: the cover list must leave her out
    ("Irene Kanini", -5, -4, LeaveType.SICK, LeaveStatus.APPROVED),
    ("Rose Mutheu", 5, 7, LeaveType.ANNUAL, LeaveStatus.PENDING),
    ("Kennedy Omondi", 9, 12, LeaveType.ANNUAL, LeaveStatus.PENDING),
    ("Gladys Kerubo", 2, 3, LeaveType.OTHER, LeaveStatus.REJECTED),
]

FEMALE_FIRST = [
    "Mary", "Grace", "Faith", "Mercy", "Jane", "Ann", "Lucy", "Joyce", "Purity", "Caroline", "Beatrice", "Agnes",
    "Margaret", "Rose", "Sarah", "Ruth", "Eunice", "Winnie", "Naomi", "Hellen", "Catherine", "Elizabeth", "Esther",
    "Lydia", "Janet", "Susan", "Damaris", "Gladys", "Pauline", "Tabitha",
]  # fmt: skip
MALE_FIRST = [
    "John", "Peter", "James", "Joseph", "David", "Samuel", "Brian", "Kevin", "Dennis", "Collins", "Victor", "George",
    "Paul", "Stephen", "Moses", "Isaac", "Philip", "Geoffrey", "Francis", "Patrick", "Charles", "Simon", "Martin",
    "Erick", "Anthony", "Timothy",
]  # fmt: skip
FEMALE_MIDDLE = [
    "Wanjiru", "Wambui", "Njeri", "Nyambura", "Wairimu", "Atieno", "Adhiambo", "Awuor", "Chebet", "Jepkoech",
    "Chepkemoi", "Nafula", "Nekesa", "Mwende", "Mutheu", "Kanini", "Wangari", "Moraa", "Kerubo", "Akoth",
]  # fmt: skip
MALE_MIDDLE = [
    "Kamau", "Mwangi", "Njoroge", "Kariuki", "Otieno", "Odhiambo", "Omondi", "Ouma", "Kiprop", "Kipchoge",
    "Cheruiyot", "Wafula", "Wekesa", "Barasa", "Mutua", "Musyoka", "Kioko", "Maina", "Gitau", "Ndungu", "Onyango",
]  # fmt: skip
LAST = [
    "Kamau", "Mwangi", "Njoroge", "Kariuki", "Otieno", "Ochieng", "Odhiambo", "Omondi", "Ouma", "Kiprop", "Cheruiyot",
    "Wafula", "Wekesa", "Barasa", "Mutua", "Musyoka", "Kioko", "Maina", "Gitau", "Ndungu", "Onyango", "Nyaga",
    "Momanyi", "Langat", "Rotich", "Okello", "Simiyu", "Juma", "Chege", "Macharia", "Nyamweya", "Wanyonyi",
]  # fmt: skip
MUSLIM_FEMALE = ["Fatuma", "Amina", "Halima", "Zainab", "Mariam"]
MUSLIM_MALE = ["Hassan", "Ali", "Omar", "Abdullahi", "Ibrahim", "Yusuf", "Hussein"]
MUSLIM_LAST = ["Abdi", "Hassan", "Omar", "Salim", "Bakari", "Juma"]
ASIAN = [  # (first, last, sex)
    ("Harpreet", "Kaur", Sex.FEMALE), ("Simran", "Kaur", Sex.FEMALE), ("Manjit", "Kaur", Sex.FEMALE),
    ("Gurpreet", "Singh", Sex.MALE), ("Amarjit", "Singh", Sex.MALE), ("Rajesh", "Patel", Sex.MALE),
    ("Priya", "Shah", Sex.FEMALE), ("Sanjay", "Shah", Sex.MALE),
]  # fmt: skip
RELATIONSHIPS = ["Spouse", "Mother", "Father", "Sister", "Brother", "Son", "Daughter"]

# Duplicate kinds, 3 of each plus the demo pair ("spelling") = 25 planted duplicates.
DUP_KINDS = [
    "order_swap",
    "initial",
    "spelling",
    "married_name",
    "no_id_estimated_dob",
    "typo",
    "dropped_middle",
    "new_phone",
]

VISIT_NOTES = [
    # (raw text, signed?)
    (
        "c/o fever and headache x3 days. Vomited twice today.\n"
        "Hx: no travel, no similar illness at home.\n"
        "O/E: T 38.6, PR 102, BP 118/76. Alert, mild pallor.\n"
        "Plan: mRDT, FBC. Paracetamol 1g tds. Review with results.",
        False,
    ),
    (
        "Known diabetic on metformin 1g bd, poor adherence. Complains of thirst and frequent urination for 2 weeks.\n"
        "RBS 18.2. BP 142/90. Feet: no ulcers, sensation intact.\n"
        "Plan: HbA1c, UECs. Diabetic education. Review in Diabetes clinic in 2 weeks.",
        True,
    ),
    (
        "Brought by mother with cough and fast breathing x2 days. Immunisation up to date. No previous admissions.\n"
        "RR 48, SpO2 93% on air, subcostal recession, creps right base.\n"
        "Plan: admit Ward C, IV ampicillin + gentamicin, oxygen, CXR.",
        True,
    ),
    (
        "C/O: post-op review, hernia repair 7 days ago.\n"
        "O/E: wound clean and dry. Afebrile.\n"
        "Plan: remove stitches, review PRN.",
        True,
    ),
    (
        "c/o toothache lower left molar x1 week.\nPlan: refer Dental clinic. Ibuprofen 400mg tds x3 days.",
        False,
    ),
    (
        "G2P1 at 28 weeks, here for ANC visit. No complaints. Previous SVD 2021.\n"
        "BP 110/70, FH 28cm, FHR 140, no oedema.\n"
        "Plan: continue iron and folate, Hb check, return in 4 weeks.",
        True,
    ),
]

BOOKINGS = [
    # channel, language, text, clinic, hours ago, status
    (
        Channel.PHONE,
        "en",
        "Mother calling to bring her baby to the children's clinic, cough for a week",
        "Paediatrics",
        2,
        BookingStatus.NEW,
    ),
    (
        Channel.WALK_IN,
        "sw",
        "Nataka kuleta mtoto kliniki ya watoto, ana homa tangu jana",
        "Paediatrics",
        5,
        BookingStatus.NEW,
    ),
    (
        Channel.PHONE,
        "sw",
        "Mama mjamzito anaomba nafasi kliniki ya akina mama wiki hii",
        "Antenatal",
        27,
        BookingStatus.NEW,
    ),
    (
        Channel.PHONE,
        "en",
        "Needs a follow-up for his sugar levels, says he is diabetic",
        "Diabetes",
        49,
        BookingStatus.NEW,
    ),
    (Channel.WALK_IN, "sw", "Ninahitaji kupima sukari, nina kisukari", "Diabetes", 1, BookingStatus.NEW),
    (Channel.PHONE, "en", "Blurred vision in the left eye for two weeks", "Eye", 30, BookingStatus.NEW),
    (Channel.PHONE, "sw", "Macho yananiuma na kuwasha", "Eye", 8, BookingStatus.NEW),
    (Channel.WALK_IN, "en", "Toothache since Monday, would like to see the dentist", "Dental", 3, BookingStatus.NEW),
    (Channel.PHONE, "en", "Wants a general check-up, headache on and off", "General OPD", 72, BookingStatus.NEW),
    (Channel.PHONE, "en", "Dressing change for wound after surgery", "Surgical OPD", 20, BookingStatus.CONFIRMED),
]

CAMPS = [
    ("Kibera community health camp", 21, "Kibera, Olympic grounds"),
    ("Ruiru diabetes and blood pressure screening", 9, "Ruiru market"),
]
CAMP_REASONS = [
    ("BP 168/102, needs review", "General OPD"),
    ("RBS 16.4, possible diabetes", "Diabetes"),
    ("Poor vision, needs eye exam", "Eye"),
    ("Child with chronic cough", "Paediatrics"),
    ("Dental caries, pain", "Dental"),
    ("Pregnant, no antenatal visit yet", "Antenatal"),
    ("Non-healing leg wound", "Surgical OPD"),
]

MEDICINE_REQUESTS = [
    # medicine, strength, form, reason, attach?, status, return reason
    ("Empagliflozin", "10 mg", "tablet", "Second-line for type 2 diabetes with heart failure; 14 patients eligible.", False, RequestStatus.DRAFT, ""),
    ("Dolutegravir/Lamivudine/Tenofovir", "", "tablet", "", False, RequestStatus.DRAFT, ""),
    ("Ceftriaxone", "1 g", "", "Replacement for cefotaxime during national shortage.", True, RequestStatus.DRAFT, ""),
    ("Amoxicillin-clavulanate", "228 mg/5 ml", "syrup", "Paediatric otitis media not responding to amoxicillin.", True, RequestStatus.SUBMITTED, ""),
    ("Enoxaparin", "40 mg", "injection", "VTE prophylaxis after orthopaedic surgery.", True, RequestStatus.APPROVED, ""),
    ("Insulin glargine", "100 IU/ml", "injection", "Basal insulin for poorly controlled type 2 diabetes.", True, RequestStatus.RETURNED, "Please add the cost comparison with NPH insulin."),
]  # fmt: skip


# --------------------------------------------------------------------------------------------
# Provisional scorer — used ONLY until Ian's identity.resolver.score_pair() is implemented.
# --------------------------------------------------------------------------------------------


def load_variants() -> dict[str, str]:
    """variant → canonical, from identity/data/name_variants.csv."""
    mapping: dict[str, str] = {}
    lines = [
        ln for ln in VARIANTS_CSV.read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.startswith("#")
    ]
    for row in csv.DictReader(lines):
        canonical, variant = row["canonical"].strip().lower(), row["variant"].strip().lower()
        mapping[variant] = canonical
        mapping.setdefault(canonical, canonical)
    return mapping


def _name_tokens(p: PersonFields, variants: dict[str, str]) -> list[str]:
    raw = " ".join((p.first_name, p.middle_name, p.last_name)).lower()
    return [variants.get(t, t) for t in re.sub(r"[^a-z\s]", " ", raw).split()]


def provisional_score(a: PersonFields, b: PersonFields, variants: dict[str, str]) -> MatchResult:
    """Plain arithmetic stand-in so the review queue has data before the real resolver lands."""
    reasons: dict[str, FieldScore] = {}
    ta, tb = _name_tokens(a, variants), _name_tokens(b, variants)
    ratio = fuzz.token_set_ratio(" ".join(ta), " ".join(tb)) if ta and tb else 0
    name_points = round(35 * (ratio - 60) / 40) if ratio > 60 else 0
    reasons["name"] = FieldScore(
        name_points,
        "same name" if ratio == 100 else f"similar names ({ratio:.0f}%)" if name_points else "different names",
    )

    if a.date_of_birth and b.date_of_birth:
        estimated = a.dob_is_estimated or b.dob_is_estimated
        if a.date_of_birth == b.date_of_birth:
            reasons["dob"] = FieldScore(
                10 if estimated else 25, "same date of birth" + (" (estimated)" if estimated else "")
            )
        elif estimated and a.date_of_birth.year == b.date_of_birth.year:
            reasons["dob"] = FieldScore(10, "same birth year (one date is estimated)")
        elif estimated:
            reasons["dob"] = FieldScore(0, "different, but one date is estimated")
        else:
            reasons["dob"] = FieldScore(-20, "different date of birth")
    else:
        reasons["dob"] = FieldScore(0, "not recorded on one record")

    if a.phone and b.phone:
        reasons["phone"] = FieldScore(25, "same phone") if a.phone == b.phone else FieldScore(0, "different phone")
    else:
        reasons["phone"] = FieldScore(0, "not recorded on one record")

    if a.national_id and b.national_id:
        same = a.national_id == b.national_id
        reasons["national_id"] = FieldScore(
            30 if same else -30, "same national ID" if same else "different national ID"
        )
    else:
        reasons["national_id"] = FieldScore(0, "not recorded on one record")

    if a.sex != Sex.UNKNOWN and b.sex != Sex.UNKNOWN and a.sex != b.sex:
        reasons["sex"] = FieldScore(-20, "different sex")
    else:
        reasons["sex"] = FieldScore(0, "same sex" if a.sex == b.sex else "not recorded on one record")

    score = max(0, min(100, sum(r.points for r in reasons.values())))
    return MatchResult(score=score, band=band_for(score), reasons=reasons)


# --------------------------------------------------------------------------------------------
# Patients
# --------------------------------------------------------------------------------------------


@dataclass
class Person:
    first_name: str
    last_name: str
    sex: str
    date_of_birth: date | None
    middle_name: str = ""
    dob_is_estimated: bool = False
    phone: str = ""
    national_id: str | None = None
    next_of_kin_name: str = ""
    next_of_kin_phone: str = ""
    next_of_kin_relationship: str = ""
    tag: str = ""  # internal label for the demo story (never stored)
    created_days_ago: int = 0
    patient: Patient | None = field(default=None, repr=False)

    def fields(self) -> dict:
        return {
            k: getattr(self, k)
            for k in (
                "first_name", "middle_name", "last_name", "date_of_birth", "dob_is_estimated", "sex", "phone",
                "national_id", "next_of_kin_name", "next_of_kin_phone", "next_of_kin_relationship",
            )
        }  # fmt: skip

    def age(self, today: date) -> int:
        if not self.date_of_birth:
            return 40
        return (
            today.year
            - self.date_of_birth.year
            - ((today.month, today.day) < (self.date_of_birth.month, self.date_of_birth.day))
        )


class Command(BaseCommand):
    help = "Load the synthetic demo dataset (deterministic). Use `manage.py reset_demo` to wipe and reload."

    def add_arguments(self, parser):
        parser.add_argument("--no-files", action="store_true", help="Don't write identity/data/planted_duplicates.csv")

    @transaction.atomic
    def handle(self, *args, **options):
        if Patient.objects.exists():
            raise CommandError("Demo data is already loaded. Run `manage.py reset_demo` to wipe and reload.")
        call_command("create_demo_users")

        self.rng = random.Random(SEED)
        self.now = timezone.now().replace(second=0, microsecond=0)
        self.today = timezone.localdate()
        self._phones: set[str] = set()
        self._ids: set[str] = set()

        self.seed_users()
        self.seed_places()
        self.seed_services()
        self.seed_staff_and_roster()
        self.seed_patients()
        scorer = self.seed_candidates()
        self.seed_admissions_and_follow_ups()
        self.seed_labs()
        self.seed_frontdesk()
        self.seed_visits_and_notes()
        self.seed_outreach()
        self.seed_pharmacy()
        self.seed_decisions()
        if not options["no_files"]:
            self.write_planted_csv()

        counts = {
            "patients": Patient.objects.count(),
            "planted_duplicates": len(self.planted),
            "match_candidates": MatchCandidate.objects.count(),
            "staff": Staff.objects.count(),
            "shifts": Shift.objects.count(),
            "lab_orders": LabOrder.objects.count(),
            "visits": Visit.objects.count(),
            "booking_requests": BookingRequest.objects.count(),
            "camp_referrals": CampReferral.objects.count(),
            "follow_ups": FollowUp.objects.count(),
            "medicine_requests": MedicineRequest.objects.count(),
        }
        log(None, "core.demo_seeded", scorer=scorer, **counts)
        for key, value in counts.items():
            self.stdout.write(f"  {key.replace('_', ' ')}: {value}")
        if scorer == "provisional":
            self.stdout.write(
                self.style.WARNING(
                    "  Match scores use the provisional scorer in seed_demo.py because "
                    "identity.resolver.score_pair() isn't implemented yet. Re-run `reset_demo` after Ian's resolver lands."
                )
            )
        demo = self.demo_pair
        self.stdout.write(
            f"  Demo pair for review + chart: {demo[0].patient.gnh_id} {demo[0].patient.full_name} / "
            f"{demo[1].patient.gnh_id} {demo[1].patient.full_name} (CBC on one record, FBC on the other)"
        )
        self.stdout.write(
            f"  Registration demo: Mary Wanjiru Kamau is {self.mary.patient.gnh_id}, phone 0{self.mary.phone[3:]}"
        )
        self.stdout.write(self.style.SUCCESS("Demo data loaded (synthetic)."))

    # ---------------------------------------------------------------- helpers

    def at(self, day_offset: int, hour: int, minute: int = 0) -> datetime:
        return timezone.make_aware(datetime.combine(self.today + timedelta(days=day_offset), time(hour, minute)))

    def ago(self, hours: float) -> datetime:
        return self.now - timedelta(hours=hours)

    def new_phone(self) -> str:
        while True:
            phone = f"2547{self.rng.randint(0, 99_999_999):08d}"
            if phone not in self._phones:
                self._phones.add(phone)
                return phone

    def new_national_id(self) -> str:
        while True:
            nid = str(self.rng.randint(20_000_000, 39_999_999))
            if nid not in self._ids:
                self._ids.add(nid)
                return nid

    def random_dob(self, min_age: int, max_age: int) -> date:
        start = self.today.replace(year=self.today.year - max_age)
        end = self.today.replace(year=self.today.year - min_age)
        return start + timedelta(days=self.rng.randint(0, (end - start).days))

    # ---------------------------------------------------------------- users and places

    def seed_users(self) -> None:
        User = get_user_model()
        self.users = {u.username: u for u in User.objects.all()}
        for username, first, last in EXTRA_DOCTORS:
            user = User(username=username, first_name=first, last_name=last, role=Role.DOCTOR)
            user.set_unusable_password()  # appears as a doctor on records; nobody logs in as them
            user.save()
            self.users[username] = user
        self.doctor = self.users["doctor"]
        self.doctors = [self.doctor] + [self.users[u] for u, _, _ in EXTRA_DOCTORS]

    def seed_places(self) -> None:
        self.departments = {name: Department.objects.create(name=name) for name in DEPARTMENTS}
        self.wards: dict[str, Ward] = {}
        self.beds: dict[str, list[Bed]] = {}
        for name, dept, skills, prefix in WARDS:
            ward = Ward.objects.create(name=name, department=self.departments[dept], required_skills=skills)
            self.wards[name] = ward
            self.beds[name] = [
                Bed.objects.create(ward=ward, label=f"{prefix}-{i:02d}") for i in range(1, BEDS_PER_WARD + 1)
            ]
        self.clinics = {
            name: Clinic.objects.create(name=name, department=self.departments[dept], keywords_en=en, keywords_sw=sw)
            for name, dept, en, sw in CLINICS
        }

    def seed_services(self) -> None:
        self.services: dict[str, ServiceCatalogue] = {}
        self.results: dict[str, list[str]] = {}
        for code, name, hours, aliases, results in SERVICES:
            service = ServiceCatalogue.objects.create(
                code=code,
                standard_name=name,
                department=self.departments["Laboratory"],
                expected_turnaround_hours=hours,
            )
            ServiceAlias.objects.create(service=service, alias=name, language="en")
            for alias, language in aliases:
                ServiceAlias.objects.create(service=service, alias=alias, language=language)
            self.services[code] = service
            self.results[code] = results

    # ---------------------------------------------------------------- staff, roster, leave

    def seed_staff_and_roster(self) -> None:
        demo_users = {"Esther Chebet": self.users["nurse"]}
        self.staff: dict[str, Staff] = {}
        for ward_name, names in NURSES.items():
            ward = self.wards[ward_name]
            for name in names:
                self.staff[name] = Staff.objects.create(
                    user=demo_users.get(name),
                    name=name,
                    role=Role.NURSE,
                    ward=ward,
                    skills=list(ward.required_skills) + EXTRA_SKILLS.get(name, []),
                    weekly_cap_hours=PART_TIME.get(name),
                    phone=self.new_phone(),
                )
        for name in FLOAT_NURSES:
            self.staff[name] = Staff.objects.create(
                name=name, role=Role.NURSE, skills=FLOAT_SKILLS, phone=self.new_phone()
            )
        for doc in self.doctors:
            self.staff[doc.get_full_name()] = Staff.objects.create(
                user=doc, name=doc.get_full_name(), role=Role.DOCTOR, skills=["prescribing"], phone=self.new_phone()
            )
        for username in ("lab", "pharmacist", "supervisor"):
            user = self.users[username]
            self.staff[user.get_full_name()] = Staff.objects.create(
                user=user, name=user.get_full_name(), role=user.role, phone=self.new_phone()
            )

        # Leave first, so the roster can route around approved leave.
        supervisor = self.users["supervisor"]
        on_leave: dict[str, tuple[date, date]] = {}
        for name, start, end, kind, status in LEAVE:
            s, e = self.today + timedelta(days=start), self.today + timedelta(days=end)
            LeaveRequest.objects.create(
                staff=self.staff[name],
                start_date=s,
                end_date=e,
                type=kind,
                status=status,
                approved_by=supervisor if status != LeaveStatus.PENDING else None,
            )
            if status == LeaveStatus.APPROVED:
                on_leave[name] = (s, e)

        # Each ward: one day (07–19) and one night (19–07) nurse a day, rotating through five nurses.
        # Day d → nurse d % 5; night d → nurse (d + 2) % 5. Everyone gets ≥ 24 h between shifts.
        rest = timedelta(hours=settings_store.get("staffing.rest_hours"))
        booked: dict[str, list[tuple[datetime, datetime]]] = {name: [] for name in FLOAT_NURSES}

        def float_for(start: datetime, end: datetime) -> str | None:
            for name in FLOAT_NURSES:
                if all(end + rest <= s or e + rest <= start for s, e in booked[name]):
                    booked[name].append((start, end))
                    return name
            return None

        for offset in ROSTER_DAYS:
            index = offset + 100
            for ward_name, names in NURSES.items():
                for nurse, (start_hour, length) in ((names[index % 5], (7, 12)), (names[(index + 2) % 5], (19, 12))):
                    start = self.at(offset, start_hour)
                    end = start + timedelta(hours=length)
                    staff, status, extra = self.staff[nurse], ShiftStatus.COVERED, False
                    leave = on_leave.get(nurse)
                    if leave and leave[0] <= start.date() <= leave[1]:
                        cover = float_for(start, end)
                        staff, status, extra = (
                            (self.staff[cover], ShiftStatus.COVERED, True)
                            if cover
                            else (None, ShiftStatus.UNCOVERED, False)
                        )
                    Shift.objects.create(
                        ward=self.wards[ward_name], staff=staff, start=start, end=end, status=status, is_extra=extra
                    )

        # One shift already uncovered (a sick call logged earlier): Ward C, tomorrow night.
        Shift.objects.filter(ward=self.wards["Ward C"], start=self.at(1, 19)).update(
            staff=None, status=ShiftStatus.UNCOVERED, is_extra=False
        )

    # ---------------------------------------------------------------- patients

    def random_person(self, taken: set[tuple[str, str]], *, kid: bool = False, sex: str | None = None) -> Person:
        rng = self.rng
        while True:
            group = rng.random()
            sex_choice = sex or rng.choice([Sex.FEMALE, Sex.MALE])
            middle = ""
            if group < 0.80:
                first = rng.choice(FEMALE_FIRST if sex_choice == Sex.FEMALE else MALE_FIRST)
                middle = (
                    rng.choice(FEMALE_MIDDLE if sex_choice == Sex.FEMALE else MALE_MIDDLE)
                    if rng.random() < 0.75
                    else ""
                )
                last = rng.choice(LAST)
            elif group < 0.92:
                first = rng.choice(MUSLIM_FEMALE if sex_choice == Sex.FEMALE else MUSLIM_MALE)
                last = rng.choice(MUSLIM_LAST)
            else:
                options = [a for a in ASIAN if a[2] == sex_choice]
                first, last, _ = rng.choice(options)
            if middle == last or first == last:
                continue
            key = (first, last)
            if key in taken:
                continue
            taken.add(key)
            break
        if kid:
            dob = self.random_dob(1, 13)
        else:
            dob = self.random_dob(18, 82)
        person = Person(first_name=first, middle_name=middle, last_name=last, sex=sex_choice, date_of_birth=dob)
        if not kid and rng.random() < 0.12:
            person.date_of_birth, person.dob_is_estimated = date(dob.year, 1, 1), True
        if kid:
            parent_phone = self.new_phone()
            person.phone = parent_phone
            person.next_of_kin_name = f"{rng.choice(FEMALE_FIRST)} {last}"
            person.next_of_kin_phone = parent_phone
            person.next_of_kin_relationship = "Mother"
        else:
            person.phone = self.new_phone() if rng.random() < 0.95 else ""
            person.national_id = self.new_national_id() if rng.random() < 0.82 else None
            if rng.random() < 0.7:
                person.next_of_kin_name = f"{rng.choice(FEMALE_FIRST + MALE_FIRST)} {last}"
                person.next_of_kin_phone = self.new_phone()
                person.next_of_kin_relationship = rng.choice(RELATIONSHIPS)
        return person

    def seed_patients(self) -> None:
        rng = self.rng
        variants = load_variants()
        taken: set[tuple[str, str]] = set()

        def special(first, middle, last, sex, dob, tag, *, kid=False, phone=None, nid=True) -> Person:
            taken.add((first, last))
            p = Person(first_name=first, middle_name=middle, last_name=last, sex=sex, date_of_birth=dob, tag=tag)
            p.phone = phone or self.new_phone()
            p.national_id = None if kid or not nid else self.new_national_id()
            if kid:
                p.next_of_kin_name, p.next_of_kin_phone, p.next_of_kin_relationship = f"Janet {last}", p.phone, "Mother"
            return p

        # The demo cast. Different people who look alike are NOT planted duplicates.
        self.mary = special(
            "Mary", "Wanjiru", "Kamau", Sex.FEMALE, date(1988, 3, 14), "registration_demo", phone="254722431908"
        )
        ahmed_1 = special("Mohammed", "", "Ahmed", Sex.MALE, date(1971, 6, 2), "ward_b_pair")
        ahmed_2 = special("Mohamed", "", "Ahmed", Sex.MALE, date(1994, 11, 19), "ward_b_pair")
        kamau_1 = special("John", "", "Kamau", Sex.MALE, date(1958, 2, 11), "ward_a_pair")
        kamau_2 = special("John", "", "Kamau", Sex.MALE, date(1996, 8, 30), "ward_a_pair")
        brian_1 = special("Brian", "", "Otieno", Sex.MALE, date(self.today.year - 6, 4, 3), "ward_c_pair", kid=True)
        brian_2 = special("Brian", "", "Otiyeno", Sex.MALE, date(self.today.year - 9, 9, 21), "ward_c_pair", kid=True)
        family_phone = self.new_phone()
        achieng = special("Achieng", "", "Odhiambo", Sex.FEMALE, date(2001, 5, 5), "sisters", phone=family_phone)
        akinyi = special(
            "Akinyi", "", "Odhiambo", Sex.FEMALE, date(2003, 9, 12), "sisters", phone=family_phone, nid=False
        )
        peter = special("Peter", "Otieno", "Ouma", Sex.MALE, date(1979, 7, 23), "demo_pair")
        specials = [self.mary, ahmed_1, ahmed_2, kamau_1, kamau_2, brian_1, brian_2, achieng, akinyi, peter]
        self.ward_pairs = {"Ward B": (ahmed_1, ahmed_2), "Ward A": (kamau_1, kamau_2), "Ward C": (brian_1, brian_2)}

        total_people = 120 - 25
        randoms = [self.random_person(taken, kid=rng.random() < 0.15) for _ in range(total_people - len(specials))]
        self.people: list[Person] = specials + randoms

        # Planted duplicates: a second record for the same person.
        adults = [p for p in randoms if p.age(self.today) >= 18]
        rng.shuffle(adults)
        used: set[int] = set()

        def pick(predicate) -> Person:
            for p in adults:
                if id(p) not in used and predicate(p):
                    used.add(id(p))
                    return p
            for p in adults:  # fall back to anyone unused
                if id(p) not in used:
                    used.add(id(p))
                    return p
            raise CommandError("Not enough adults to plant duplicates.")

        def has_variant(p: Person) -> bool:
            return any(t.lower() in variants for t in (p.first_name, p.middle_name, p.last_name) if t)

        predicates = {
            "order_swap": lambda p: bool(p.middle_name),
            "initial": lambda p: bool(p.middle_name),
            "spelling": has_variant,
            "married_name": lambda p: p.sex == Sex.FEMALE and p.age(self.today) < 60 and p.national_id,
            "no_id_estimated_dob": lambda p: bool(p.phone) and not p.dob_is_estimated,
            "typo": lambda p: len(p.first_name) >= 5,
            "dropped_middle": lambda p: bool(p.middle_name),
            "new_phone": lambda p: bool(p.national_id),
        }
        self.planted: list[tuple[Person, Person, str]] = []
        demo_dup = replace(peter, middle_name="Otiyeno", tag="demo_pair_dup", patient=None)
        self.planted.append((peter, demo_dup, "spelling"))
        self.demo_pair = (peter, demo_dup)
        for kind in DUP_KINDS * 3:
            base = pick(predicates[kind])
            self.planted.append((base, self.mutate(base, kind, variants), kind))

        # Registration dates: duplicates are always registered after the original.
        span = max(30, (self.today - date(self.today.year, 1, 1)).days - 1)
        for p in self.people:
            p.created_days_ago = rng.randint(span // 3, span)
        for base, dup, _ in self.planted:
            dup.created_days_ago = rng.randint(2, max(3, base.created_days_ago - 1))
        demo_dup.created_days_ago = 6

        everyone = self.people + [dup for _, dup, _ in self.planted]
        everyone.sort(key=lambda p: -p.created_days_ago)  # oldest first, so GNH numbers rise with time
        reception = self.users["reception"]
        for p in everyone:
            p.patient = create_patient(created_by=reception, **p.fields())
            Patient.objects.filter(pk=p.patient.pk).update(
                created_at=self.now - timedelta(days=p.created_days_ago, hours=rng.randint(0, 9))
            )
        self.everyone = everyone
        self.dup_ids = {id(d) for _, d, _ in self.planted} | {id(b) for b, _, _ in self.planted}

    def mutate(self, base: Person, kind: str, variants: dict[str, str]) -> Person:
        rng = self.rng
        dup = replace(base, tag=f"dup:{kind}", patient=None)
        if kind == "order_swap":
            dup.first_name, dup.middle_name, dup.last_name = base.last_name, base.first_name, base.middle_name
        elif kind == "initial":
            dup.middle_name = base.middle_name[0] + "."
        elif kind == "spelling":
            reverse = {}
            for variant, canonical in variants.items():
                if variant != canonical:
                    reverse.setdefault(canonical, []).append(variant)
            for attr in ("first_name", "middle_name", "last_name"):
                token = getattr(base, attr).lower()
                if token in variants:
                    canonical = variants[token]
                    options = [v for v in reverse.get(canonical, []) + [canonical] if v != token]
                    if options:
                        setattr(dup, attr, rng.choice(options).capitalize())
                        break
        elif kind == "married_name":
            dup.last_name = rng.choice([n for n in LAST if n not in (base.last_name, base.middle_name)])
            if rng.random() < 0.5:
                dup.phone = self.new_phone()
            dup.next_of_kin_name = f"{rng.choice(MALE_FIRST)} {dup.last_name}"
            dup.next_of_kin_relationship = "Spouse"
            dup.next_of_kin_phone = self.new_phone()
        elif kind == "no_id_estimated_dob":
            dup.national_id = None
            dup.date_of_birth, dup.dob_is_estimated = date(base.date_of_birth.year, 1, 1), True
            dup.next_of_kin_name = dup.next_of_kin_phone = dup.next_of_kin_relationship = ""
        elif kind == "typo":
            name = base.first_name
            i = rng.randint(1, len(name) - 2)
            dup.first_name = name[:i] + name[i + 1 :]  # one letter dropped: Catherine → Cathrine
        elif kind == "dropped_middle":
            dup.middle_name = ""
        elif kind == "new_phone":
            dup.phone = self.new_phone()
        return dup

    def seed_candidates(self) -> str:
        """Score every pair of records and keep the ones not in the 'different people' band."""
        patients = list(Patient.objects.order_by("pk"))
        fields = [PersonFields.from_patient(p) for p in patients]
        scorer = "resolver"
        try:
            score_pair(fields[0], fields[1])
        except NotImplementedError:
            scorer = "provisional"
        variants = load_variants()
        rows = []
        for i in range(len(patients)):
            for j in range(i + 1, len(patients)):
                if scorer == "resolver":
                    result = score_pair(fields[i], fields[j])
                else:
                    result = provisional_score(fields[i], fields[j], variants)
                if result.band != "different":
                    rows.append(
                        MatchCandidate(
                            patient_a=patients[i],
                            patient_b=patients[j],
                            score=result.score,
                            band=result.band,
                            reasons=result.reasons_json(),
                        )
                    )
        MatchCandidate.objects.bulk_create(rows)
        return scorer

    # ---------------------------------------------------------------- wards

    def free_people(self, *, kids: bool | None = None, female_adult: bool = False, n: int = 1) -> list[Person]:
        """People not in a planted pair and not already used in the ward story."""
        out = []
        for p in self.people:
            if id(p) in self.dup_ids or p.tag or id(p) in self._used_in_wards:
                continue
            age = p.age(self.today)
            if kids is True and age >= 14 or kids is False and age < 18:
                continue
            if female_adult and (p.sex != Sex.FEMALE or not 18 <= age <= 42):
                continue
            out.append(p)
            self._used_in_wards.add(id(p))
            if len(out) == n:
                break
        return out

    def seed_admissions_and_follow_ups(self) -> None:
        rng = self.rng
        self._used_in_wards: set[int] = set()
        doc = {d.username: d for d in self.doctors}
        self.admitted: list[Admission] = []

        def admit(person: Person, ward: str, bed_index: int, diagnosis: str, doctor, days_ago: float) -> Admission:
            a = Admission.objects.create(
                patient=person.patient,
                bed=self.beds[ward][bed_index],
                doctor=doctor,
                diagnosis=diagnosis,
                admitted_at=self.ago(days_ago * 24),
            )
            self.admitted.append(a)
            return a

        # The three same-name pairs, each on one ward with different diagnoses and doctors.
        a1, a2 = self.ward_pairs["Ward B"]
        admit(a1, "Ward B", 2, "Type 2 diabetes, hyperglycaemia", self.doctor, 3)
        admit(a2, "Ward B", 3, "Acute severe asthma", doc["dr.wanyama"], 1.5)
        k1, k2 = self.ward_pairs["Ward A"]
        admit(k1, "Ward A", 1, "Fractured neck of femur", doc["dr.patel"], 4)
        admit(k2, "Ward A", 5, "Appendicectomy, post-op day 1", doc["dr.patel"], 1.2)
        b1, b2 = self.ward_pairs["Ward C"]
        admit(b1, "Ward C", 0, "Severe malaria", doc["dr.kosgei"], 2)
        admit(b2, "Ward C", 1, "Pneumonia", doc["dr.kosgei"], 1)

        others = [
            (
                "Ward B",
                [(0, "Community-acquired pneumonia"), (5, "Congestive heart failure"), (6, "Hypertensive urgency")],
                False,
            ),
            ("Ward A", [(0, "Cellulitis, left leg"), (3, "Inguinal hernia repair"), (7, "Burns, 12% TBSA")], False),
            ("Ward C", [(3, "Gastroenteritis with dehydration"), (4, "Sickle cell crisis")], True),
            (
                "Maternity",
                [(0, "Post-caesarean section, day 2"), (2, "Pre-eclampsia, monitoring"), (4, "Normal delivery, day 1")],
                None,
            ),
        ]
        for ward, beds, kids in others:
            people = (
                self.free_people(female_adult=True, n=len(beds))
                if kids is None
                else self.free_people(kids=kids, n=len(beds))
            )
            for (bed, diagnosis), person in zip(beds, people, strict=False):
                admit(person, ward, bed, diagnosis, rng.choice(self.doctors), rng.uniform(0.5, 6))

        # Discharges in the last 10 days, each with a follow-up task.
        discharged = [
            ("Ward B", "Malaria, treated", "General OPD"),
            ("Ward B", "Diabetic ketoacidosis, resolved", "Diabetes"),
            ("Ward A", "Laparoscopic cholecystectomy", "Surgical OPD"),
            ("Ward A", "Open reduction, fractured radius", "Surgical OPD"),
            ("Ward B", "Pneumonia, treated", "General OPD"),
            ("Ward A", "Abscess drainage", "Surgical OPD"),
            ("Ward B", "Heart failure, stabilised", "General OPD"),
            ("Ward B", "Hypertension, new diagnosis", "General OPD"),
        ]
        self.follow_ups: list[FollowUp] = []
        people = self.free_people(kids=False, n=len(discharged))
        for i, ((ward, diagnosis, clinic), person) in enumerate(zip(discharged, people, strict=True)):
            out_days = 1 + i  # discharged 1..8 days ago
            stay = rng.randint(2, 6)
            doctor = rng.choice(self.doctors)
            admission = Admission.objects.create(
                patient=person.patient,
                bed=self.beds[ward][7 - (i % 3)],
                doctor=doctor,
                diagnosis=diagnosis,
                admitted_at=self.ago((out_days + stay) * 24),
                discharged_at=self.ago(out_days * 24 - 2),
            )
            self.follow_ups.append(
                FollowUp.objects.create(
                    admission=admission,
                    patient=person.patient,
                    due_date=self.today - timedelta(days=out_days) + timedelta(days=7 if i % 2 else 3),
                    next_clinic=self.clinics[clinic],
                    doctor=doctor,
                )
            )

        caller = self.users["nurse"]
        attempts = [
            (0, [(Outcome.IMPROVED, 5, "Feeling much better, finished medicines.")], FollowUpStatus.DONE),
            (1, [(Outcome.WORSE, 3, "Breathless again at night.")], FollowUpStatus.ESCALATED),
            (2, [(Outcome.NO_ANSWER, None, ""), (Outcome.NO_ANSWER, None, "")], FollowUpStatus.ESCALATED),
            (3, [(Outcome.NO_ANSWER, None, "")], FollowUpStatus.DUE),
            (4, [(Outcome.SAME, 4, "Wound still sore, keeping clinic date.")], FollowUpStatus.DONE),
        ]
        for index, calls, status in attempts:
            fu = self.follow_ups[index]
            for n, (outcome, rating, note) in enumerate(calls):
                ca = ContactAttempt.objects.create(
                    follow_up=fu, outcome=outcome, service_rating=rating, note=note, staff=caller
                )
                ContactAttempt.objects.filter(pk=ca.pk).update(time=self.ago(30 - n * 20))
            fu.status = status
            fu.save(update_fields=["status"])

    # ---------------------------------------------------------------- lab

    def add_order(
        self,
        person: Person,
        code: str,
        step: LabStep,
        *,
        stale: bool,
        original: str | None = None,
        last_hours_ago: float | None = None,
    ) -> LabOrder:
        rng = self.rng
        service = self.services[code]
        allowed = service.expected_turnaround_hours or settings_store.get("lab.default_stale_hours")
        if last_hours_ago is None:
            last_hours_ago = allowed * 2 + rng.uniform(1, 6) if stale else allowed * rng.uniform(0.1, 0.6)
        steps = STEPS[: STEPS.index(step) + 1]
        times = [self.ago(last_hours_ago)]
        for _ in steps[:-1]:
            times.insert(0, times[0] - timedelta(minutes=rng.randint(30, 150)))
        if original is None:
            names = [a.alias for a in service.aliases.filter(language="en")]
            original = rng.choice(names)
        order = LabOrder.objects.create(
            patient=person.patient,
            service=service,
            original_name=original,
            ordered_by=rng.choice(self.doctors),
            ordered_at=times[0],
            result=rng.choice(self.results[code]) if STEPS.index(step) >= STEPS.index(LabStep.READY) else "",
        )
        for s, t in zip(steps, times, strict=True):
            LabStatusEvent.objects.create(order=order, step=s, time=t, desk=DESKS[s])
        return order

    def seed_labs(self) -> None:
        rng = self.rng
        # Demo pair: CBC on the original record (reviewed weeks ago), FBC on the duplicate (ready, no review).
        peter, peter_dup = self.demo_pair
        self.add_order(peter, "FBC", LabStep.REVIEWED, stale=False, original="CBC", last_hours_ago=24 * 20)
        self.add_order(peter_dup, "FBC", LabStep.READY, stale=False, original="FBC", last_hours_ago=20)
        self.add_order(peter_dup, "MAL", LabStep.REVIEWED, stale=False, original="BS for MPS", last_hours_ago=22)

        # Every step, fresh and stale, across inpatients first.
        plan = [
            (LabStep.ORDERED, False), (LabStep.ORDERED, True), (LabStep.COLLECTED, False), (LabStep.COLLECTED, True),
            (LabStep.PROCESSING, False), (LabStep.PROCESSING, True), (LabStep.READY, False), (LabStep.READY, True),
            (LabStep.REVIEWED, False), (LabStep.REVIEWED, False),
        ]  # fmt: skip
        inpatients = [a.patient for a in self.admitted]
        by_patient = {p.patient.pk: p for p in self.everyone}
        codes = list(self.services)
        for i, patient in enumerate(inpatients):
            person = by_patient[patient.pk]
            for k in range(1 + (i % 2)):
                step, stale = plan[(i * 2 + k) % len(plan)]
                self.add_order(person, rng.choice(codes), step, stale=stale)
        # The two Ahmeds: one Full Haemogram each, so the chart shows the alias in small text.
        a1, a2 = self.ward_pairs["Ward B"]
        self.add_order(a1, "FBC", LabStep.READY, stale=True, original="Full Haemogram")
        self.add_order(a2, "FBC", LabStep.PROCESSING, stale=False, original="CBC")
        # Outpatients with older, reviewed results.
        for p in self.free_people(n=8):
            self.add_order(p, rng.choice(codes), LabStep.REVIEWED, stale=False, last_hours_ago=rng.uniform(48, 400))

    # ---------------------------------------------------------------- front desk

    def seed_frontdesk(self) -> None:
        rng = self.rng
        slots_by_clinic: dict[str, list[AppointmentSlot]] = {name: [] for name in self.clinics}
        offset, made_days = 0, 0
        while made_days < 5:
            offset += 1
            if (self.today + timedelta(days=offset)).weekday() == 6:  # no clinics on Sunday
                continue
            made_days += 1
            for c_index, (name, clinic) in enumerate(self.clinics.items()):
                doctor = self.doctors[(c_index + offset) % len(self.doctors)]
                for n in range(6):
                    start = self.at(offset, 9) + timedelta(minutes=30 * n)
                    slots_by_clinic[name].append(
                        AppointmentSlot.objects.create(
                            clinic=clinic, doctor=doctor, start=start, end=start + timedelta(minutes=30)
                        )
                    )
        # About a quarter of slots are already booked.
        bookable = [p for p in self.people if not p.tag and id(p) not in self.dup_ids]
        for slots in slots_by_clinic.values():
            for slot in slots:
                if rng.random() < 0.25:
                    slot.booked_patient = rng.choice(bookable).patient
                    slot.save(update_fields=["booked_patient"])

        known = [p for p in bookable if p.phone][:3]
        for i, (channel, language, text, clinic, hours, status) in enumerate(BOOKINGS):
            person = known[i] if i < len(known) else None
            if person:
                caller_name, caller_phone = person.patient.full_name, person.phone
            else:
                caller_name = f"{rng.choice(FEMALE_FIRST + MALE_FIRST)} {rng.choice(LAST)}"
                caller_phone = self.new_phone()
            slot = None
            if status == BookingStatus.CONFIRMED:
                slot = next(s for s in slots_by_clinic[clinic] if s.booked_patient_id is None)
                if person:
                    slot.booked_patient = person.patient
                    slot.save(update_fields=["booked_patient"])
            req = BookingRequest.objects.create(
                channel=channel,
                raw_text=text,
                language=language,
                caller_name=caller_name,
                caller_phone=caller_phone,
                patient=person.patient if person else None,
                matched_clinic=self.clinics[clinic],
                slot=slot,
                status=status,
            )
            BookingRequest.objects.filter(pk=req.pk).update(created_at=self.ago(hours))

    # ---------------------------------------------------------------- visits and notes

    def seed_visits_and_notes(self) -> None:
        rng = self.rng
        adults = [p for p in self.people if not p.tag and id(p) not in self.dup_ids and p.age(self.today) >= 18]
        kids = [p for p in self.people if not p.tag and p.age(self.today) < 14]
        women = [p for p in adults if p.sex == Sex.FEMALE and p.age(self.today) <= 42]

        # Past visits with notes: (clinic, patient pool, days ago, clinician)
        noted = [
            ("General OPD", adults, 1, self.doctor),
            ("Diabetes", adults, 3, self.doctor),
            ("Paediatrics", kids, 4, self.users["dr.kosgei"]),
            ("Surgical OPD", adults, 5, self.users["dr.patel"]),
            ("General OPD", adults, 0, self.doctor),
            ("Antenatal", women, 6, self.users["dr.wanyama"]),
        ]
        for (clinic, pool, days, clinician), (raw, signed) in zip(noted, VISIT_NOTES, strict=True):
            when = self.at(-days, 9) + timedelta(minutes=rng.randint(0, 150)) if days else self.ago(3)
            visit = Visit.objects.create(
                patient=rng.choice(pool).patient, clinic=self.clinics[clinic], clinician=clinician, time=when
            )
            note = ClinicalNote.objects.create(visit=visit, raw_text=raw, sections=sort_into_sections(raw).sections)
            ClinicalNote.objects.filter(pk=note.pk).update(created_at=when + timedelta(minutes=15))
            if signed:
                ClinicalNote.objects.filter(pk=note.pk).update(
                    status=NoteStatus.SIGNED, signed_by=clinician, signed_at=when + timedelta(minutes=40)
                )

        # More past visits without notes, and today's list for the live demo.
        for _ in range(12):
            clinic = rng.choice(["General OPD", "Diabetes", "Surgical OPD", "Eye"])
            Visit.objects.create(
                patient=rng.choice(adults).patient,
                clinic=self.clinics[clinic],
                clinician=rng.choice(self.doctors),
                time=self.at(-rng.randint(1, 10), rng.randint(8, 15), rng.choice([0, 15, 30, 45])),
            )
        for n in range(4):  # seen in the last few hours, no note yet
            Visit.objects.create(
                patient=rng.choice(adults).patient,
                clinic=self.clinics["General OPD"],
                clinician=self.doctor,
                time=self.now - timedelta(minutes=40 * (n + 1)),
            )
        # The nurse also runs a few triage visits.
        for _ in range(2):
            Visit.objects.create(
                patient=rng.choice(adults).patient,
                clinic=self.clinics["General OPD"],
                clinician=self.users["nurse"],
                time=self.at(-1, rng.randint(8, 12)),
            )

    # ---------------------------------------------------------------- outreach

    def seed_outreach(self) -> None:
        rng = self.rng
        staff = self.users["nurse"]
        candidates = [p for p in self.people if not p.tag and id(p) not in self.dup_ids and p.age(self.today) >= 18]
        rng.shuffle(candidates)
        for c_index, (name, days_ago, place) in enumerate(CAMPS):
            camp = Camp.objects.create(name=name, date=self.today - timedelta(days=days_ago), place=place)
            for r in range(7 if c_index == 0 else 6):
                reason, clinic = CAMP_REASONS[(r + c_index * 3) % len(CAMP_REASONS)]
                existing = candidates.pop() if r % 2 == 0 else None
                if existing:
                    # How the camp volunteer wrote the name: sometimes without the middle name.
                    written = (
                        f"{existing.first_name} {existing.last_name}" if r % 4 == 0 else existing.patient.full_name
                    )
                    participant = (written, existing.phone, existing.date_of_birth)
                else:
                    stranger = self.random_person(set(), sex=rng.choice([Sex.FEMALE, Sex.MALE]))
                    participant = (
                        f"{stranger.first_name} {stranger.last_name}",
                        self.new_phone(),
                        None if r % 3 else stranger.date_of_birth,
                    )
                if r in (0, 2):
                    status = ReferralStatus.BOOKED
                elif r == 5:
                    status = ReferralStatus.UNREACHABLE
                else:
                    status = ReferralStatus.WAITING
                referral = CampReferral.objects.create(
                    camp=camp,
                    participant_name=participant[0],
                    participant_phone=participant[1],
                    participant_dob=participant[2],
                    reason=reason,
                    referred_to=self.clinics[clinic],
                    linked_patient=existing.patient if existing and status == ReferralStatus.BOOKED else None,
                    status=status,
                )
                if status == ReferralStatus.UNREACHABLE:
                    for n in range(2):
                        ca = ContactAttempt.objects.create(referral=referral, outcome=Outcome.NO_ANSWER, staff=staff)
                        ContactAttempt.objects.filter(pk=ca.pk).update(time=self.ago(24 * (days_ago - 2 - n * 2)))

    # ---------------------------------------------------------------- pharmacy

    def seed_pharmacy(self) -> None:
        attachment = "medicine_requests/synthetic-motivation-letter.txt"
        if not default_storage.exists(attachment):
            default_storage.save(attachment, ContentFile(b"Synthetic motivation letter for the Kamilisha demo.\n"))
        try:
            from pharmacy.checks import fix_list

            fix_list(MedicineRequest(medicine="x", requested_by=self.doctor))
        except NotImplementedError:
            fix_list = None

        labels = {
            "medicine": "Medicine name",
            "strength": "Strength (e.g. 500 mg)",
            "form": "Form (tablet, syrup, injection…)",
            "reason": "Reason for adding it",
            "attachment": "Supporting document attached",
        }
        pharmacist = self.users["pharmacist"]
        for i, (medicine, strength, form, reason, attach, status, returned) in enumerate(MEDICINE_REQUESTS):
            req = MedicineRequest(
                medicine=medicine,
                strength=strength,
                form=form,
                reason=reason,
                status=status,
                return_reason=returned,
                requested_by=self.doctors[i % len(self.doctors)],
                reviewed_by=pharmacist if status in (RequestStatus.APPROVED, RequestStatus.RETURNED) else None,
            )
            if attach:
                req.attachment.name = attachment
            if fix_list is not None:
                req.missing_fields = fix_list(req)
            else:
                req.missing_fields = [labels[f] for f in labels if not getattr(req, f)]
            req.save()
            MedicineRequest.objects.filter(pk=req.pk).update(created_at=self.ago(6 + 30 * i))

    # ---------------------------------------------------------------- review decisions

    def candidate_for(self, a: Person, b: Person) -> MatchCandidate | None:
        lo, hi = sorted((a.patient.pk, b.patient.pk))
        return MatchCandidate.objects.filter(patient_a_id=lo, patient_b_id=hi).first()

    def seed_decisions(self) -> None:
        """A few decisions so the queue has history; the demo pair stays open for the live Link."""
        by_kind: dict[str, list[tuple[Person, Person]]] = {}
        for base, dup, kind in self.planted[1:]:
            by_kind.setdefault(kind, []).append((base, dup))

        linked = next((c for c in (self.candidate_for(*p) for p in by_kind["married_name"]) if c), None)
        if linked:
            review.decide(
                linked,
                Decision.LINK,
                self.users["supervisor"],
                note="Confirmed with patient: married name, same ID number.",
            )
        unsure = next((c for c in (self.candidate_for(*p) for p in by_kind["no_id_estimated_dob"]) if c), None)
        if unsure:
            review.decide(
                unsure, Decision.NOT_SURE, self.users["nurse"], note="No ID on second record. Ask for ID at next visit."
            )
        planted_pairs = {frozenset((b.patient.pk, d.patient.pk)) for b, d, _ in self.planted}
        lookalike = (
            MatchCandidate.objects.exclude(pk__in=[c.pk for c in (linked, unsure) if c])
            .order_by("-score")
            .select_related("patient_a", "patient_b")
        )
        for c in lookalike:
            if frozenset((c.patient_a_id, c.patient_b_id)) not in planted_pairs:
                review.decide(
                    c,
                    Decision.KEEP_SEPARATE,
                    self.doctor,
                    note="Different people: checked date of birth with the patient.",
                )
                break

    # ---------------------------------------------------------------- files

    def write_planted_csv(self) -> None:
        buffer = io.StringIO()
        writer = csv.writer(buffer, lineterminator="\n")
        writer.writerow(["gnh_id_a", "gnh_id_b", "kind"])
        rows = sorted(tuple(sorted((b.patient.gnh_id, d.patient.gnh_id))) + (kind,) for b, d, kind in self.planted)
        writer.writerows(rows)
        content = buffer.getvalue()
        if not PLANTED_CSV.exists() or PLANTED_CSV.read_text(encoding="utf-8") != content:
            PLANTED_CSV.write_text(content, encoding="utf-8", newline="\n")
