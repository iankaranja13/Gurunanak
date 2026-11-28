from django.core.management import call_command
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Wipe the database and reload the demo. Synthetic data only."

    def handle(self, *args, **options):
        call_command("flush", interactive=False)
        call_command("migrate", verbosity=0)
        call_command("seed_demo")
        self.stdout.write(self.style.SUCCESS("Demo reset."))
