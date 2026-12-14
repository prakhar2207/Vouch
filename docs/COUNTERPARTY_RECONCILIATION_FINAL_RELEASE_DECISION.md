# Counterparty Reconciliation — Final Release Decision

## Decision: **CONDITIONAL GO — OWNER INFRASTRUCTURE ACTION REQUIRED**

### Certified Implementation
- **Code & Storage Abstraction:** Durable private storage (`S3_PRIVATE` and `PERSISTENT_DISK`) with fail-closed `STATEMENT_RECON_REQUIRE_DURABLE_STORAGE`, SHA-256 verification on upload & download, idempotent migration (`migrate_statement_files`), read-only repair scan (`repair_statement_storage`), and `storage-health/` endpoint are implemented and tested.
- **PostgreSQL 18 CI (`486988ed9af86cde4fd350abce6e6a122f9db1be`):** [`Counterparty Statement Reconciliation & Concurrency (PG18)`](https://github.com/prakhar2207/Vouch/actions/runs/49271239039/job/151589741938) — **PASS (`conclusion: success`)**.

### Remaining Owner Infrastructure Action Before Production GA
1. Provision a private S3/R2 bucket (recommended) or Render Persistent Disk in the target release environment.
2. Configure `STATEMENT_RECON_STORAGE_BACKEND=s3`, `STATEMENT_RECON_S3_BUCKET`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_S3_REGION_NAME` (and `STATEMENT_RECON_REQUIRE_DURABLE_STORAGE=True`).
3. Run a live upload + download smoke test and `python manage.py migrate_statement_files` if any pre-existing ephemeral statements exist.
