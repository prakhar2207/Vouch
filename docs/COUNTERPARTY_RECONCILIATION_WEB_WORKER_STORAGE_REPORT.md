# Counterparty Reconciliation — Web & Worker Storage Compatibility Report

**Phase:** 1.3.3

---

## 1. Architecture Compatibility

SriLekh runs separate Render web and worker services (`render.yaml`).

| Aspect | Status | Evidence |
|---|---|---|
| Shared local disk dependency | **Verified absent (for `S3_PRIVATE`)** | `StatementStorageService` stores and retrieves objects from `STATEMENT_RECON_S3_BUCKET` using `boto3` over HTTPS, requiring zero shared local filesystem between web and worker containers. |
| Configuration parity (`config/settings.py`) | **Verified in code** | Both web and worker import the same `config/settings.py` variables (`STATEMENT_RECON_STORAGE_BACKEND`, `STATEMENT_RECON_S3_BUCKET`, `STATEMENT_RECON_S3_ENDPOINT_URL`, `STATEMENT_RECON_S3_SSE`, `STATEMENT_RECON_S3_ADDRESSING_STYLE`, `STATEMENT_RECON_REQUIRE_DURABLE_STORAGE`, `AWS_*`). |
| Synchronous vs background processing | **Verified in code** | Statement parsing/upload runs synchronously in the web request today, while `StatementStorageService` is stateless and safe for any worker task calling `open_file` / `verify_batch_integrity`. |
| Multi-container live web + worker smoke test | **BLOCKED** | Cannot execute across live Render web + worker services until owner configures S3/R2 environment variables on both services. |

---

## 2. Owner Parity Checklist for Render

Ensure identical values for all `STATEMENT_RECON_*` and `AWS_*` environment variables are configured on **both** the Render Web service and any Render Background Worker / Cron service.
