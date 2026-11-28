from django.apps import AppConfig


class OutreachConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "outreach"
    verbose_name = "Outreach (camps, discharge follow-up)"

    def ready(self) -> None:
        from outreach import signals  # noqa: F401  (connects the discharge hook)
