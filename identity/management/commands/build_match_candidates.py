"""python manage.py build_match_candidates — score the Patient table and fill the review queue. Owner: Ian."""

from django.core.management.base import BaseCommand

from identity.resolver import generate_candidates


class Command(BaseCommand):
    help = "Create/update MatchCandidate rows for every pair at 'needs review' or above (idempotent, never merges)."

    def handle(self, *args, **options):
        n = generate_candidates()
        self.stdout.write(self.style.SUCCESS(f"build_match_candidates: {n} candidate rows created or updated."))
