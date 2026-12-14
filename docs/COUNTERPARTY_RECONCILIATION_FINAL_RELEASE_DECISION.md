# Counterparty Reconciliation — Final Release Decision

## Decision: **CONDITIONAL GO — OWNER CONFIGURATION REQUIRED**

### Certified Implementation (Phases 1.1 – 1.3.3)
- **Accounting, Matching & Concurrency:** Double-entry invariants, `select_for_update()` locking, over-allocation guards, finalized-reconciliation guards, and duplicate draft-voucher protections are implemented and verified.
- **Durable Private Storage (`StatementStorageService`):** `S3_PRIVATE` and `PERSISTENT_DISK` backends with fail-closed `STATEMENT_RECON_REQUIRE_DURABLE_STORAGE`, `botocore` `s3v4` + bounded timeouts (`connect_timeout=10`, `read_timeout=30`) + `standard` retries, configurable `STATEMENT_RECON_S3_SSE` and `STATEMENT_RECON_S3_ADDRESSING_STYLE`, malformed-endpoint `ValueError` handling, SHA-256 verification on upload & download, idempotent `migrate_statement_files`, read-only `repair_statement_storage`, and `storage-health/` endpoint.
- **Automated Tests:** Local statement storage & reconciliation suite (`tests_statement_storage` + `tests_statement_reconciliation`) passed **13/13** (`EXIT=0`). Live provider suite (`tests_statement_storage_live.py`) is implemented and gated by `RUN_LIVE_S3_STORAGE_TESTS=1`.

### Blocked External Dependency
- **Live Non-Production S3/R2 Integration:** **BLOCKED** — no `STATEMENT_RECON_*` or `AWS_*` bucket/credentials are configured locally, in `.env`, or in GitHub Actions secrets.

### Required Owner Actions Before Production GA / Merge
1. Provision a private AWS S3 or Cloudflare R2 bucket (public access blocked, versioning enabled) and least-privilege credentials.
2. Execute the live non-production integration test:
   `RUN_LIVE_S3_STORAGE_TESTS=1 python manage.py test apps.accounting.tests_statement_storage_live -v 2`
3. Configure identical `STATEMENT_RECON_*` and `AWS_*` environment variables on both Render Web and Worker services with `STATEMENT_RECON_REQUIRE_DURABLE_STORAGE=True`.
4. Run `python manage.py repair_statement_storage` and `python manage.py migrate_statement_files` if any pre-existing ephemeral statement files exist.
