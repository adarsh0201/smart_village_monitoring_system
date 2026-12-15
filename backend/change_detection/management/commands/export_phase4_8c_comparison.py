"""
Generate Phase 4.8C cross-village comparison and regional aggregation deliverables.

Usage (from backend/):
    python manage.py export_phase4_8c_comparison
"""

import json
import time
from django.core.management.base import BaseCommand

from change_detection.services.cross_village_comparison import generate_cross_village_comparison


class Command(BaseCommand):
    help = "Export read-only Phase 4.8C cross-village and regional comparison reports."

    def handle(self, *args, **options):
        t0 = time.perf_counter()
        result = generate_cross_village_comparison()
        elapsed = round(time.perf_counter() - t0, 3)
        summary = {
            "elapsed_sec": elapsed,
            "output_dir": result["output_dir"],
            "files": result["files"],
            "village_count": result["village_count"],
            "s1_included_count": result["s1_included_count"],
        }
        self.stdout.write(json.dumps(summary, indent=2))
