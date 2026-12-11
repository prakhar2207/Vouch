# SriLekh GST — Round 2.6.1 EVC Test Evidence

**Branch:** `feat/gst-evc-provider-certification`  
**Verified Code Commit:** `cfca1fba5e2637111f72723703260d6d3fa9c8e9`  
**CI Workflow:** `Stage Verification CI (Security, PG18 DR, Redis/Celery & Android AAB)`  
**CI Run ID:** `47677145075` — **SUCCESS**

---

## 1. CI Job Results on `cfca1fba5e2637111f72723703260d6d3fa9c8e9`

| Job | Job ID | Result | Scope |
|---|---|---|---|
| `GST Unified Workspace & Concurrency (PG16)` | `146169471771` | **SUCCESS** | `PostgreSQL 16.16`, `gst.0032_gstfilingoperation`, **50/50 tests passed** (`33.168s`, `0` skipped, `0` failed), including `test_concurrent_evc_verification_only_one_files` and `test_sandbox_adapter_invalid_pan_504_timeout_malformed_and_reconcile_updates_filing_record`. |
| `Backend Audit, PG18 Binary DR & Redis/Celery Worker` | `146169471651` | **SUCCESS** | `pip-audit`, PostgreSQL 18 DR (`pg_dump`/`pg_restore`), Celery/Redis roundtrip. |
| `Frontend Audit/Tests & Unsigned Android AAB/APK Compile` | `146169471455` | **SUCCESS** | `npm audit --omit=dev` (`0` vulns), `tsc --noEmit`, `npm test` (`66/66`), `npm run build`, Android APK/AAB compile. |

---

## 2. Local Pre-Push Check

- `python manage.py test apps.gst.tests_round2_6_filing_lifecycle --verbosity=2` (SQLite in-memory): `7` passed, `1` skipped (`test_concurrent_evc_verification_only_one_files` skipped on SQLite by design; verified on PostgreSQL 16 in CI job `146169471771`).

---

## 3. Evidence Boundary

- All EVC provider responses in CI (`146169471771`) used mocked `SandboxGSTClient.execute_request` / `_MockEVCProviderAdapter`.
- **Live Sandbox.co.in EVC / RETFILE API execution:** **NOT VERIFIED** (requires confirmed account entitlement & test taxpayer credentials).
