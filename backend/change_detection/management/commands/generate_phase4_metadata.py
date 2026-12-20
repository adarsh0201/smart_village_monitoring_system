"""
Explicit management command to generate and validate `backend/change_detection/data/phase4_metadata.json`.

Canonical sources remain under `docs/phase4_verification/`.
"""

from pathlib import Path
from django.core.management.base import BaseCommand, CommandError

from change_detection.services.metadata_builder import (
    MetadataValidationError,
    get_default_docs_dir,
    get_default_output_path,
    write_phase4_metadata_artifact,
)


class Command(BaseCommand):
    help = "Generate and validate backend/change_detection/data/phase4_metadata.json from Phase 4 audit deliverables."

    def add_arguments(self, parser):
        parser.add_argument(
            "--docs-dir",
            type=str,
            default=str(get_default_docs_dir()),
            help="Path to docs/phase4_verification directory.",
        )
        parser.add_argument(
            "--output",
            type=str,
            default=str(get_default_output_path()),
            help="Output path for generated phase4_metadata.json.",
        )

    def handle(self, *args, **options):
        docs_dir = Path(options["docs_dir"])
        output_path = Path(options["output"])
        try:
            payload = write_phase4_metadata_artifact(docs_dir=docs_dir, output_path=output_path)
        except MetadataValidationError as exc:
            raise CommandError(f"Phase 4 metadata validation failed: {exc}") from exc

        counts = payload["record_counts"]
        self.stdout.write(
            self.style.SUCCESS(
                f"Generated {output_path} (schema={payload['schema_version']}, "
                f"villages={counts['total_villages']}, "
                f"credible={counts['credible_pattern']}, conditional={counts['conditional_pattern']}, "
                f"inspected={counts['agree_visually_inspected']}, "
                f"not_inspected={counts['agree_not_visually_inspected']}, "
                f"unreviewed={counts['unreviewed']})"
            )
        )
