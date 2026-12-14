# Counterparty Reconciliation — Media Storage Certification

## 1. Current Storage Architecture Inspection
- `config/settings.py`: `MEDIA_URL = '/media/'`, `MEDIA_ROOT = os.path.join(BASE_DIR, 'media')`. No `DEFAULT_FILE_STORAGE` / `STORAGES` object-storage backend is configured (`BACKUP_S3_BUCKET` is used only for DB backups).
- `render.yaml`: `vouch-staging-api` and `vouch-staging-worker` have **no `disks:` mount** configured.
- `StatementParserService.validate_and_store_upload`: Writes raw files privately to `MEDIA_ROOT/statement_reconciliations/<company_id>/<batch_id>/<safe_name>` (never exposed as a public URL; served only via authenticated `StatementSourceFileDownloadAPIView`).

## 2. Durability Assessment
- **Database Records (`StatementImportBatch`, `StatementLine`, `InternalStatementSnapshot`, `StatementMatch`, `StatementDiscrepancy`, `StatementReconciliationAuditLog`):** **DURABLE** in PostgreSQL across deployments and container restarts.
- **Raw Uploaded Source Files (`batch.storage_path`):** **EPHEMERAL_LOCAL_FILESYSTEM** on Render (`render.yaml` has no persistent disk). On container replacement or redeploy, raw files on local `MEDIA_ROOT` are lost (`StatementSourceFileDownloadAPIView` returns `404 Source file unavailable`).
- **Production Render Inspection:** **BLOCKED** (cannot inspect live Render dashboard/disk configuration from this workspace; assessed from `render.yaml` and `settings.py`).

## 3. Recommended Narrow Remediation (Before Full GA)
- Either mount a **Render Persistent Disk** at `MEDIA_ROOT`, **or** store raw statement objects in private S3/R2 bucket when configured, so raw source files survive container replacement.
