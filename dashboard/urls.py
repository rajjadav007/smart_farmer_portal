from django.urls import path

from dashboard import views

app_name = "dashboard"

urlpatterns = [
    path("farmer/dashboard/", views.farmer_dashboard, name="farmer_dashboard"),
    path("officer/dashboard/", views.officer_dashboard, name="officer_dashboard"),
    path("admin-dashboard/", views.admin_dashboard, name="admin_dashboard"),
]
