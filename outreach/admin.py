from django.apps import apps
from django.contrib import admin

# Register every outreach model in /office/ so seed data can be inspected.
for model in apps.get_app_config("outreach").get_models():
    admin.site.register(model)
