"""Farmer crop management views (list, detail, add, edit, delete)."""

import logging

from django.contrib import messages
from django.shortcuts import redirect, render
from pymongo.errors import PyMongoError

from accounts.decorators import farmer_required
from crops.services import AREA_UNITS, CROP_STATUSES, CropService, save_crop_image

logger = logging.getLogger(__name__)

STATUS_LABELS = {
    "planned": "Planned",
    "growing": "Growing",
    "near_harvest": "Near Harvest",
    "harvested": "Harvested",
    "failed": "Failed",
}


def _extract_crop_form(post_data) -> dict[str, str]:
    return {
        "crop_name": post_data.get("crop_name", "").strip(),
        "variety": post_data.get("variety", "").strip(),
        "cultivated_area": post_data.get("cultivated_area", "").strip(),
        "area_unit": post_data.get("area_unit", "").strip().lower(),
        "season": post_data.get("season", "").strip(),
        "sowing_date": post_data.get("sowing_date", "").strip(),
        "expected_harvest_date": post_data.get("expected_harvest_date", "").strip(),
        "actual_harvest_date": post_data.get("actual_harvest_date", "").strip(),
        "status": post_data.get("status", "").strip().lower(),
        "description": post_data.get("description", "").strip(),
    }


@farmer_required
def crop_list_view(request):
    """List all crops belonging to the logged-in farmer."""
    crops = CropService().list_for_farmer(request.current_user["_id"])
    return render(
        request,
        "farmer/crops/list.html",
        {"current_user": request.current_user, "crops": crops, "status_labels": STATUS_LABELS},
    )


@farmer_required
def crop_add_view(request):
    """Add a new crop for the logged-in farmer."""
    form_data: dict[str, str] = {"status": "planned", "area_unit": "acre"}
    if request.method == "POST":
        form_data = _extract_crop_form(request.POST)
        try:
            image_path = None
            if request.FILES.get("image"):
                image_path = save_crop_image(request.FILES["image"])
            CropService().create_for_farmer(
                request.current_user["_id"], {**form_data, "image": image_path}
            )
            messages.success(request, "Crop added successfully.")
            return redirect("crops:list")
        except ValueError as exc:
            messages.error(request, str(exc))
        except PyMongoError:
            logger.exception("MongoDB error adding crop")
            messages.error(request, "Unable to save crop right now.")

    return render(
        request,
        "farmer/crops/form.html",
        {
            "current_user": request.current_user,
            "form_data": form_data,
            "is_edit": False,
            "area_units": AREA_UNITS,
            "status_choices": [(k, STATUS_LABELS[k]) for k in CROP_STATUSES],
        },
    )


@farmer_required
def crop_detail_view(request, crop_id: str):
    """Display full details of a farmer's own crop."""
    crop = CropService().get_for_farmer(crop_id, request.current_user["_id"])
    if not crop:
        return render(request, "farmer/not_found.html", {"item_name": "Crop"}, status=404)
    return render(
        request,
        "farmer/crops/detail.html",
        {"current_user": request.current_user, "crop": crop, "status_labels": STATUS_LABELS},
    )


@farmer_required
def crop_edit_view(request, crop_id: str):
    """Edit an existing crop belonging to the logged-in farmer."""
    user_id = request.current_user["_id"]
    service = CropService()
    crop = service.get_for_farmer(crop_id, user_id)
    if not crop:
        return render(request, "farmer/not_found.html", {"item_name": "Crop"}, status=404)

    form_data = {
        "crop_name": crop.get("crop_name", ""),
        "variety": crop.get("variety", ""),
        "cultivated_area": crop.get("cultivated_area", ""),
        "area_unit": crop.get("area_unit", "acre"),
        "season": crop.get("season", ""),
        "sowing_date": crop["sowing_date"].strftime("%Y-%m-%d") if crop.get("sowing_date") else "",
        "expected_harvest_date": (
            crop["expected_harvest_date"].strftime("%Y-%m-%d")
            if crop.get("expected_harvest_date")
            else ""
        ),
        "actual_harvest_date": (
            crop["actual_harvest_date"].strftime("%Y-%m-%d")
            if crop.get("actual_harvest_date")
            else ""
        ),
        "status": crop.get("status", "planned"),
        "description": crop.get("description", ""),
        "image": crop.get("image"),
    }

    if request.method == "POST":
        form_data = _extract_crop_form(request.POST)
        form_data["image"] = crop.get("image")
        try:
            image_path = crop.get("image")
            if request.FILES.get("image"):
                image_path = save_crop_image(request.FILES["image"])
            service.update_for_farmer(crop_id, user_id, {**form_data, "image": image_path})
            messages.success(request, "Crop updated successfully.")
            return redirect("crops:detail", crop_id=crop_id)
        except ValueError as exc:
            messages.error(request, str(exc))
        except PyMongoError:
            logger.exception("MongoDB error updating crop")
            messages.error(request, "Unable to update crop right now.")

    return render(
        request,
        "farmer/crops/form.html",
        {
            "current_user": request.current_user,
            "form_data": form_data,
            "crop": crop,
            "is_edit": True,
            "area_units": AREA_UNITS,
            "status_choices": [(k, STATUS_LABELS[k]) for k in CROP_STATUSES],
        },
    )


@farmer_required
def crop_delete_view(request, crop_id: str):
    """Confirm and delete a crop belonging to the logged-in farmer (POST required)."""
    user_id = request.current_user["_id"]
    service = CropService()
    crop = service.get_for_farmer(crop_id, user_id)
    if not crop:
        return render(request, "farmer/not_found.html", {"item_name": "Crop"}, status=404)

    if request.method == "POST":
        service.delete_for_farmer(crop_id, user_id)
        messages.success(request, "Crop deleted successfully.")
        return redirect("crops:list")

    return render(
        request,
        "farmer/crops/confirm_delete.html",
        {"current_user": request.current_user, "crop": crop},
    )
