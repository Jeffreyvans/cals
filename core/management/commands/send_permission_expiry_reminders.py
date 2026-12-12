"""Remind people before temporary access lapses.

An extra role or individual permission can carry an expiry date. This command
looks ahead a few days and sends an in-app notice and an email, linking to the
person's own "My access" page. Run it from a daily scheduled task.

The rows themselves are left in place: they stop applying automatically at the
expiry moment. ``expire_permission_overrides`` tidies the stored rows later.
"""

from django.core.management.base import BaseCommand

from core.models import Institution
from core.permission_overrides import send_expiry_reminders


class Command(BaseCommand):
    help = "Let people know that a temporary role or permission ends soon."

    def add_arguments(self, parser):
        parser.add_argument(
            "--days",
            type=int,
            default=7,
            help="How many days ahead to look (default: 7).",
        )
        parser.add_argument(
            "--institution",
            default="",
            help="Only send reminders for this institution slug.",
        )

    def handle(self, *args, **options):
        days = max(1, options["days"])
        slug = (options.get("institution") or "").strip()
        institution = None
        if slug:
            institution = Institution.objects.filter(slug=slug).first()
            if institution is None:
                self.stderr.write(f"No institution with slug {slug!r}.")
                return
        count = send_expiry_reminders(institution=institution, days=days)
        self.stdout.write(
            self.style.SUCCESS(
                f"Sent {count} expiry reminder{'s' if count != 1 else ''}."
            )
        )
