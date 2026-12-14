# Counterparty Reconciliation — Durable Storage Implementation

- **Settings (`config/settings.py`):**
  - `STATEMENT_RECON_STORAGE_BACKEND` (`s3` | `disk` | `local`)
  - `STATEMENT_RECON_S3_BUCKET` (defaults to `AWS_STORAGE_BUCKET_NAME`)
  - `STATEMENT_RECON_S3_ENDPOINT_URL` (optional R2/S3-compatible endpoint)
  - `STATEMENT_RECON_S3_PREFIX` (default `private/statement_reconciliations`)
  - `STATEMENT_RECON_STORAGE_ROOT` (persistent disk mount path)
  - `STATEMENT_RECON_REQUIRE_DURABLE_STORAGE` (default `True` when `ENVIRONMENT == 'production'` and not testing)
- **Model (`StatementImportBatch`, migration `0047`):**
  - `content_type`, `storage_backend`, `storage_key`, `file_availability`, `migrated_from_backend`, `migrated_at`, `last_verified_at`.
- **Service (`StatementStorageService`):**
  - `assert_durable_ready()` (fail-closed in production)
  - `save_statement_bytes()` (SHA-256 destination verification + orphan cleanup on DB failure)
  - `read_and_verify_statement_bytes()` (path-traversal guard + SHA-256 verification on download)
  - `check_storage_health()` + `GET /api/v1/accounting/statement-reconciliations/storage-health/`
