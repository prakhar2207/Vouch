# Counterparty Reconciliation — Final Release Decision

## Decision: **CONDITIONAL GO — REQUIRES SPECIFIC APPROVAL**

### Justification
- **All 7 identified P0/P1/P2 audit defects** (manual/decision over-allocation, missing `select_for_update()` locks, finalized-state mutation guards, duplicate draft voucher guard, Excel formula injection, PDF XML markup injection, private `Cache-Control` headers) have been **remediated and verified** via `apps.accounting.tests_statement_reconciliation` (**7/7 PASS**), `frontend npx tsc --noEmit` (**0 errors**), and `frontend npm test` (**87/87 PASS**).
- **Conditions Required Before Merging to `main`:**
  1. **PostgreSQL 18 CI Verification:** Confirm `apps.accounting.tests_statement_reconciliation` passes on PostgreSQL 18 in `.github/workflows/stage-verification-ci.yml` (local Postgres was unavailable).
  2. **Storage Persistence:** Confirm `MEDIA_ROOT` is backed by persistent storage in the target deployment environment if source statement files must remain downloadable across container restarts.
  3. **Known Pre-Existing Base CI Failures:** `origin/main` (`1caebaf`) already had pre-existing CI failures in `tests_upload_security` (`upload-2b` 403) and `tests_banking_intelligence` (`toggle-direction` 403); release owner must acknowledge these are pre-existing and unrelated.
