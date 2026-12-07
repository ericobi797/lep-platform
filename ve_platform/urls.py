from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/", include("apps.api.urls")),
    path("", include("core.urls")),
]

# JSON error pages for /api/ paths (used when DEBUG is False).
handler404 = "apps.api.exceptions.not_found"
handler500 = "apps.api.exceptions.server_error"
