"""Management command to securely create an administrator account in MongoDB."""

import getpass

from django.core.management.base import BaseCommand, CommandError

from accounts.services import UserService


class Command(BaseCommand):
    help = "Securely create an administrator account in the MongoDB users collection."

    def add_arguments(self, parser) -> None:
        parser.add_argument("--full-name", dest="full_name", help="Administrator full name")
        parser.add_argument("--email", dest="email", help="Administrator email address")

    def handle(self, *args, **options) -> None:
        full_name = (options.get("full_name") or "").strip()
        if not full_name:
            full_name = input("Full name: ").strip()

        email = (options.get("email") or "").strip()
        if not email:
            email = input("Email address: ").strip()

        password = getpass.getpass("Password: ")
        confirm_password = getpass.getpass("Confirm password: ")

        try:
            user_id = UserService().create_admin_account(
                full_name=full_name,
                email=email,
                password=password,
                confirm_password=confirm_password,
            )
        except ValueError as exc:
            raise CommandError(str(exc)) from exc

        self.stdout.write(
            self.style.SUCCESS(
                f"Administrator account created successfully (user_id={user_id})."
            )
        )
