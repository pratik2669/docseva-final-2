"""Delete access logs older than the retention window.

DPDP section 8(7) requires erasure once the purpose is served; CERT-In requires
at least 180 days of log retention. Retention is the overlap of the two, and it
is enforced by a scheduled job rather than by good intentions.
"""

from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils import timezone

from emergency.models import AccessLog, ScanEvent


class Command(BaseCommand):
    help = "Purge card access logs older than ACCESS_LOG_RETENTION_DAYS."

    def add_arguments(self, parser):
        parser.add_argument(
            "--days",
            type=int,
            default=None,
            help="Override the retention window (default: settings value).",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Report what would be deleted without deleting it.",
        )

    def handle(self, *args, **options):
        days = options["days"] or settings.ACCESS_LOG_RETENTION_DAYS
        cutoff = timezone.now() - timedelta(days=days)

        stale_access = AccessLog.objects.filter(happened_at__lt=cutoff)
        stale_scans = ScanEvent.objects.filter(scanned_at__lt=cutoff)

        if options["dry_run"]:
            self.stdout.write(
                f"Would delete {stale_access.count()} access log(s) and "
                f"{stale_scans.count()} scan event(s) older than {cutoff:%Y-%m-%d}."
            )
            return

        access_deleted = stale_access.delete()[0]
        scan_deleted = stale_scans.delete()[0]
        self.stdout.write(
            self.style.SUCCESS(
                f"Deleted {access_deleted} access log(s) and {scan_deleted} scan "
                f"event(s) older than {cutoff:%Y-%m-%d} ({days} day window)."
            )
        )
