"""
Management command to audit, dry-run, apply, or roll back registry_status reconciliation
for villages lacking complete official identity/boundary provenance.

Safety default: executes in --dry-run (read-only) mode unless --apply is explicitly passed.
"""

import json
import os
from django.core.management.base import BaseCommand, CommandError
from django.db import connection
from villages.services.registry import reconcile_registry_statuses, rollback_registry_statuses


class Command(BaseCommand):
    help = "Audit and reconcile legacy Village.registry_status values (dry-run by default)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--apply",
            action="store_true",
            help="Persist status updates inside a transaction. Without --apply, runs in read-only dry-run mode.",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Explicit read-only dry-run mode (default if --apply is not supplied).",
        )
        parser.add_argument(
            "--mode",
            choices=["auto", "unverified", "pending_review"],
            default="auto",
            help="Target status rule for 'verified' rows missing full provenance (default: auto).",
        )
        parser.add_argument(
            "--backup-file",
            default=None,
            help="Optional JSON path to write before/after audit & rollback backup records.",
        )
        parser.add_argument(
            "--rollback",
            default=None,
            help="Path to a backup JSON file produced earlier to restore previous registry_status values.",
        )
        parser.add_argument(
            "--confirm-db",
            default=None,
            help="Optional safety check requiring configured DB_NAME to equal the supplied value before running.",
        )

    def handle(self, *args, **options):
        configured_name = connection.settings_dict.get("NAME") or ""
        if options["confirm_db"] and configured_name != options["confirm_db"]:
            raise CommandError(
                f"Configured database '{configured_name}' does not match --confirm-db '{options['confirm_db']}'."
            )

        apply_changes = bool(options["apply"]) and not bool(options["dry_run"])
        dry_run = not apply_changes

        if options["rollback"]:
            rollback_path = options["rollback"]
            if not os.path.isfile(rollback_path):
                raise CommandError(f"Backup file not found: {rollback_path}")
            with open(rollback_path, "r", encoding="utf-8") as fh:
                payload = json.load(fh)
            res = rollback_registry_statuses(payload, dry_run=dry_run)
            self.stdout.write(json.dumps(res, indent=2))
            return

        # Pre-write backup before applying DB changes when --backup-file is given.
        if options["backup_file"]:
            pre_snapshot = reconcile_registry_statuses(
                dry_run=True,
                missing_provenance_mode=options["mode"],
            )
            out_dir = os.path.dirname(os.path.abspath(options["backup_file"]))
            if out_dir:
                os.makedirs(out_dir, exist_ok=True)
            with open(options["backup_file"], "w", encoding="utf-8") as fh:
                json.dump(pre_snapshot, fh, indent=2)

            if dry_run:
                self.stdout.write(json.dumps(pre_snapshot, indent=2))
                return

        result = reconcile_registry_statuses(
            dry_run=dry_run,
            missing_provenance_mode=options["mode"],
        )
        self.stdout.write(json.dumps(result, indent=2))
