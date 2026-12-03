"""Authentication views for registration, login, logout, and admin staff creation."""

import logging

from django.contrib import messages
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST
from pymongo.errors import PyMongoError

from accounts.decorators import _resolve_authenticated_user, admin_required, officer_required
from accounts.services import AuthenticationError, UserService

logger = logging.getLogger(__name__)

ROLE_DASHBOARD_MAP = {
    "farmer": "dashboard:farmer_dashboard",
    "officer": "dashboard:officer_dashboard",
    "admin": "dashboard:admin_dashboard",
}


def _redirect_to_role_dashboard(role: str):
    return redirect(ROLE_DASHBOARD_MAP.get(role, "accounts:login"))


def register_view(request):
    """Public farmer registration view (always assigns role='farmer')."""
    existing_user = _resolve_authenticated_user(request)
    if existing_user:
        return _redirect_to_role_dashboard(existing_user["role"])

    form_data: dict[str, str] = {}
    if request.method == "POST":
        form_data = {
            "full_name": request.POST.get("full_name", "").strip(),
            "email": request.POST.get("email", "").strip(),
            "mobile": request.POST.get("mobile", "").strip(),
            "village": request.POST.get("village", "").strip(),
            "district": request.POST.get("district", "").strip(),
            "state": request.POST.get("state", "").strip(),
            "land_area": request.POST.get("land_area", "").strip(),
            "land_unit": request.POST.get("land_unit", "").strip().lower(),
        }
        payload = {
            **form_data,
            "password": request.POST.get("password", ""),
            "confirm_password": request.POST.get("confirm_password", ""),
        }
        try:
            UserService().register_farmer(payload)
            messages.success(
                request, "Registration successful. Please log in to continue."
            )
            return redirect("accounts:login")
        except ValueError as exc:
            messages.error(request, str(exc))
        except PyMongoError:
            logger.exception("MongoDB error during farmer registration")
            messages.error(
                request, "Unable to complete registration right now. Please try again."
            )

    return render(request, "accounts/register.html", {"form_data": form_data})


def login_view(request):
    """Authenticate user against MongoDB and redirect to role-specific dashboard."""
    existing_user = _resolve_authenticated_user(request)
    if existing_user:
        return _redirect_to_role_dashboard(existing_user["role"])

    email_value = ""
    if request.method == "POST":
        email_value = request.POST.get("email", "").strip()
        password = request.POST.get("password", "")
        try:
            user = UserService().authenticate(email_value, password)
        except AuthenticationError as exc:
            messages.error(request, str(exc))
        except PyMongoError:
            logger.exception("MongoDB error during login")
            messages.error(request, "Authentication service is temporarily unavailable.")
        else:
            request.session.cycle_key()
            request.session["user_id"] = str(user["_id"])
            request.session["user_role"] = user["role"]
            request.session["user_name"] = user["full_name"]
            return _redirect_to_role_dashboard(user["role"])

    return render(request, "accounts/login.html", {"email": email_value})


@require_POST
def logout_view(request):
    """Clear session via CSRF-protected POST and redirect to login."""
    request.session.flush()
    messages.info(request, "You have been logged out.")
    return redirect("accounts:login")


@admin_required
def create_officer_view(request):
    """Allow an authenticated administrator to create an Agricultural Officer account."""
    form_data: dict[str, str] = {}
    if request.method == "POST":
        form_data = {
            "full_name": request.POST.get("full_name", "").strip(),
            "email": request.POST.get("email", "").strip(),
            "role": request.POST.get("role", "officer").strip().lower(),
        }
        try:
            UserService().create_staff_account(
                creator_user_id=request.current_user["_id"],
                full_name=form_data["full_name"],
                email=form_data["email"],
                password=request.POST.get("password", ""),
                confirm_password=request.POST.get("confirm_password", ""),
                role=form_data["role"],
            )
            messages.success(
                request,
                f"{form_data['role'].title()} account created for {form_data['email']}.",
            )
            return redirect("dashboard:admin_dashboard")
        except (ValueError, PermissionError) as exc:
            messages.error(request, str(exc))
        except PyMongoError:
            logger.exception("MongoDB error during staff account creation")
            messages.error(request, "Unable to create account right now.")

    return render(request, "accounts/create_officer.html", {"form_data": form_data})


@officer_required
def officer_profile_view(request):
    """Display the logged-in Agricultural Officer's own profile."""
    profile = UserService().get_officer_profile(request.current_user["_id"])
    return render(
        request,
        "officer/profile.html",
        {"current_user": request.current_user, "profile": profile},
    )


@officer_required
def officer_profile_edit_view(request):
    """Allow the logged-in officer to edit permitted fields (`full_name`, `mobile`) only."""
    user_id = request.current_user["_id"]
    service = UserService()
    profile = service.get_officer_profile(user_id)

    if request.method == "POST":
        form_data = {
            "full_name": request.POST.get("full_name", "").strip(),
            "mobile": request.POST.get("mobile", "").strip(),
        }
        try:
            service.update_officer_profile(user_id, form_data)
            request.session["user_name"] = form_data["full_name"]
            messages.success(request, "Profile updated successfully.")
            return redirect("officer:profile")
        except (ValueError, PermissionError) as exc:
            messages.error(request, str(exc))
            profile = {**profile, **form_data} if profile else form_data
        except PyMongoError:
            logger.exception("MongoDB error updating officer profile")
            messages.error(request, "Unable to update profile right now.")
            profile = {**profile, **form_data} if profile else form_data

    return render(
        request,
        "officer/profile_edit.html",
        {"current_user": request.current_user, "profile": profile},
    )
