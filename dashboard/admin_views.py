"""Administrator Dashboard and management views (users, farmers, officers, crops, activities, advisories, reports, profile)."""

import logging

from django.contrib import messages
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST
from pymongo.errors import PyMongoError

from accounts.decorators import admin_required
from accounts.services import USER_ROLES
from activities.services import ACTIVITY_TYPES
from advisories.services import ADVISORY_STATUSES
from crops.services import CROP_STATUSES
from dashboard.admin_services import AdminService

logger = logging.getLogger(__name__)


def _not_found(request, item_name: str = "Record"):
    return render(
        request,
        "administrator/not_found.html",
        {"current_user": request.current_user, "item_name": item_name},
        status=404,
    )


def _safe_admin_redirect(request, fallback_name: str, **kwargs):
    next_url = request.POST.get("next", "").strip()
    if next_url.startswith("/admin-dashboard/"):
        return redirect(next_url)
    return redirect(fallback_name, **kwargs)


# ------------------------------------------------------------------
# 1. Administrator Dashboard
# ------------------------------------------------------------------
@admin_required
def admin_dashboard_view(request):
    """Main administrator dashboard with real MongoDB summary cards and recent items."""
    summary = AdminService().get_dashboard_summary()
    return render(
        request,
        "administrator/dashboard.html",
        {
            "current_user": request.current_user,
            **summary,
        },
    )


# ------------------------------------------------------------------
# 2. User Management
# ------------------------------------------------------------------
@admin_required
def admin_user_list_view(request):
    search = request.GET.get("q", "").strip()
    role = request.GET.get("role", "").strip().lower()
    if role not in USER_ROLES:
        role = ""
    page = request.GET.get("page", "1")

    paged = AdminService().list_users(search=search or None, role=role or None, page=page)
    return render(
        request,
        "administrator/users/list.html",
        {
            "current_user": request.current_user,
            "users": paged["items"],
            "pagination": paged,
            "search_query": search,
            "role_filter": role,
            "roles": USER_ROLES,
        },
    )


@admin_required
def admin_user_detail_view(request, user_id: str):
    detail = AdminService().get_user_detail(user_id)
    if not detail:
        return _not_found(request, "User")
    return render(
        request,
        "administrator/users/detail.html",
        {"current_user": request.current_user, **detail},
    )


@admin_required
def admin_user_edit_view(request, user_id: str):
    service = AdminService()
    detail = service.get_user_detail(user_id)
    if not detail:
        return _not_found(request, "User")

    user = detail["user"]
    form_data = {
        "full_name": user.get("full_name", ""),
        "mobile": user.get("mobile", ""),
    }
    if request.method == "POST":
        form_data = {
            "full_name": request.POST.get("full_name", "").strip(),
            "mobile": request.POST.get("mobile", "").strip(),
        }
        try:
            service.update_user(user_id, form_data)
            if str(request.current_user["_id"]) == user["id"]:
                request.session["user_name"] = form_data["full_name"]
            messages.success(request, "User account updated successfully.")
            return redirect("administrator:user_detail", user_id=user_id)
        except ValueError as exc:
            messages.error(request, str(exc))
        except PyMongoError:
            logger.exception("MongoDB error updating user")
            messages.error(request, "Unable to update user right now.")

    return render(
        request,
        "administrator/users/edit.html",
        {"current_user": request.current_user, "target_user": user, "form_data": form_data},
    )


@admin_required
@require_POST
def admin_user_toggle_status_view(request, user_id: str):
    try:
        new_status = AdminService().toggle_user_status(user_id)
        label = "activated" if new_status else "deactivated"
        messages.success(request, f"User account {label} successfully.")
    except ValueError as exc:
        messages.error(request, str(exc))
    except PyMongoError:
        logger.exception("MongoDB error toggling user status")
        messages.error(request, "Unable to update account status right now.")
    return _safe_admin_redirect(request, "administrator:user_list")


# ------------------------------------------------------------------
# 3. Farmer Management
# ------------------------------------------------------------------
@admin_required
def admin_farmer_list_view(request):
    search = request.GET.get("q", "").strip()
    page = request.GET.get("page", "1")
    paged = AdminService().list_farmers(search=search or None, page=page)
    return render(
        request,
        "administrator/farmers/list.html",
        {
            "current_user": request.current_user,
            "farmers": paged["items"],
            "pagination": paged,
            "search_query": search,
        },
    )


@admin_required
def admin_farmer_detail_view(request, farmer_id: str):
    detail = AdminService().get_farmer_detail(farmer_id)
    if not detail:
        return _not_found(request, "Farmer")
    return render(
        request,
        "administrator/farmers/detail.html",
        {"current_user": request.current_user, **detail},
    )


@admin_required
@require_POST
def admin_farmer_toggle_status_view(request, farmer_id: str):
    try:
        new_status = AdminService().toggle_farmer_status(farmer_id)
        label = "activated" if new_status else "deactivated"
        messages.success(request, f"Farmer account {label} successfully.")
    except ValueError as exc:
        messages.error(request, str(exc))
    except PyMongoError:
        logger.exception("MongoDB error toggling farmer status")
        messages.error(request, "Unable to update farmer status right now.")
    return _safe_admin_redirect(request, "administrator:farmer_list")


# ------------------------------------------------------------------
# 4. Agricultural Officer Management
# ------------------------------------------------------------------
@admin_required
def admin_officer_list_view(request):
    search = request.GET.get("q", "").strip()
    page = request.GET.get("page", "1")
    paged = AdminService().list_officers(search=search or None, page=page)
    return render(
        request,
        "administrator/officers/list.html",
        {
            "current_user": request.current_user,
            "officers": paged["items"],
            "pagination": paged,
            "search_query": search,
        },
    )


@admin_required
def admin_officer_add_view(request):
    form_data: dict[str, str] = {}
    if request.method == "POST":
        form_data = {
            "full_name": request.POST.get("full_name", "").strip(),
            "email": request.POST.get("email", "").strip(),
            "mobile": request.POST.get("mobile", "").strip(),
        }
        payload = {
            **form_data,
            "password": request.POST.get("password", ""),
            "confirm_password": request.POST.get("confirm_password", ""),
        }
        try:
            officer_id = AdminService().create_officer(
                str(request.current_user["_id"]), payload
            )
            messages.success(request, "Agricultural Officer account created successfully.")
            return redirect("administrator:officer_detail", officer_id=str(officer_id))
        except (ValueError, PermissionError) as exc:
            messages.error(request, str(exc))
        except PyMongoError:
            logger.exception("MongoDB error creating officer")
            messages.error(request, "Unable to create officer account right now.")

    return render(
        request,
        "administrator/officers/form.html",
        {"current_user": request.current_user, "form_data": form_data, "is_edit": False},
    )


@admin_required
def admin_officer_detail_view(request, officer_id: str):
    detail = AdminService().get_officer_detail(officer_id)
    if not detail:
        return _not_found(request, "Agricultural Officer")
    return render(
        request,
        "administrator/officers/detail.html",
        {"current_user": request.current_user, **detail},
    )


@admin_required
def admin_officer_edit_view(request, officer_id: str):
    service = AdminService()
    detail = service.get_officer_detail(officer_id)
    if not detail:
        return _not_found(request, "Agricultural Officer")

    officer = detail["officer"]
    form_data = {
        "full_name": officer.get("full_name", ""),
        "mobile": officer.get("mobile", ""),
    }
    if request.method == "POST":
        form_data = {
            "full_name": request.POST.get("full_name", "").strip(),
            "mobile": request.POST.get("mobile", "").strip(),
        }
        try:
            service.update_officer(officer_id, form_data)
            messages.success(request, "Agricultural Officer updated successfully.")
            return redirect("administrator:officer_detail", officer_id=officer_id)
        except (ValueError, PermissionError) as exc:
            messages.error(request, str(exc))
        except PyMongoError:
            logger.exception("MongoDB error updating officer")
            messages.error(request, "Unable to update officer right now.")

    return render(
        request,
        "administrator/officers/form.html",
        {
            "current_user": request.current_user,
            "officer": officer,
            "form_data": form_data,
            "is_edit": True,
        },
    )


@admin_required
@require_POST
def admin_officer_toggle_status_view(request, officer_id: str):
    try:
        new_status = AdminService().toggle_officer_status(officer_id)
        label = "activated" if new_status else "deactivated"
        messages.success(request, f"Officer account {label} successfully.")
    except ValueError as exc:
        messages.error(request, str(exc))
    except PyMongoError:
        logger.exception("MongoDB error toggling officer status")
        messages.error(request, "Unable to update officer status right now.")
    return _safe_admin_redirect(request, "administrator:officer_list")


# ------------------------------------------------------------------
# 5. Crop Monitoring
# ------------------------------------------------------------------
@admin_required
def admin_crop_list_view(request):
    search = request.GET.get("q", "").strip()
    status = request.GET.get("status", "").strip().lower()
    if status not in CROP_STATUSES:
        status = ""
    season = request.GET.get("season", "").strip()
    page = request.GET.get("page", "1")

    paged = AdminService().list_crops(
        search=search or None,
        status=status or None,
        season=season or None,
        page=page,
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
    return render(
        request,
        "administrator/crops/detail.html",
        {"current_user": request.current_user, **detail},
    )


# ------------------------------------------------------------------
# 6. Farm Activity Monitoring
# ------------------------------------------------------------------
@admin_required
def admin_activity_list_view(request):
    search = request.GET.get("q", "").strip()
    activity_type = request.GET.get("activity_type", "").strip().lower()
    if activity_type not in ACTIVITY_TYPES:
        activity_type = ""
    activity_date = request.GET.get("date", "").strip()
    page = request.GET.get("page", "1")

    paged = AdminService().list_activities(
        search=search or None,
        activity_type=activity_type or None,
        activity_date=activity_date or None,
        page=page,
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
        request,
        "administrator/activities/detail.html",
        {"current_user": request.current_user, **detail},
    )


# ------------------------------------------------------------------
# 7. Advisory Management
# ------------------------------------------------------------------
@admin_required
def admin_advisory_list_view(request):
    search = request.GET.get("q", "").strip()
    status = request.GET.get("status", "").strip().lower()
    if status not in ADVISORY_STATUSES:
        status = ""
    page = request.GET.get("page", "1")

    paged = AdminService().list_advisories(
        search=search or None, status=status or None, page=page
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
        request,
        "administrator/advisories/detail.html",
        {"current_user": request.current_user, **detail},
    )


@admin_required
def admin_advisory_edit_view(request, advisory_id: str):
    service = AdminService()
    detail = service.get_advisory_detail(advisory_id)
    if not detail:
        return _not_found(request, "Advisory")

    advisory = detail["advisory"]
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
        form_data = {
            "title": request.POST.get("title", "").strip(),
            "crop_name": request.POST.get("crop_name", "").strip(),
            "crop_variety": request.POST.get("crop_variety", "").strip(),
            "season": request.POST.get("season", "").strip(),
            "growth_stage": request.POST.get("growth_stage", "").strip(),
            "recommendations": request.POST.get("recommendations", "").strip(),
            "precautions": request.POST.get("precautions", "").strip(),
            "valid_from": request.POST.get("valid_from", "").strip(),
            "valid_until": request.POST.get("valid_until", "").strip(),
            "status": request.POST.get("status", "").strip().lower(),
        }
        try:
            updated = service.update_advisory(advisory_id, form_data)
            if not updated:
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


@admin_required
@require_POST
def admin_advisory_publish_view(request, advisory_id: str):
    try:
        changed = AdminService().set_advisory_status(advisory_id, "published")
        if not changed:
            return _not_found(request, "Advisory")
        messages.success(request, "Advisory published and visible to farmers.")
    except PyMongoError:
        logger.exception("MongoDB error publishing advisory")
        messages.error(request, "Unable to publish advisory right now.")
    return _safe_admin_redirect(request, "administrator:advisory_list")


@admin_required
@require_POST
def admin_advisory_unpublish_view(request, advisory_id: str):
    try:
        changed = AdminService().set_advisory_status(advisory_id, "draft")
        if not changed:
            return _not_found(request, "Advisory")
        messages.success(request, "Advisory unpublished and moved to drafts.")
    except PyMongoError:
        logger.exception("MongoDB error unpublishing advisory")
        messages.error(request, "Unable to unpublish advisory right now.")
    return _safe_admin_redirect(request, "administrator:advisory_list")


@admin_required
def admin_advisory_delete_view(request, advisory_id: str):
    service = AdminService()
    detail = service.get_advisory_detail(advisory_id)
    if not detail:
        return _not_found(request, "Advisory")

    if request.method == "POST":
        try:
            deleted = service.delete_advisory(advisory_id)
            if not deleted:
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


# ------------------------------------------------------------------
# 8. Reports & Analytics
# ------------------------------------------------------------------
@admin_required
def admin_reports_view(request):
    reports = AdminService().get_reports_data()
    return render(
        request,
        "administrator/reports.html",
        {"current_user": request.current_user, "reports": reports},
    )


# ------------------------------------------------------------------
# 9. Administrator Profile
# ------------------------------------------------------------------
@admin_required
def admin_profile_view(request):
    profile = AdminService().get_admin_profile(str(request.current_user["_id"]))
    if not profile:
        return _not_found(request, "Administrator Profile")
    return render(
        request,
        "administrator/profile.html",
        {"current_user": request.current_user, "profile": profile},
    )


@admin_required
def admin_profile_edit_view(request):
    service = AdminService()
    user_id = str(request.current_user["_id"])
    profile = service.get_admin_profile(user_id)
    if not profile:
        return _not_found(request, "Administrator Profile")

    form_data = {
        "full_name": profile.get("full_name", ""),
        "mobile": profile.get("mobile", ""),
    }
    if request.method == "POST":
        form_data = {
            "full_name": request.POST.get("full_name", "").strip(),
            "mobile": request.POST.get("mobile", "").strip(),
        }
        try:
            service.update_admin_profile(user_id, form_data)
            request.session["user_name"] = form_data["full_name"]
            messages.success(request, "Profile updated successfully.")
            return redirect("administrator:profile")
        except (ValueError, PermissionError) as exc:
            messages.error(request, str(exc))
        except PyMongoError:
            logger.exception("MongoDB error updating admin profile")
            messages.error(request, "Unable to update profile right now.")

    return render(
        request,
        "administrator/profile_edit.html",
        {"current_user": request.current_user, "profile": profile, "form_data": form_data},
    )
