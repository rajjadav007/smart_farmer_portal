from django.urls import path

from accounts import views as account_views
from advisories import officer_views

app_name = "officer"

urlpatterns = [
    path("profile/", account_views.officer_profile_view, name="profile"),
    path("profile/edit/", account_views.officer_profile_edit_view, name="profile_edit"),
    path("advisories/", officer_views.officer_advisory_list_view, name="advisory_list"),
    path("advisories/add/", officer_views.officer_advisory_add_view, name="advisory_add"),
    path(
        "advisories/<str:advisory_id>/",
        officer_views.officer_advisory_detail_view,
        name="advisory_detail",
    ),
    path(
        "advisories/<str:advisory_id>/edit/",
        officer_views.officer_advisory_edit_view,
        name="advisory_edit",
    ),
    path(
        "advisories/<str:advisory_id>/delete/",
        officer_views.officer_advisory_delete_view,
        name="advisory_delete",
    ),
    path(
        "advisories/<str:advisory_id>/publish/",
        officer_views.officer_advisory_publish_view,
        name="advisory_publish",
    ),
    path(
        "advisories/<str:advisory_id>/unpublish/",
        officer_views.officer_advisory_unpublish_view,
        name="advisory_unpublish",
    ),
]
