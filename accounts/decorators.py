"""Custom authentication and role-based access control decorators."""

from functools import wraps
from typing import Callable

from django.contrib import messages
from django.shortcuts import redirect, render

from accounts.services import UserService, sanitize_user
from utils.validators import is_valid_object_id


def _resolve_authenticated_user(request):
    """
    Validate session user_id against MongoDB and return sanitized user dict.
    Returns None if unauthenticated, invalid ObjectId, missing, or inactive.
    """
    user_id = request.session.get("user_id")
    if not user_id or not is_valid_object_id(user_id):
        return None

    user = UserService().find_by_id(user_id)
    if not user or not user.get("is_active", True):
        return None

    return sanitize_user(user)


def login_required(view_func: Callable) -> Callable:
    """Require an active authenticated user in MongoDB; redirect to login otherwise."""

    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        user = _resolve_authenticated_user(request)
        if user is None:
            if request.session.session_key or request.session.keys():
                request.session.flush()
            messages.warning(request, "Please log in to continue.")
            return redirect("accounts:login")
        request.current_user = user
        return view_func(request, *args, **kwargs)

    return _wrapped


def role_required(*allowed_roles: str) -> Callable:
    """Factory for role-based access control decorators verified against MongoDB."""

    def decorator(view_func: Callable) -> Callable:
        @wraps(view_func)
        @login_required
        def _wrapped(request, *args, **kwargs):
            if request.current_user.get("role") not in allowed_roles:
                return render(
                    request,
                    "accounts/403.html",
                    {"current_user": request.current_user},
                    status=403,
                )
            return view_func(request, *args, **kwargs)

        return _wrapped

    return decorator


farmer_required = role_required("farmer")
officer_required = role_required("officer")
admin_required = role_required("admin")
