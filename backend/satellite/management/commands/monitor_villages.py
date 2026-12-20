"""
Django Management Command: monitor_villages

Executes automated satellite monitoring (optical acquisition + LULC inference +
per-village status tracking) with batch limits and failure isolation.
"""

from django.core.management.base import BaseCommand
from satellite.services.monitoring import run_scheduled_monitoring


class Command(BaseCommand):
    help = "Run automated satellite monitoring and LULC inference for registered villages"

    def add_arguments(self, parser):
        parser.add_argument("--state", type=str, default=None, help="Filter by state (e.g. 'Rajasthan', 'Uttar Pradesh')")
        parser.add_argument("--limit", type=int, default=20, help="Maximum villages per batch (default: 20)")
        parser.add_argument("--skip-optical", action="store_true", help="Skip Sentinel-2 download if already acquired")
        parser.add_argument("--force", action="store_true", help="Force re-processing")

    def handle(self, *args, **options):
        res = run_scheduled_monitoring(
            state=options.get("state"),
            limit=options.get("limit", 20),
            acquire_optical=not options.get("skip_optical", False),
            run_prediction=True,
            force=options.get("force", False),
        )
        self.stdout.write(
            self.style.SUCCESS(
                f"Monitoring batch complete: {res['completed']}/{res['total']} succeeded, {res['failed']} failed."
            )
        )
