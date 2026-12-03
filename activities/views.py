"""Farmer farm activity management views (list, detail, add, edit, delete)."""

import logging

from django.contrib import messages
from django.shortcuts import redirect, render
from pymongo.errors import PyMongoError

from accounts.decorators import farmer_required
from activities.services import ACTIVITY_TYPES, FarmActivityService
from crops.services import CropService

logger = logging.getLogger(__name__)

ACTIVITY_TYPE_LABELS = {
    "irrigation": "Irrigation",
    "fertilizer": "Fertilizer",
    "pesticide": "Pesticide",
    "weed_removal": "Weed Removal",
    "other": "Other",
}


def _extract_activity_form(post_data) -> dict[str, str]:
    return {
        "crop_id": post_data.get("crop_id", "").strip(),
        "activity_type": post_data.get("activity_type", "").strip().lower(),
        "activity_name": post_data.get("activity_name", "").strip(),
        "activity_date": post_data.get("activity_date", "").strip(),
        "description": post_data.get("description", "").strip(),
        "quantity": post_data.get("quantity", "").strip(),
        "quantity_unit": post_data.get("quantity_unit", "").strip(),
        "product_details": post_data.get("product_details", "").strip(),
    }


@farmer_required
def activity_list_view(request):
    """List all farming activities for the logged-in farmer."""
    activities = FarmActivityService().list_for_farmer(request.current_user["_id"])
    return render(
        request,
        "farmer/activities/list.html",
        {
            "current_user": request.current_user,
            "activities": activities,
            "type_labels": ACTIVITY_TYPE_LABELS,
        },
    )


@farmer_required
def activity_add_view(request):
    """Record a new farming activity against one of the farmer's own crops."""
    user_id = request.current_user["_id"]
    farmer_crops = CropService().list_for_farmer(user_id)
    form_data: dict[str, str] = {"activity_type": "irrigation"}

    if request.method == "POST":
        form_data = _extract_activity_form(request.POST)
        try:
            FarmActivityService().create_for_farmer(user_id, form_data)
            messages.success(request, "Farm activity recorded successfully.")
            return redirect("activities:list")
        except ValueError as exc:
            messages.error(request, str(exc))
        except PyMongoError:
            logger.exception("MongoDB error adding farm activity")
            messages.error(request, "Unable to save activity right now.")

    return render(
        request,
        "farmer/activities/form.html",
        {
            "current_user": request.current_user,
            "form_data": form_data,
            "farmer_crops": farmer_crops,
            "activity_types": [(k, ACTIVITY_TYPE_LABELS[k]) for k in ACTIVITY_TYPES],
            "is_edit": False,
        },
    )


@farmer_required
def activity_detail_view(request, activity_id: str):
    """View details of a single farming activity owned by the logged-in farmer."""
    activity = FarmActivityService().get_for_farmer(activity_id, request.current_user["_id"])
    if not activity:
        return render(request, "farmer/not_found.html", {"item_name": "Farm Activity"}, status=404)
    return render(
        request,
        "farmer/activities/detail.html",
        {
            "current_user": request.current_user,
            "activity": activity,
            "type_labels": ACTIVITY_TYPE_LABELS,
        },
    )


@farmer_required
def activity_edit_view(request, activity_id: str):
    """Edit a farming activity owned by the logged-in farmer."""
    user_id = request.current_user["_id"]
    service = FarmActivityService()
    activity = service.get_for_farmer(activity_id, user_id)
    if not activity:
        return render(request, "farmer/not_found.html", {"item_name": "Farm Activity"}, status=404)

    farmer_crops = CropService().list_for_farmer(user_id)
    form_data = {
        "crop_id": activity.get("crop_id_str", ""),
        "activity_type": activity.get("activity_type", "irrigation"),
        "activity_name": activity.get("activity_name", ""),
        "activity_date": (
            activity["activity_date"].strftime("%Y-%m-%d")
            if activity.get("activity_date")
            else ""
        ),
        "description": activity.get("description", ""),
        "quantity": activity.get("quantity") if activity.get("quantity") is not None else "",
        "quantity_unit": activity.get("quantity_unit") or "",
        "product_details": activity.get("product_details") or "",
    }

    if request.method == "POST":
        form_data = _extract_activity_form(request.POST)
        try:
            service.update_for_farmer(activity_id, user_id, form_data)
            messages.success(request, "Farm activity updated successfully.")
            return redirect("activities:detail", activity_id=activity_id)
        except ValueError as exc:
            messages.error(request, str(exc))
        except PyMongoError:
            logger.exception("MongoDB error updating farm activity")
            messages.error(request, "Unable to update activity right now.")

    return render(
        request,
        "farmer/activities/form.html",
        {
            "current_user": request.current_user,
            "form_data": form_data,
            "activity": activity,
            "farmer_crops": farmer_crops,
            "activity_types": [(k, ACTIVITY_TYPE_LABELS[k]) for k in ACTIVITY_TYPES],
            "is_edit": True,
        },
    )


@farmer_required
def activity_delete_view(request, activity_id: str):
    """Confirm and delete a farming activity owned by the logged-in farmer (POST required)."""
    user_id = request.current_user["_id"]
    service = FarmActivityService()
    activity = service.get_for_farmer(activity_id, user_id)
    if not activity:
        return render(request, "farmer/not_found.html", {"item_name": "Farm Activity"}, status=404)

    if request.method == "POST":
        service.delete_for_farmer(activity_id, user_id)
        messages.success(request, "Farm activity deleted successfully.")
        return redirect("activities:list")

    return render(
        request,
        "farmer/activities/confirm_delete.html",
        {"current_user": request.current_user, "activity": activity},
    )
