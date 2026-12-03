"""Administrator views for crop monitoring, activity monitoring, advisory management, and reports."""

import logging

from django.contrib import messages
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST
from pymongo.errors import PyMongoError

from accounts.decorators import admin_required
from activities.services import ACTIVITY_TYPES
from advisories.services import ADVISORY_STATUSES, advisory_to_form_data, extract_advisory_form
from crops.services import CROP_STATUSES
from dashboard.admin_services import AdminService
from dashboard.admin_views import _not_found, _safe_admin_redirect

logger = logging.getLogger(__name__)


@admin_required
def admin_crop_list_view(request):
    search = request.GET.get("q", "").strip()
    status = request.GET.get("status", "").strip().lower()
    if status not in CROP_STATUSES:
        status = ""
    season = request.GET.get("season", "").strip()
    paged = AdminService().list_crops(
        search=search or None, status=status or None, season=season or None, page=request.GET.get("page", "1")
    )
    return render(
        request,
        "administrator/crops/list.html",
        {
            "current_user": request.current_user,
            "crops": paged["items"],
            "pagination": paged,
            "search_query": search,
            "status_filter": status,
            "season_filter": season,
            "crop_statuses": CROP_STATUSES,
        },
    )


@admin_required
def admin_crop_detail_view(request, crop_id: str):
    detail = AdminService().get_crop_detail(crop_id)
    if not detail:
        return _not_found(request, "Crop")
    return render(request, "administrator/crops/detail.html", {"current_user": request.current_user, **detail})


@admin_required
def admin_activity_list_view(request):
    search = request.GET.get("q", "").strip()
    activity_type = request.GET.get("activity_type", "").strip().lower()
    if activity_type not in ACTIVITY_TYPES:
        activity_type = ""
    activity_date = request.GET.get("date", "").strip()
    paged = AdminService().list_activities(
        search=search or None,
        activity_type=activity_type or None,
        activity_date=activity_date or None,
        page=request.GET.get("page", "1"),
    )
    return render(
        request,
        "administrator/activities/list.html",
        {
            "current_user": request.current_user,
            "activities": paged["items"],
            "pagination": paged,
            "search_query": search,
            "type_filter": activity_type,
            "date_filter": activity_date,
            "activity_types": ACTIVITY_TYPES,
        },
    )


@admin_required
def admin_activity_detail_view(request, activity_id: str):
    detail = AdminService().get_activity_detail(activity_id)
    if not detail:
        return _not_found(request, "Farm Activity")
    return render(
        request, "administrator/activities/detail.html", {"current_user": request.current_user, **detail}
    )


@admin_required
def admin_advisory_list_view(request):
    search = request.GET.get("q", "").strip()
    status = request.GET.get("status", "").strip().lower()
    if status not in ADVISORY_STATUSES:
        status = ""
    paged = AdminService().list_advisories(
        search=search or None, status=status or None, page=request.GET.get("page", "1")
    )
    return render(
        request,
        "administrator/advisories/list.html",
        {
            "current_user": request.current_user,
            "advisories": paged["items"],
            "pagination": paged,
            "search_query": search,
            "status_filter": status,
        },
    )


@admin_required
def admin_advisory_detail_view(request, advisory_id: str):
    detail = AdminService().get_advisory_detail(advisory_id)
    if not detail:
        return _not_found(request, "Advisory")
    return render(
        request, "administrator/advisories/detail.html", {"current_user": request.current_user, **detail}
    )


@admin_required
def admin_advisory_edit_view(request, advisory_id: str):
    service = AdminService()
    detail = service.get_advisory_detail(advisory_id)
    if not detail:
        return _not_found(request, "Advisory")

    advisory = detail["advisory"]
    form_data = advisory_to_form_data(advisory)
    if request.method == "POST":
        form_data = extract_advisory_form(request.POST)
        try:
            if not service.update_advisory(advisory_id, form_data):
                return _not_found(request, "Advisory")
            messages.success(request, "Advisory updated successfully.")
            return redirect("administrator:advisory_detail", advisory_id=advisory_id)
        except ValueError as exc:
            messages.error(request, str(exc))
        except PyMongoError:
            logger.exception("MongoDB error updating advisory")
            messages.error(request, "Unable to update advisory right now.")

    return render(
        request,
        "administrator/advisories/edit.html",
        {
            "current_user": request.current_user,
            "advisory": advisory,
            "officer": detail["officer"],
            "form_data": form_data,
        },
    )


def _set_advisory_status(request, advisory_id: str, status: str, success_msg: str):
    try:
        if not AdminService().set_advisory_status(advisory_id, status):
            return _not_found(request, "Advisory")
        messages.success(request, success_msg)
    except PyMongoError:
        logger.exception("MongoDB error updating advisory status")
        messages.error(request, "Unable to update advisory status right now.")
    return _safe_admin_redirect(request, "administrator:advisory_list")


@admin_required
@require_POST
def admin_advisory_publish_view(request, advisory_id: str):
    return _set_advisory_status(
        request, advisory_id, "published", "Advisory published and visible to farmers."
    )


@admin_required
@require_POST
def admin_advisory_unpublish_view(request, advisory_id: str):
    return _set_advisory_status(
        request, advisory_id, "draft", "Advisory unpublished and moved to drafts."
    )


@admin_required
def admin_advisory_delete_view(request, advisory_id: str):
    service = AdminService()
    detail = service.get_advisory_detail(advisory_id)
    if not detail:
        return _not_found(request, "Advisory")
    if request.method == "POST":
        try:
            if not service.delete_advisory(advisory_id):
                return _not_found(request, "Advisory")
            messages.success(request, "Advisory deleted successfully.")
            return redirect("administrator:advisory_list")
        except PyMongoError:
            logger.exception("MongoDB error deleting advisory")
            messages.error(request, "Unable to delete advisory right now.")
    return render(
        request,
        "administrator/advisories/confirm_delete.html",
        {"current_user": request.current_user, **detail},
    )


@admin_required
def admin_reports_view(request):
    return render(
        request,
        "administrator/reports.html",
        {"current_user": request.current_user, "reports": AdminService().get_reports_data()},
    )
