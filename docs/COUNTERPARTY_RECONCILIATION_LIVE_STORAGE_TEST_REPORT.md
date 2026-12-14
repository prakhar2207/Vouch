# Counterparty Reconciliation — Live Storage Test Report

**Phase:** 1.3.3
**Live Provider Status:** **BLOCKED (No non-production S3/R2 bucket or credentials configured)**

---

## 1. Test Matrix & Evidence Classification

| Test Suite / Scope | Database | Storage Backend | Result | Classification |
|---|---|---|---|---|
| `apps.accounting.tests_statement_storage` + `apps.accounting.tests_statement_reconciliation` | Local SQLite (`--keepdb`) | `LOCAL_EPHEMERAL`, `PERSISTENT_DISK` (temp dir), `S3_PRIVATE` (mocked `boto3`) | **13/13 PASS** (`31.047s`, `EXIT=0`) | Verified by unit tests & mocks |
| `apps.accounting.tests_statement_storage_live` (`RUN_LIVE_S3_STORAGE_TESTS=1`) | N/A | Real non-production S3/R2 | **NOT RUN / BLOCKED** | Blocked (awaiting owner bucket + credentials) |
| GitHub Actions `Counterparty Statement Reconciliation & Concurrency (PG18)` | PostgreSQL 18 | Mocked S3 + temp disk + local | Pending verification on new push | Verified in PostgreSQL 18 CI |
| Production environment live upload/download | Production PostgreSQL | Not configured | **NOT TESTED** | Blocked (no deploy/prod changes authorized) |

---

## 2. Live Integration Test Harness Created

Created `apps/accounting/tests_statement_storage_live.py` gated behind `@unittest.skipUnless(os.environ.get("RUN_LIVE_S3_STORAGE_TESTS") == "1", ...)`:
1. Uploads synthetic CSV, XLSX, and PDF payloads under an isolated `live-smoke-<uuid>` company/reconciliation/batch prefix.
2. Reads back bytes via `StatementStorageService.open_file` and asserts byte-for-byte equality and matching SHA-256 checksums.
3. Deletes each synthetic test object and verifies `StatementStorageNotFoundError` is raised on subsequent access.

Because `RUN_LIVE_S3_STORAGE_TESTS` and S3/R2 credentials are unset, this suite is **NOT RUN / BLOCKED** in both local and default CI runs, ensuring normal CI never fails due to missing optional provider secrets.

---

## 3. Owner Execution Command (Once Non-Prod Bucket Is Provisioned)

```powershell
$env:RUN_LIVE_S3_STORAGE_TESTS="1"
$env:STATEMENT_RECON_STORAGE_BACKEND="s3"
$env:STATEMENT_RECON_S3_BUCKET="<non-prod-bucket>"
$env:STATEMENT_RECON_S3_ENDPOINT_URL="<optional-r2-endpoint>"
$env:AWS_ACCESS_KEY_ID="<non-prod-key>"
$env:AWS_SECRET_ACCESS_KEY="<non-prod-secret>"
$env:AWS_S3_REGION_NAME="<region-or-auto>"
python manage.py test apps.accounting.tests_statement_storage_live -v 2
```
