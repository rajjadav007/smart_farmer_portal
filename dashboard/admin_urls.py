"""URL patterns for the Administrator Dashboard and management modules."""

from django.urls import path

from dashboard import admin_views

app_name = "administrator"

urlpatterns = [
    # User management
    path("users/", admin_views.admin_user_list_view, name="user_list"),
    path("users/<str:user_id>/", admin_views.admin_user_detail_view, name="user_detail"),
    path("users/<str:user_id>/edit/", admin_views.admin_user_edit_view, name="user_edit"),
    path(
        "users/<str:user_id>/toggle-status/",
        admin_views.admin_user_toggle_status_view,
        name="user_toggle_status",
    ),
    # Farmer management
    path("farmers/", admin_views.admin_farmer_list_view, name="farmer_list"),
    path("farmers/<str:farmer_id>/", admin_views.admin_farmer_detail_view, name="farmer_detail"),
    path(
        "farmers/<str:farmer_id>/toggle-status/",
        admin_views.admin_farmer_toggle_status_view,
        name="farmer_toggle_status",
    ),
    # Officer management
    path("officers/", admin_views.admin_officer_list_view, name="officer_list"),
    path("officers/add/", admin_views.admin_officer_add_view, name="officer_add"),
    path("officers/<str:officer_id>/", admin_views.admin_officer_detail_view, name="officer_detail"),
    path(
        "officers/<str:officer_id>/edit/",
        admin_views.admin_officer_edit_view,
        name="officer_edit",
    ),
    path(
        "officers/<str:officer_id>/toggle-status/",
        admin_views.admin_officer_toggle_status_view,
        name="officer_toggle_status",
    ),
    # Crop monitoring
    path("crops/", admin_views.admin_crop_list_view, name="crop_list"),
    path("crops/<str:crop_id>/", admin_views.admin_crop_detail_view, name="crop_detail"),
    # Farm activity monitoring
    path("activities/", admin_views.admin_activity_list_view, name="activity_list"),
    path(
        "activities/<str:activity_id>/",
        admin_views.admin_activity_detail_view,
        name="activity_detail",
    ),
    # Advisory management
    path("advisories/", admin_views.admin_advisory_list_view, name="advisory_list"),
    path(
        "advisories/<str:advisory_id>/",
        admin_views.admin_advisory_detail_view,
        name="advisory_detail",
    ),
    path(
        "advisories/<str:advisory_id>/edit/",
        admin_views.admin_advisory_edit_view,
        name="advisory_edit",
    ),
    path(
        "advisories/<str:advisory_id>/publish/",
        admin_views.admin_advisory_publish_view,
        name="advisory_publish",
    ),
    path(
        "advisories/<str:advisory_id>/unpublish/",
        admin_views.admin_advisory_unpublish_view,
        name="advisory_unpublish",
    ),
    path(
        "advisories/<str:advisory_id>/delete/",
        admin_views.admin_advisory_delete_view,
        name="advisory_delete",
    ),
    # Reports & Analytics
    path("reports/", admin_views.admin_reports_view, name="reports"),
    # Administrator Profile
    path("profile/", admin_views.admin_profile_view, name="profile"),
    path("profile/edit/", admin_views.admin_profile_edit_view, name="profile_edit"),
]
