from django.urls import path

from activities import views

app_name = "activities"

urlpatterns = [
    path("", views.activity_list_view, name="list"),
    path("add/", views.activity_add_view, name="add"),
    path("<str:activity_id>/", views.activity_detail_view, name="detail"),
    path("<str:activity_id>/edit/", views.activity_edit_view, name="edit"),
    path("<str:activity_id>/delete/", views.activity_delete_view, name="delete"),
]
