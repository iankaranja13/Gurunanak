"""Synthetic patients with planted duplicates for view and accuracy tests (independent of Delton's seed)."""

from datetime import date

from identity.services import create_patient

# (original, messy re-registration). Each pair is the same person.
PLANTED = [
    (
        dict(
            first_name="Mary",
            middle_name="Wanjiru",
            last_name="Kamau",
            date_of_birth=date(1985, 4, 12),
            sex="F",
            phone="254712345678",
        ),
        dict(first_name="Mary", middle_name="W.", last_name="Kamau", sex="F", phone="254712345678"),
    ),
    (
        dict(first_name="John", last_name="Otieno", date_of_birth=date(1990, 5, 6), sex="M", phone="254722000111"),
        dict(first_name="John", last_name="Otiyeno", date_of_birth=date(1990, 5, 6), sex="M", phone="254722000111"),
    ),
    (
        dict(first_name="Peter", last_name="Kariuki", date_of_birth=date(1979, 8, 9), sex="M", national_id="23456789"),
        dict(first_name="Kariuki", last_name="Peter", date_of_birth=date(1979, 8, 9), sex="M", national_id="23456789"),
    ),
    (
        dict(first_name="Jane", last_name="Wambui", date_of_birth=date(1988, 2, 3), sex="F", phone="254700111222"),
        dict(first_name="Jane", last_name="Otieno", date_of_birth=date(1988, 2, 3), sex="F", phone="254700111222"),
    ),
    (
        dict(first_name="Fatuma", last_name="Hassan", date_of_birth=date(1975, 3, 14), sex="F", phone="254733444555"),
        dict(first_name="Fatuma", last_name="Hasan", date_of_birth=date(1975, 3, 14), sex="F"),
    ),
    (
        dict(first_name="Samuel", last_name="Kiprono", date_of_birth=date(1992, 7, 11), sex="M", phone="254711222333"),
        dict(first_name="Samuel", last_name="Kiprono", date_of_birth=date(1992, 11, 7), sex="M", phone="254711222333"),
    ),
    (
        dict(first_name="Mohamed", last_name="Abdi", date_of_birth=date(1966, 9, 30), sex="M", phone="254720999888"),
        dict(
            first_name="Muhammad",
            last_name="Abdi",
            date_of_birth=date(1966, 1, 1),
            dob_is_estimated=True,
            sex="M",
            phone="254720999888",
        ),
    ),
    (
        dict(first_name="Esther", last_name="Njeri", date_of_birth=date(2001, 12, 25), sex="F", national_id="34567890"),
        dict(first_name="Esther", last_name="Njeri", date_of_birth=date(2001, 12, 25), sex="U"),
    ),
]

# Different people who look alike. None of these pairs is a duplicate.
DISTRACTORS = [
    dict(first_name="Mohammed", last_name="Ahmed", date_of_birth=date(1980, 3, 4), sex="M", phone="254711000001"),
    dict(first_name="Mohamed", last_name="Ahmed", date_of_birth=date(1955, 6, 1), sex="M", phone="254722000002"),
    dict(first_name="Grace", last_name="Achieng", date_of_birth=date(1995, 10, 10), sex="F", phone="254740000001"),
    dict(first_name="Grace", last_name="Akinyi", date_of_birth=date(1995, 10, 10), sex="F", phone="254740000002"),
    # A family sharing one phone.
    dict(first_name="Brian", last_name="Mwangi", date_of_birth=date(2015, 1, 20), sex="M", phone="254799000000"),
    dict(first_name="Ruth", last_name="Mwangi", date_of_birth=date(2012, 5, 5), sex="F", phone="254799000000"),
    dict(first_name="Joseph", last_name="Mwangi", date_of_birth=date(1983, 2, 2), sex="M", phone="254799000000"),
]


def build() -> set[frozenset[str]]:
    """Create the fixture patients; return the planted pairs as frozensets of GNH IDs."""
    truth = set()
    for original, copy in PLANTED:
        truth.add(frozenset({create_patient(**original).gnh_id, create_patient(**copy).gnh_id}))
    for d in DISTRACTORS:
        create_patient(**d)
    return truth
