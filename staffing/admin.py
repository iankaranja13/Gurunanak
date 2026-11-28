from django.apps import apps
from django.contrib import admin

# Register every staffing model in /office/ so seed data can be inspected.
for model in apps.get_app_config("staffing").get_models():
    admin.site.register(model)
