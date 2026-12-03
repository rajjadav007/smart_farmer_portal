from django.urls import path

from crops import views

app_name = "crops"

urlpatterns = [
    path("", views.crop_list_view, name="list"),
    path("add/", views.crop_add_view, name="add"),
    path("<str:crop_id>/", views.crop_detail_view, name="detail"),
    path("<str:crop_id>/edit/", views.crop_edit_view, name="edit"),
    path("<str:crop_id>/delete/", views.crop_delete_view, name="delete"),
]
