"""Seed data — owner: Delton.

Target (proposal): ~120 patients with 25 planted duplicates and known answers, 3 same-name ward
pairs (both Ahmeds on Ward B), mixed test names (CBC/FBC/Full Haemogram), lab orders at every step
including stale ones, 2 camps, discharges with follow-ups, booking requests in English and Kiswahili,
30 staff with 2 weeks of shifts and some leave, a few medicine requests with missing fields.

Rules: synthetic names only; deterministic (fixed random seed) so the demo is the same every reset;
create patients through identity.services.create_patient() so GNH IDs are real.
"""

from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import transaction

from frontdesk import seed as frontdesk_seed


class Command(BaseCommand):
    help = "Load the synthetic demo dataset."

    @transaction.atomic
    def handle(self, *args, **options):
        call_command("create_demo_users")
        frontdesk_seed.seed()  # Nelson: clinics, keywords, slots, booking requests
        # Delton: add one function per app below, e.g. seed_clinical(), seed_identity(), ...
        self.stdout.write(self.style.WARNING("seed_demo: only demo users so far — Delton adds the rest."))
