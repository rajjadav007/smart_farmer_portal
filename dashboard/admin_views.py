"""Administrator Dashboard and account management views (users, farmers, officers, profile)."""

import logging

from django.contrib import messages
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST
from pymongo.errors import PyMongoError

from accounts.decorators import admin_required
from accounts.services import USER_ROLES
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


def _handle_status_toggle(request, toggle_fn, entity_label: str, fallback_url: str):
    try:
        new_status = toggle_fn()
        label = "activated" if new_status else "deactivated"
        messages.success(request, f"{entity_label} {label} successfully.")
    except ValueError as exc:
        messages.error(request, str(exc))
    except PyMongoError:
        logger.exception("MongoDB error toggling %s status", entity_label)
        messages.error(request, "Unable to update account status right now.")
    return _safe_admin_redirect(request, fallback_url)


@admin_required
def admin_dashboard_view(request):
    """Main administrator dashboard with real MongoDB summary cards and recent items."""
    return render(
        request,
        "administrator/dashboard.html",
        {"current_user": request.current_user, **AdminService().get_dashboard_summary()},
    )


# ------------------------------------------------------------------
# User Management
# ------------------------------------------------------------------
@admin_required
def admin_user_list_view(request):
    search = request.GET.get("q", "").strip()
    role = request.GET.get("role", "").strip().lower()
    if role not in USER_ROLES:
        role = ""
    paged = AdminService().list_users(
        search=search or None, role=role or None, page=request.GET.get("page", "1")
    )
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
    return render(request, "administrator/users/detail.html", {"current_user": request.current_user, **detail})


@admin_required
def admin_user_edit_view(request, user_id: str):
    service = AdminService()
    detail = service.get_user_detail(user_id)
    if not detail:
        return _not_found(request, "User")

    user = detail["user"]
    form_data = {"full_name": user.get("full_name", ""), "mobile": user.get("mobile", "")}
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
    return _handle_status_toggle(
        request, lambda: AdminService().toggle_user_status(user_id), "User account", "administrator:user_list"
    )


# ------------------------------------------------------------------
# Farmer Management
# ------------------------------------------------------------------
@admin_required
def admin_farmer_list_view(request):
    search = request.GET.get("q", "").strip()
    paged = AdminService().list_farmers(search=search or None, page=request.GET.get("page", "1"))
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
    return render(request, "administrator/farmers/detail.html", {"current_user": request.current_user, **detail})


@admin_required
@require_POST
def admin_farmer_toggle_status_view(request, farmer_id: str):
    return _handle_status_toggle(
        request,
        lambda: AdminService().toggle_farmer_status(farmer_id),
        "Farmer account",
        "administrator:farmer_list",
    )


# ------------------------------------------------------------------
# Agricultural Officer Management
# ------------------------------------------------------------------
@admin_required
def admin_officer_list_view(request):
    search = request.GET.get("q", "").strip()
    paged = AdminService().list_officers(search=search or None, page=request.GET.get("page", "1"))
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
            officer_id = AdminService().create_officer(str(request.current_user["_id"]), payload)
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
    return render(request, "administrator/officers/detail.html", {"current_user": request.current_user, **detail})


@admin_required
def admin_officer_edit_view(request, officer_id: str):
    service = AdminService()
    detail = service.get_officer_detail(officer_id)
    if not detail:
        return _not_found(request, "Agricultural Officer")

    officer = detail["officer"]
    form_data = {"full_name": officer.get("full_name", ""), "mobile": officer.get("mobile", "")}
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
        {"current_user": request.current_user, "officer": officer, "form_data": form_data, "is_edit": True},
    )


@admin_required
@require_POST
def admin_officer_toggle_status_view(request, officer_id: str):
    return _handle_status_toggle(
        request,
        lambda: AdminService().toggle_officer_status(officer_id),
        "Officer account",
        "administrator:officer_list",
    )


# ------------------------------------------------------------------
# Administrator Profile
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

    form_data = {"full_name": profile.get("full_name", ""), "mobile": profile.get("mobile", "")}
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
