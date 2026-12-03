"""Django management command to idempotently initialize MongoDB collections and indexes."""

from django.core.management.base import BaseCommand, CommandError

from config.database import check_mongodb_health, init_collections_and_indexes


class Command(BaseCommand):
    help = "Initialize required MongoDB collections and indexes safely."

    def handle(self, *args, **options) -> None:
        healthy, message = check_mongodb_health()
        if not healthy:
            raise CommandError(
                f"{message}\n"
                "Ensure MongoDB is installed and running on MONGODB_URI "
                "(e.g., `net start MongoDB` on Windows or `mongod`)."
            )

        summary = init_collections_and_indexes()
        self.stdout.write(
            self.style.SUCCESS(f"MongoDB initialized for database: {summary['database']}")
        )
        created = summary["created_collections"]
        self.stdout.write(
            f"New collections created: {', '.join(created) if created else 'none (already exist)'}"
        )
        for col, idxs in summary["indexes"].items():
            self.stdout.write(f"  - {col}: {', '.join(idxs)}")
