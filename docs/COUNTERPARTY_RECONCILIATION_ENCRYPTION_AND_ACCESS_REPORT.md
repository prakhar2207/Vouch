# Counterparty Reconciliation — Encryption and Access Report

**Phase:** 1.3.3

---

## 1. Encryption Controls

| Control | Status | Details |
|---|---|---|
| Encryption in transit | **Verified in code** | `boto3` defaults to HTTPS for S3/R2 endpoints; `STATEMENT_RECON_S3_ENDPOINT_URL` should use `https://`. |
| Server-side encryption parameter | **Verified in code & unit tests** | `STATEMENT_RECON_S3_SSE` defaults to `'AES256'` and is passed as `ServerSideEncryption` in `put_object`. Set to `'none'` only if a non-AWS provider rejects the header. |
| Provider-managed vs application-managed encryption | **Verified in code** | Uses provider-managed SSE (not custom client-side encryption). Actual bucket encryption at rest cannot be verified until a real bucket is provisioned (**BLOCKED**). |

---

## 2. Private Access & Tenant Isolation

| Check | Status | Evidence |
|---|---|---|
| Application-mediated downloads only | **Verified in code & unit tests** | `StatementSourceFileDownloadAPIView` streams bytes through Django after `require_company_access`; no public bucket URLs or presigned URLs are returned. |
| Unauthenticated user rejection | **Verified by unit tests** | Tested in `tests_statement_storage.py` / `tests_statement_reconciliation.py`. |
| Cross-tenant download rejection | **Verified by unit tests** | Users from Company B receive `403`/`404` when requesting Company A's reconciliation or batch ID. |
| Removed company member rejection | **Verified by unit tests** | Deactivated/removed membership immediately loses access to source downloads. |
| Path traversal / guessed `storage_path` protection | **Verified in code & unit tests** | Download endpoint resolves files strictly by `(reconciliation_id, batch_id)` owned by the authorized company; `storage_path` is never accepted from user input. |
| Private cache headers | **Verified in code & unit tests** | Download responses include `Cache-Control: private, no-store, max-age=0`. |
| Real bucket public-access block | **BLOCKED** | Requires owner verification on the provisioned S3/R2 bucket. |
