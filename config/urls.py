"""Root URL configuration for smart_farmer_portal."""

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from django.views.generic import RedirectView

urlpatterns = [
    path("", RedirectView.as_view(pattern_name="accounts:login", permanent=False), name="home"),
    path("admin/", admin.site.urls),
    path("", include("accounts.urls")),
    path("", include("dashboard.urls")),
    path("farmer/", include("farmers.urls")),
    path("farmer/crops/", include("crops.urls")),
    path("farmer/activities/", include("activities.urls")),
    path("farmer/advisories/", include("advisories.urls")),
    path("officer/", include("advisories.officer_urls")),
    path("admin-dashboard/", include("dashboard.admin_urls")),
    path("notifications/", include("notifications.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
