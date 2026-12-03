"""Database service, validation, and authentication logic for the MongoDB `users` collection."""

import re
from typing import Any, Optional

from bson import ObjectId
from django.contrib.auth.hashers import check_password, make_password
from pymongo.errors import DuplicateKeyError

from config.database import COLLECTION_USERS
from utils.db_service import BaseCollectionService
from utils.validators import normalize_email, require_fields, validate_enum

USER_ROLES = ("farmer", "officer", "admin")
STAFF_ROLES = ("officer", "admin")
_MOBILE_RE = re.compile(r"^\d{10}$")
_HAS_LETTER_RE = re.compile(r"[A-Za-z]")
_HAS_DIGIT_RE = re.compile(r"\d")


class AuthenticationError(ValueError):
    """Raised when login credentials are invalid."""


class InactiveAccountError(AuthenticationError):
    """Raised when an inactive user attempts to log in."""


def validate_password_policy(
    password: str, confirm_password: Optional[str] = None
) -> str:
    """Enforce minimum password strength and optional confirmation match."""
    if not isinstance(password, str) or len(password) < 8:
        raise ValueError("Password must be at least 8 characters long.")
    if not _HAS_LETTER_RE.search(password) or not _HAS_DIGIT_RE.search(password):
        raise ValueError("Password must contain at least one letter and one number.")
    if confirm_password is not None and password != confirm_password:
        raise ValueError("Password and confirm password do not match.")
    return password


def validate_mobile_number(mobile: str) -> str:
    """Normalize and validate a 10-digit mobile number."""
    if not isinstance(mobile, str):
        raise ValueError("Mobile number must be a string.")
    cleaned = re.sub(r"[\s\-]+", "", mobile.strip())
    if cleaned.startswith("+91") and len(cleaned) == 13:
        cleaned = cleaned[3:]
    if not _MOBILE_RE.match(cleaned):
        raise ValueError("Mobile number must be a valid 10-digit number.")
    return cleaned


def sanitize_user(user: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of a user document without sensitive credential fields."""
    return {k: v for k, v in user.items() if k != "password_hash"}


class UserService(BaseCollectionService):
    """Data-access and authentication helpers for the `users` collection."""

    collection_name = COLLECTION_USERS

    @staticmethod
    def validate_payload(data: dict[str, Any]) -> dict[str, Any]:
        require_fields(data, ("full_name", "email", "password_hash", "role"))
        return {
            "full_name": str(data["full_name"]).strip(),
            "email": normalize_email(data["email"]),
            "password_hash": str(data["password_hash"]),
            "role": validate_enum(data["role"], USER_ROLES, "role"),
            "is_active": bool(data.get("is_active", True)),
        }

    def find_by_email(self, email: str) -> Optional[dict[str, Any]]:
        """Normalize email and return matching user document or None."""
        try:
            normalized = normalize_email(email)
        except ValueError:
            return None
        return self.collection.find_one({"email": normalized})

    def _create_user_record(
        self,
        full_name: str,
        email: str,
        password: str,
        confirm_password: Optional[str],
        role: str,
    ) -> ObjectId:
        """Validate, hash password, check duplicate email, and insert user document."""
        require_fields({"full_name": full_name, "email": email, "password": password}, ("full_name", "email", "password"))
        normalized_email = normalize_email(email)
        validate_password_policy(password, confirm_password)
        validated_role = validate_enum(role, USER_ROLES, "role")

        if self.collection.find_one({"email": normalized_email}):
            raise ValueError("An account with this email already exists.")

        user_doc = self.validate_payload(
            {
                "full_name": full_name,
                "email": normalized_email,
                "password_hash": make_password(password),
                "role": validated_role,
                "is_active": True,
            }
        )
        try:
            return self.insert_one(user_doc)
        except DuplicateKeyError as exc:
            raise ValueError("An account with this email already exists.") from exc

    def register_farmer(self, data: dict[str, Any]) -> tuple[ObjectId, ObjectId]:
        """
        Register a new farmer account and linked profile in MongoDB.
        Always forces role='farmer' regardless of any input role field.
        """
        from farmers.services import FarmerService

        require_fields(
            data,
            (
                "full_name",
                "email",
                "password",
                "confirm_password",
                "mobile",
                "village",
                "district",
                "state",
                "land_area",
                "land_unit",
            ),
        )
        mobile = validate_mobile_number(str(data["mobile"]))
        land_unit = str(data["land_unit"]).strip().lower()
        try:
            land_area = float(data["land_area"])
        except (TypeError, ValueError) as exc:
            raise ValueError("Total land area must be a valid number.") from exc

        # Pre-validate farmer payload before inserting user
        FarmerService.validate_payload(
            {
                "user_id": ObjectId(),
                "mobile": mobile,
                "village": data["village"],
                "district": data["district"],
                "state": data["state"],
                "land_area": land_area,
                "land_unit": land_unit,
            }
        )

        user_id = self._create_user_record(
            full_name=str(data["full_name"]),
            email=str(data["email"]),
            password=str(data["password"]),
            confirm_password=str(data["confirm_password"]),
            role="farmer",
        )

        farmer_doc = FarmerService.validate_payload(
            {
                "user_id": user_id,
                "mobile": mobile,
                "village": data["village"],
                "district": data["district"],
                "state": data["state"],
                "land_area": land_area,
                "land_unit": land_unit,
            }
        )
        try:
            farmer_id = FarmerService().insert_one(farmer_doc)
        except Exception:
            self.delete_by_id(user_id)
            raise

        return user_id, farmer_id

    def authenticate(self, email: str, password: str) -> dict[str, Any]:
        """Verify email and password against MongoDB and return sanitized user dict."""
        if not email or not password or not isinstance(email, str) or not isinstance(password, str):
            raise AuthenticationError("Invalid email or password.")

        user = self.find_by_email(email)
        if not user or not check_password(password, user.get("password_hash", "")):
            raise AuthenticationError("Invalid email or password.")

        if not user.get("is_active", True):
            raise InactiveAccountError(
                "Your account is inactive. Please contact an administrator."
            )

        return sanitize_user(user)

    def create_admin_account(
        self,
        full_name: str,
        email: str,
        password: str,
        confirm_password: Optional[str] = None,
    ) -> ObjectId:
        """Create an administrator account (for CLI bootstrap or authorized admin)."""
        return self._create_user_record(
            full_name=full_name,
            email=email,
            password=password,
            confirm_password=confirm_password,
            role="admin",
        )

    def create_staff_account(
        self,
        creator_user_id: str | ObjectId,
        full_name: str,
        email: str,
        password: str,
        confirm_password: Optional[str] = None,
        role: str = "officer",
    ) -> ObjectId:
        """Create an officer or admin account; requires an active admin creator."""
        creator = self.find_by_id(creator_user_id)
        if not creator or not creator.get("is_active", True) or creator.get("role") != "admin":
            raise PermissionError("Only an active administrator can create staff accounts.")

        validated_role = validate_enum(role, STAFF_ROLES, "role")
        return self._create_user_record(
            full_name=full_name,
            email=email,
            password=password,
            confirm_password=confirm_password,
            role=validated_role,
        )

    def get_officer_profile(self, user_id: str | ObjectId) -> Optional[dict[str, Any]]:
        """Return sanitized officer profile from `users`, or None if missing/not officer."""
        user = self.find_by_id(user_id)
        if not user or user.get("role") != "officer":
            return None
        profile = sanitize_user(user)
        profile.setdefault("mobile", "")
        return profile

    def update_officer_profile(
        self, user_id: str | ObjectId, data: dict[str, Any]
    ) -> int:
        """Update permitted officer profile fields (`full_name`, `mobile`) only."""
        user = self.find_by_id(user_id)
        if not user or user.get("role") != "officer":
            raise PermissionError("Officer profile not found.")

        require_fields(data, ("full_name",))
        full_name = str(data["full_name"]).strip()
        raw_mobile = str(data.get("mobile") or "").strip()
        mobile = validate_mobile_number(raw_mobile) if raw_mobile else ""

        return self.update_by_id(
            user_id,
            {"full_name": full_name, "mobile": mobile},
        )
