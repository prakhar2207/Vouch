# Counterparty Reconciliation — File Migration & Cutover Plan

**Phase:** 1.3.3

---

## 1. Existing Tooling Audit

| Command | Purpose | Verified Behavior |
|---|---|---|
| `python manage.py migrate_statement_files` | Idempotent migration from `LOCAL_EPHEMERAL` / `PERSISTENT_DISK` to active durable backend (`S3_PRIVATE`) | **Verified in unit tests:** supports `--dry-run`, `--batch-id`, `--reconciliation-id`; verifies source SHA-256 before upload, verifies destination SHA-256 after upload, skips already-migrated matching objects, preserves original source files, and rolls back DB updates if storage fails. |
| `python manage.py repair_statement_storage` | Read-only inventory & integrity scan | **Verified in unit tests:** reports missing files, SHA-256 mismatches, and pending migrations without deleting any files or DB records. |

---

## 2. Safe Production Cutover Sequence (Owner-Executed)

1. Provision private S3/R2 bucket with public access blocked and versioning enabled.
2. Configure `STATEMENT_RECON_*` and `AWS_*` env vars on Web and Worker services (keep `STATEMENT_RECON_REQUIRE_DURABLE_STORAGE=True` once verified).
3. Run inventory scan: `python manage.py repair_statement_storage`.
4. Run dry-run migration: `python manage.py migrate_statement_files --dry-run`.
5. Execute migration: `python manage.py migrate_statement_files`.
6. Re-run `python manage.py repair_statement_storage` and `GET /api/v1/accounting/statement-reconciliations/storage-health/` to confirm `0` missing files and `0` checksum mismatches.
7. Test authorized download of a migrated batch from the UI/API.
8. **Preserve original files** until a post-cutover backup and verification window is signed off by the owner.
