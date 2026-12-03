"""Farmer profile viewing and editing views."""

import logging

from django.contrib import messages
from django.shortcuts import redirect, render
from pymongo.errors import PyMongoError

from accounts.decorators import farmer_required
from farmers.services import LAND_UNITS, FarmerService

logger = logging.getLogger(__name__)


@farmer_required
def profile_view(request):
    """Display the logged-in farmer's profile."""
    profile = FarmerService().get_full_profile(request.current_user["_id"])
    return render(
        request,
        "farmer/profile.html",
        {"current_user": request.current_user, "profile": profile},
    )


@farmer_required
def profile_edit_view(request):
    """Allow the logged-in farmer to edit their own profile."""
    user_id = request.current_user["_id"]
    service = FarmerService()
    profile = service.get_full_profile(user_id)

    if request.method == "POST":
        form_data = {
            "full_name": request.POST.get("full_name", "").strip(),
            "email": profile.get("email", "") if profile else "",
            "mobile": request.POST.get("mobile", "").strip(),
            "village": request.POST.get("village", "").strip(),
            "district": request.POST.get("district", "").strip(),
            "state": request.POST.get("state", "").strip(),
            "land_area": request.POST.get("land_area", "").strip(),
            "land_unit": request.POST.get("land_unit", "").strip().lower(),
        }
        try:
            service.update_profile(user_id, form_data)
            request.session["user_name"] = form_data["full_name"]
            messages.success(request, "Profile updated successfully.")
            return redirect("farmers:profile")
        except ValueError as exc:
            messages.error(request, str(exc))
            profile = form_data
        except PyMongoError:
            logger.exception("MongoDB error updating farmer profile")
            messages.error(request, "Unable to update profile right now.")
            profile = form_data

    return render(
        request,
        "farmer/profile_edit.html",
        {
            "current_user": request.current_user,
            "profile": profile,
            "land_units": LAND_UNITS,
        },
    )
