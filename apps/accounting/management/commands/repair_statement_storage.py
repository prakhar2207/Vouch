import os
from collections import Counter
from django.conf import settings
from django.core.management.base import BaseCommand

from apps.accounting.services.statement_storage_service import (
    StatementStorageCorruptionError,
    StatementStorageNotFoundError,
    StatementStorageService,
    StatementStorageUnavailableError,
)
from apps.accounting.statement_recon_models import StatementImportBatch


class Command(BaseCommand):
    help = "Read-only diagnostic scan for statement reconciliation storage integrity (never auto-deletes)."

    def handle(self, *args, **options):
        batches = list(StatementImportBatch.objects.exclude(file_type="MANUAL"))
        missing = []
        checksum_mismatch = []
        incomplete_migration = []
        known_disk_paths = set()
        hash_counts = Counter()

        for b in batches:
            key = b.storage_key or b.storage_path
            if b.file_hash:
                hash_counts[(str(b.company_id), b.file_hash)] += 1
            if b.storage_backend == StatementStorageService.BACKEND_LOCAL:
                incomplete_migration.append(str(b.id))
            try:
                StatementStorageService.read_and_verify_statement_bytes(b, update_status=False)
            except StatementStorageNotFoundError:
                missing.append(str(b.id))
            except StatementStorageCorruptionError:
                checksum_mismatch.append(str(b.id))
            except StatementStorageUnavailableError:
                pass

            if key and b.storage_backend in (StatementStorageService.BACKEND_LOCAL, StatementStorageService.BACKEND_DISK):
                root = settings.STATEMENT_RECON_STORAGE_ROOT if b.storage_backend == StatementStorageService.BACKEND_DISK else settings.MEDIA_ROOT
                if root:
                    known_disk_paths.add(os.path.abspath(os.path.join(root, key)))

        orphan_files = []
        for root_dir in filter(None, [getattr(settings, "STATEMENT_RECON_STORAGE_ROOT", ""), os.path.join(settings.MEDIA_ROOT, "statement_reconciliations")]):
            if os.path.isdir(root_dir):
                for dirpath, _, filenames in os.walk(root_dir):
                    for fn in filenames:
                        fp = os.path.abspath(os.path.join(dirpath, fn))
                        if fp not in known_disk_paths:
                            orphan_files.append(fp)

        dup_hashes = {f"{cid}:{h[:12]}": cnt for (cid, h), cnt in hash_counts.items() if cnt > 1}
        self.stdout.write(
            f"STORAGE_REPAIR_SCAN total={len(batches)} missing={len(missing)} "
            f"checksum_mismatch={len(checksum_mismatch)} pending_migration={len(incomplete_migration)} "
            f"orphan_files={len(orphan_files)} duplicate_hashes={len(dup_hashes)}"
        )
