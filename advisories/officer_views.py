"""Agricultural Officer views for advisory management (CRUD, publish, unpublish)."""

import logging

from django.contrib import messages
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST
from pymongo.errors import PyMongoError

from accounts.decorators import officer_required
from advisories.services import ADVISORY_STATUSES, AdvisoryService

logger = logging.getLogger(__name__)


def _extract_advisory_form(post_data) -> dict[str, str]:
    return {
        "title": post_data.get("title", "").strip(),
        "crop_name": post_data.get("crop_name", "").strip(),
        "crop_variety": post_data.get("crop_variety", "").strip(),
        "season": post_data.get("season", "").strip(),
        "growth_stage": post_data.get("growth_stage", "").strip(),
        "recommendations": post_data.get("recommendations", "").strip(),
        "precautions": post_data.get("precautions", "").strip(),
        "valid_from": post_data.get("valid_from", "").strip(),
        "valid_until": post_data.get("valid_until", "").strip(),
        "status": post_data.get("status", "").strip().lower(),
    }


@officer_required
def officer_advisory_list_view(request):
    """List advisories created by the logged-in officer with status filter and search."""
    status_filter = request.GET.get("status", "").strip().lower()
    if status_filter not in ADVISORY_STATUSES:
        status_filter = ""
    search_query = request.GET.get("q", "").strip()

    advisories = AdvisoryService().list_for_officer(
        request.current_user["_id"],
        status=status_filter or None,
        search=search_query or None,
    )
    return render(
        request,
        "officer/advisories/list.html",
        {
            "current_user": request.current_user,
            "advisories": advisories,
            "status_filter": status_filter,
            "search_query": search_query,
        },
    )


@officer_required
def officer_advisory_add_view(request):
    """Create a new advisory (as draft or published) for the logged-in officer."""
    form_data: dict[str, str] = {"status": "draft"}
    if request.method == "POST":
        form_data = _extract_advisory_form(request.POST)
        try:
            advisory_id = AdvisoryService().create_for_officer(
                request.current_user["_id"], form_data
            )
            action_word = "published" if form_data["status"] == "published" else "saved as draft"
            messages.success(request, f"Advisory {action_word} successfully.")
            return redirect("officer:advisory_detail", advisory_id=str(advisory_id))
        except ValueError as exc:
            messages.error(request, str(exc))
        except PyMongoError:
            logger.exception("MongoDB error creating advisory")
            messages.error(request, "Unable to save advisory right now.")

    return render(
        request,
        "officer/advisories/form.html",
        {
            "current_user": request.current_user,
            "form_data": form_data,
            "is_edit": False,
        },
    )


@officer_required
def officer_advisory_detail_view(request, advisory_id: str):
    """View details of a single advisory owned by the logged-in officer."""
    advisory = AdvisoryService().get_for_officer(advisory_id, request.current_user["_id"])
    if not advisory:
        return render(request, "officer/not_found.html", {"item_name": "Advisory"}, status=404)
    return render(
        request,
        "officer/advisories/detail.html",
        {"current_user": request.current_user, "advisory": advisory},
    )


@officer_required
def officer_advisory_edit_view(request, advisory_id: str):
    """Edit an existing advisory owned by the logged-in officer."""
    officer_id = request.current_user["_id"]
    service = AdvisoryService()
    advisory = service.get_for_officer(advisory_id, officer_id)
    if not advisory:
        return render(request, "officer/not_found.html", {"item_name": "Advisory"}, status=404)

    form_data = {
        "title": advisory.get("title", ""),
        "crop_name": advisory.get("crop_name", ""),
        "crop_variety": advisory.get("crop_variety") or "",
        "season": advisory.get("season", ""),
        "growth_stage": advisory.get("growth_stage", ""),
        "recommendations": advisory.get("recommendations", ""),
        "precautions": advisory.get("precautions", ""),
        "valid_from": (
            advisory["valid_from"].strftime("%Y-%m-%d") if advisory.get("valid_from") else ""
        ),
        "valid_until": (
            advisory["valid_until"].strftime("%Y-%m-%d") if advisory.get("valid_until") else ""
        ),
        "status": advisory.get("status", "draft"),
    }

    if request.method == "POST":
        form_data = _extract_advisory_form(request.POST)
        try:
            updated = service.update_for_officer(advisory_id, officer_id, form_data)
            if not updated:
                return render(
                    request, "officer/not_found.html", {"item_name": "Advisory"}, status=404
                )
            messages.success(request, "Advisory updated successfully.")
            return redirect("officer:advisory_detail", advisory_id=advisory_id)
        except ValueError as exc:
            messages.error(request, str(exc))
        except PyMongoError:
            logger.exception("MongoDB error updating advisory")
            messages.error(request, "Unable to update advisory right now.")

    return render(
        request,
        "officer/advisories/form.html",
        {
            "current_user": request.current_user,
            "form_data": form_data,
            "advisory": advisory,
            "is_edit": True,
        },
    )


@officer_required
def officer_advisory_delete_view(request, advisory_id: str):
    """Confirm and delete an advisory owned by the logged-in officer."""
    officer_id = request.current_user["_id"]
    service = AdvisoryService()
    advisory = service.get_for_officer(advisory_id, officer_id)
    if not advisory:
        return render(request, "officer/not_found.html", {"item_name": "Advisory"}, status=404)

    if request.method == "POST":
        try:
            deleted = service.delete_for_officer(advisory_id, officer_id)
            if not deleted:
                return render(
                    request, "officer/not_found.html", {"item_name": "Advisory"}, status=404
                )
            messages.success(request, "Advisory deleted successfully.")
            return redirect("officer:advisory_list")
        except PyMongoError:
            logger.exception("MongoDB error deleting advisory")
            messages.error(request, "Unable to delete advisory right now.")

    return render(
        request,
        "officer/advisories/confirm_delete.html",
        {"current_user": request.current_user, "advisory": advisory},
    )


def _change_status(request, advisory_id: str, target_status: str, success_msg: str):
    try:
        changed = AdvisoryService().set_status_for_officer(
            advisory_id, request.current_user["_id"], target_status
        )
    except PyMongoError:
        logger.exception("MongoDB error changing advisory status")
        messages.error(request, "Unable to update advisory status right now.")
        return redirect("officer:advisory_list")

    if not changed:
        return render(request, "officer/not_found.html", {"item_name": "Advisory"}, status=404)

    messages.success(request, success_msg)
    next_url = request.POST.get("next", "").strip()
    if next_url.startswith("/officer/"):
        return redirect(next_url)
    return redirect("officer:advisory_list")


@officer_required
@require_POST
def officer_advisory_publish_view(request, advisory_id: str):
    """Publish a draft advisory owned by the logged-in officer."""
    return _change_status(
        request, advisory_id, "published", "Advisory published and visible to farmers."
    )


@officer_required
@require_POST
def officer_advisory_unpublish_view(request, advisory_id: str):
    """Unpublish an advisory back to draft."""
    return _change_status(
        request, advisory_id, "draft", "Advisory unpublished and moved to drafts."
    )
