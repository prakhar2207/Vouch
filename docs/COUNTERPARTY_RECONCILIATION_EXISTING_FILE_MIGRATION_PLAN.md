# Counterparty Reconciliation — Existing File Migration Plan

## 1. Tooling
- `python manage.py migrate_statement_files [--dry-run] [--verify-only] [--company-id ...] [--reconciliation-id ...] [--batch-id ...]`
- `python manage.py repair_statement_storage` (read-only diagnostic scan; never auto-deletes)

## 2. Migration Procedure
1. Provision durable target (`S3_PRIVATE` bucket or `PERSISTENT_DISK` mount) and set `STATEMENT_RECON_STORAGE_BACKEND`.
2. Run `python manage.py migrate_statement_files --dry-run` to inventory `LOCAL_EPHEMERAL` batches.
3. Run `python manage.py migrate_statement_files`:
   - Reads source, verifies SHA-256, uploads/copies to durable destination, verifies destination SHA-256, updates DB (`storage_backend`, `storage_key`, `file_availability='MIGRATED'`, `migrated_from_backend`, `migrated_at`), and verifies read-back.
   - **Original local files are preserved** and migration is safe to interrupt & resume.
4. Run `python manage.py migrate_statement_files --verify-only` and `python manage.py repair_statement_storage`.
5. Only after owner sign-off on verified report: `python manage.py migrate_statement_files --cleanup-originals --confirm-cleanup`.
