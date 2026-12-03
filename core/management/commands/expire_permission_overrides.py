"""Remove individual permission changes whose expiry date has passed.

Expired overrides stop affecting access the moment they lapse, even before
this command runs. The command tidies the stored rows, writes one audit entry
per expiry and sends the affected person a short notice. Run it from a daily
cron job or scheduled task.
"""

from django.core.management.base import BaseCommand
from django.utils import timezone

from core.permission_overrides import expire_overrides


class Command(BaseCommand):
    help = "Delete expired per-account permission overrides and notify the people affected."

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Count what would expire without deleting or notifying.",
        )

    def handle(self, *args, **options):
        now = timezone.now()
        if options["dry_run"]:
            from core.models import UserPermissionOverride

            count = UserPermissionOverride.all_objects.filter(
                expires_at__isnull=False, expires_at__lte=now
            ).count()
            self.stdout.write(
                f"{count} expired permission override"
                f"{'s' if count != 1 else ''} would be removed."
            )
            return
        count = expire_overrides(now=now)
        self.stdout.write(
            self.style.SUCCESS(
                f"Removed {count} expired permission override"
                f"{'s' if count != 1 else ''}."
            )
        )
