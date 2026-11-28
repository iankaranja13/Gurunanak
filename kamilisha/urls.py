from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

# Each app owns its own urls.py. Add screens there, never here.
urlpatterns = [
    path("", include("core.urls")),
    path("identity/", include("identity.urls")),
    path("clinical/", include("clinical.urls")),
    path("frontdesk/", include("frontdesk.urls")),
    path("outreach/", include("outreach.urls")),
    path("pharmacy/", include("pharmacy.urls")),
    path("staffing/", include("staffing.urls")),
    path("office/", admin.site.urls),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
