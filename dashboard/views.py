"""Role-protected dashboard views."""

from django.shortcuts import render

from accounts.decorators import admin_required, farmer_required, officer_required
from activities.services import FarmActivityService
from advisories.services import AdvisoryService
from crops.services import CropService
from farmers.services import FarmerService


@farmer_required
def farmer_dashboard(request):
    """Main farmer dashboard with MongoDB-backed summary cards and recent items."""
    user_id = request.current_user["_id"]
    crop_service = CropService()
    activity_service = FarmActivityService()
    advisory_service = AdvisoryService()

    crop_stats = crop_service.get_dashboard_stats(user_id)
    context = {
        "current_user": request.current_user,
        "profile": FarmerService().get_full_profile(user_id),
        "total_crops": crop_stats["total_crops"],
        "total_cultivated_area": crop_stats["total_area"],
        "cultivated_area_unit": crop_stats["area_unit"],
        "total_activities": activity_service.count_for_farmer(user_id),
        "total_advisories": advisory_service.count_published_valid(),
        "recent_crops": crop_service.list_for_farmer(user_id, limit=5),
        "recent_activities": activity_service.list_for_farmer(user_id, limit=5),
        "available_advisories": advisory_service.list_published_valid(limit=5),
    }
    return render(request, "farmer/dashboard.html", context)


@officer_required
def officer_dashboard(request):
    """Placeholder dashboard for authenticated agricultural officers."""
    return render(
        request,
        "officer/dashboard.html",
        {"current_user": request.current_user},
    )


@admin_required
def admin_dashboard(request):
    """Placeholder dashboard for authenticated administrators."""
    return render(
        request,
        "administrator/dashboard.html",
        {"current_user": request.current_user},
    )
