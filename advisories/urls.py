from django.urls import path

from advisories import views

app_name = "advisories"

urlpatterns = [
    path("", views.advisory_list_view, name="list"),
    path("<str:advisory_id>/", views.advisory_detail_view, name="detail"),
]
