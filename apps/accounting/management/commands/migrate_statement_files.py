import hashlib
import logging
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.accounting.services.statement_storage_service import (
    StatementStorageError,
    StatementStorageNotFoundError,
    StatementStorageService,
)
from apps.accounting.statement_recon_models import StatementImportBatch

logger = logging.getLogger("apps.accounting.statement_storage")


class Command(BaseCommand):
    help = "Safely and idempotently migrate counterparty statement source files to durable storage."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Inventory and verify without writing or updating DB.")
        parser.add_argument("--verify-only", action="store_true", help="Verify destination checksums of migrated batches.")
        parser.add_argument("--batch-id", type=str, default=None)
        parser.add_argument("--reconciliation-id", type=str, default=None)
        parser.add_argument("--company-id", type=str, default=None)
        parser.add_argument("--cleanup-originals", action="store_true", help="Delete verified local originals after migration.")
        parser.add_argument("--confirm-cleanup", action="store_true", help="Required confirmation flag for --cleanup-originals.")

    def handle(self, *args, **options):
        dry_run = options["dry_run"]
        verify_only = options["verify_only"]
        cleanup = options["cleanup_originals"]
        confirm_cleanup = options["confirm_cleanup"]

        if cleanup and not confirm_cleanup:
            raise CommandError("Refusing cleanup without --confirm-cleanup.")

        target_backend, is_durable, cfg_err = StatementStorageService.resolve_backend_config()
        if cfg_err:
            raise CommandError(cfg_err)
        if not is_durable and not verify_only and not dry_run:
            raise CommandError(
                f"Target backend '{target_backend}' is not durable. Configure S3_PRIVATE or PERSISTENT_DISK before migrating."
            )

        qs = StatementImportBatch.objects.exclude(file_type="MANUAL").order_by("imported_at")
        if options["batch_id"]:
            qs = qs.filter(id=options["batch_id"])
        if options["reconciliation_id"]:
            qs = qs.filter(reconciliation_id=options["reconciliation_id"])
        if options["company_id"]:
            qs = qs.filter(company_id=options["company_id"])

        batches = list(qs)
        stats = {"total": len(batches), "migrated": 0, "skipped": 0, "verified": 0, "missing_source": 0, "failed": 0, "cleaned": 0}

        for batch in batches:
            src_key = batch.storage_key or batch.storage_path
            src_backend = batch.storage_backend or StatementStorageService.BACKEND_LOCAL
            if not src_key:
                stats["skipped"] += 1
                continue

            if verify_only:
                try:
                    StatementStorageService.read_and_verify_statement_bytes(batch, update_status=not dry_run)
                    stats["verified"] += 1
                except StatementStorageError as exc:
                    stats["failed"] += 1
                    self.stderr.write(f"[VERIFY FAIL] batch={batch.id}: {exc}")
                continue

            if cleanup:
                if batch.file_availability != "MIGRATED" or not batch.migrated_from_backend:
                    stats["skipped"] += 1
                    continue
                try:
                    StatementStorageService.read_and_verify_statement_bytes(batch, update_status=False)
                    if not dry_run:
                        old_key = StatementStorageService.build_object_key(
                            batch.migrated_from_backend, batch.company_id, batch.id, batch.original_filename
                        )
                        StatementStorageService.delete_object_best_effort(batch.migrated_from_backend, old_key)
                    stats["cleaned"] += 1
                except StatementStorageError as exc:
                    stats["failed"] += 1
                    self.stderr.write(f"[CLEANUP SKIPPED] batch={batch.id} destination failed verify: {exc}")
                continue

            # Already on target backend? Verify destination idempotently
            if src_backend == target_backend:
                try:
                    StatementStorageService.read_and_verify_statement_bytes(batch, update_status=not dry_run)
                    stats["skipped"] += 1
                    stats["verified"] += 1
                    continue
                except StatementStorageNotFoundError:
                    pass

            # Read source
            try:
                src_bytes = StatementStorageService.read_raw_bytes_from_location(src_backend, src_key)
            except StatementStorageNotFoundError:
                stats["missing_source"] += 1
                logger.warning("Migration source missing (batch_id=%s key=%s)", batch.id, src_key)
                if not dry_run:
                    batch.file_availability = "MISSING"
                    batch.save(update_fields=["file_availability"])
                continue
            except StatementStorageError as exc:
                stats["failed"] += 1
                self.stderr.write(f"[SOURCE ERROR] batch={batch.id}: {exc}")
                continue

            src_sha = hashlib.sha256(src_bytes).hexdigest()
            if batch.file_hash and src_sha != batch.file_hash:
                stats["failed"] += 1
                self.stderr.write(f"[SOURCE CHECKSUM MISMATCH] batch={batch.id}")
                continue

            if dry_run:
                stats["migrated"] += 1
                continue

            try:
                saved = StatementStorageService.save_statement_bytes(
                    company_id=batch.company_id,
                    batch_id=batch.id,
                    filename=batch.original_filename,
                    raw_bytes=src_bytes,
                    backend_override=target_backend,
                )
                with transaction.atomic():
                    locked = StatementImportBatch.objects.select_for_update().get(id=batch.id)
                    locked.migrated_from_backend = src_backend
                    locked.storage_backend = saved["storage_backend"]
                    locked.storage_key = saved["storage_key"]
                    locked.storage_path = saved["storage_path"]
                    locked.file_hash = saved["file_hash"]
                    locked.file_availability = "MIGRATED"
                    locked.migrated_at = timezone.now()
                    locked.last_verified_at = timezone.now()
                    locked.save(
                        update_fields=[
                            "migrated_from_backend", "storage_backend", "storage_key", "storage_path",
                            "file_hash", "file_availability", "migrated_at", "last_verified_at",
                        ]
                    )
                # Verify authorized read-back from destination
                StatementStorageService.read_and_verify_statement_bytes(locked, update_status=False)
                stats["migrated"] += 1
                stats["verified"] += 1
                logger.info("Statement file migrated (batch_id=%s from=%s to=%s)", batch.id, src_backend, target_backend)
            except Exception as exc:
                stats["failed"] += 1
                logger.error("Statement file migration failed (batch_id=%s): %s", batch.id, exc)
                self.stderr.write(f"[MIGRATION FAIL] batch={batch.id}: {exc}")

        self.stdout.write(f"MIGRATION_REPORT dry_run={dry_run} target={target_backend} stats={stats}")
