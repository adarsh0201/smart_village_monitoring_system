"""
Generate Phase 4.8D scientific interpretation and environmental change report deliverables.

Usage (from backend/):
    python manage.py export_phase4_8d_environmental_report
"""

import json
import time
from django.core.management.base import BaseCommand

from change_detection.services.environmental_change_report import generate_phase4_8d_environmental_report


class Command(BaseCommand):
    help = "Export Phase 4.8D environmental change interpretation report and summaries."

    def handle(self, *args, **options):
        t0 = time.perf_counter()
        result = generate_phase4_8d_environmental_report()
        result["elapsed_sec"] = round(time.perf_counter() - t0, 3)
        self.stdout.write(json.dumps(result, indent=2))
