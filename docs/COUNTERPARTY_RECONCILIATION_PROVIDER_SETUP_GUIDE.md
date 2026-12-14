# Counterparty Reconciliation — Private Object Storage Setup Guide

**Phase:** 1.3.3

---

## 1. Bucket & Provider Requirements (AWS S3 or Cloudflare R2)

- **Bucket visibility:** Private (Block All Public Access enabled).
- **Versioning:** Enabled (protects against accidental overwrite/deletion; pair with scheduled provider/database backups for full DR).
- **Encryption at rest:** Enabled (AES-256 / SSE-S3 or provider default).
- **IAM / API Token permissions:** Least privilege scoped to the single bucket (`s3:PutObject`, `s3:GetObject`, `s3:HeadObject`, `s3:DeleteObject`, `s3:ListBucket`).

---

## 2. Required Environment Variables (Web & Worker Services)

```dotenv
STATEMENT_RECON_STORAGE_BACKEND=s3
STATEMENT_RECON_S3_BUCKET=<your-private-bucket-name>
STATEMENT_RECON_REQUIRE_DURABLE_STORAGE=True
AWS_ACCESS_KEY_ID=<your-access-key-id>
AWS_SECRET_ACCESS_KEY=<your-secret-access-key>
AWS_S3_REGION_NAME=<aws-region-or-auto-for-r2>

# Optional / Provider-specific:
# STATEMENT_RECON_S3_ENDPOINT_URL=https://<account-id>.r2.cloudflarestorage.com
# STATEMENT_RECON_S3_SSE=AES256          # Set to 'none' only if provider rejects ServerSideEncryption header
# STATEMENT_RECON_S3_ADDRESSING_STYLE=auto  # 'auto', 'path', or 'virtual'
```

---

## 3. Post-Configuration Verification

1. Run live smoke test against a **non-production** bucket:
   `RUN_LIVE_S3_STORAGE_TESTS=1 python manage.py test apps.accounting.tests_statement_storage_live -v 2`
2. Check storage health endpoint (authenticated company member):
   `GET /api/v1/accounting/statement-reconciliations/storage-health/`
   Confirm `backend: "S3_PRIVATE"`, `durable: true`, `available: true`, `healthy: true`.
3. Rollback: If `S3_PRIVATE` has an outage, `STATEMENT_RECON_REQUIRE_DURABLE_STORAGE=True` fails closed (`503`) rather than silently writing to ephemeral disk.
