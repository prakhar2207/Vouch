# SriLekh GST — Round 2.5 Test Evidence

**Worktree:** `B2B-gst-unified` (`feat/gst-unified-workspace`)  
**Date:** 2026-12-06

---

## 1. Backend Test Execution (Django Test Runner)

### Command Executed (Final Run After Last Edit)
```powershell
python manage.py test apps.gst.tests_unified_workspace apps.gst.tests_round2_4_7_gstr2b_sync apps.gst.tests_round2_compliance --verbosity=2
```

- **Database Engine Used:** SQLite in-memory (`file:memorydb_default?mode=memory&cache=shared`) — Django's test runner uses SQLite in this local environment.
- **PostgreSQL Verification:** **NOT VERIFIED** (local `pg_isready` / PostgreSQL server is not installed or running in this environment).
- **Result:** **36/36 PASSED** (`OK`, exit code `0`, `20.081s`):
  - `apps.gst.tests_unified_workspace`: **12/12 PASSED** (5 baseline tests + 7 new Round 2.5 regression tests: Table 4(B)(1) reversal JSON sync, Table 3.1.1 ECO & Table 3.2 Composition/UIN JSON mapping, unknown table/field HTTP 400 rejection, OCC HTTP 409 conflict, save/reset audit logging, accounting scenarios including credit notes/exempt/RCM/cancelled/period isolation, and registration isolation).
  - `apps.gst.tests_round2_4_7_gstr2b_sync`: **13/13 PASSED**.
  - `apps.gst.tests_round2_compliance`: **11/11 PASSED**.

### Earlier Baseline Check Note (`tests_round2_5_17_integrity`)
- An earlier run of `apps.gst.tests_round2_5_17_integrity` (direct portal upload/gateway suite, untouched by this branch) had **6 pre-existing failures** (`test_filing_prevents_duplicate_filing_when_already_filed`, `test_filing_rejects_synthetic_arn_and_requires_genuine_arn`, `test_filing_status_failed_on_provider_rejection`, `test_filing_status_reconciliation_required_on_timeout`, `test_filing_success_persists_genuine_government_arn`, `test_preflight_gateway_configured_false_when_invalid_url`). Those failures are in pre-existing direct-portal tests unrelated to the unified workspace changes.

---

## 2. Frontend Verification

- **TypeScript Check (`npx tsc --noEmit`):** **PASS** (exit code `0`).
- **Frontend Unit Tests (`npm test -- --watchAll=false`):** **PASS** — `66/66` tests across `9` suites (`0` failed, `0` skipped).
- **Production Build (`npm run build`):** **PASS** — Next.js 16.4.6 (`61/61` static pages generated, including `/gst` and `/gst/returns`, exit code `0`).
