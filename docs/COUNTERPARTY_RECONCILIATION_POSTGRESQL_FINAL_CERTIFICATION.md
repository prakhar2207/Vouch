# Counterparty Reconciliation — PostgreSQL Final Certification

**Workflow:** `Stage Verification CI (Security, PG18 DR, Redis/Celery & Android AAB)`  
**Run URL:** https://github.com/prakhar2207/Vouch/actions/runs/49266817494  
**Job URL:** https://github.com/prakhar2207/Vouch/actions/runs/49266817494/job/151574760020  
**Commit SHA:** `aea7b8c7495891b2f5f7b82289d00d707d521fa8`  
**Status:** **PASS (`conclusion: success`)**

## 1. Verified Database Backend
- Service container: `postgres:18` (`recon_ci_test`)
- `DJANGO_SETTINGS_MODULE=config.settings_test_pg` (`REQUIRE_POSTGRES_CONCURRENCY_TESTS=1`)
- Printed assertion: `ACTIVE_DB_VENDOR=postgresql`
- Test database created: `test_recon_ci_test`

## 2. Test Results (`Ran 12 tests in 15.284s — OK`)
- **Functional, Security, Privacy & Performance (`tests_statement_reconciliation` — 8/8 PASS):**
  - Amount/date/reference normalization; CSV/XLSX/multi-page PDF & security rejections; Supplier workflow & exports; Customer split/partial/TDS/duplicates; Tenant isolation & RBAC; Adversarial over-allocation/finalized-immutability/formula & XML-injection neutralization; File privacy/removed-member/path-traversal/deleted-file; 100/1,000/5,000-row benchmark.
- **Multi-Threaded Concurrency (`tests_statement_reconciliation_pg_concurrency` — 4/4 PASS, 0 skipped):**
  - `test_pg_concurrent_same_external_and_internal_manual_allocation`
  - `test_pg_concurrent_partial_allocations_exceeding_balance`
  - `test_pg_concurrent_overlapping_suggestion_confirmation_and_rerun`
  - `test_pg_concurrent_finalization_and_duplicate_draft_voucher`

## 3. Defects Caught & Fixed During PG18 Certification
1. `StatementDiscrepancyResolveAPIView`: Removed `.select_related("external_line", "internal_line")` from `.select_for_update()` (PostgreSQL `NotSupportedError` on nullable outer joins; fixed in `844998e`).
2. `_log_audit`: Mapped `AuditLog.action` to `AuditLog.ACTION_CHOICES` (`<= 20` chars) while preserving full `recon_action` in `changes` and `StatementReconciliationAuditLog.action` (PostgreSQL `VARCHAR(20)` `DataError` caught and fixed in `f85f661`).

## 4. Measured PG18 Performance
- `100` + `100` rows: `0.0553s`, `19` SQL queries
- `1,000` + `1,000` rows: `0.5041s`, `21` SQL queries
- `5,000` + `5,000` rows: `2.5550s`, `37` SQL queries
