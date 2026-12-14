# Counterparty Reconciliation Test Report

## 1. Automated Backend Suite (`apps.accounting.tests_statement_reconciliation`)
- **Database Engine:** SQLite in-memory (PostgreSQL local test DB unavailable; see Section 3).
- **Command:** `manage.py test apps.accounting.tests_statement_reconciliation -v 2`
- **Result:** **6 tests, 6 passed, 0 failed** (`test_amount_and_date_normalization`, `test_csv_xlsx_multipage_pdf_and_security_rejections`, `test_supplier_statement_workflow_and_exports`, `test_customer_split_partial_tds_and_duplicates`, `test_tenant_isolation_and_rbac_permissions`, `test_matching_performance_100_1000_5000_rows`).
- **Verified Capabilities:**
  - CSV (UTF-8 BOM, `;` delimiter), multi-sheet XLSX, multi-page PDF (`pymupdf`), rejection of `.xls`, corrupt `.xlsx`, empty `.csv`.
  - Supplier statement workflow (`INV-100` <-> `PUR-032` via `external_invoice_number`, payment match, missing credit note detection, `CANCELLED` exclusion, duplicate file SHA-256 warning, bulk confirm, finalize guard, draft voucher creation staying `DRAFT`, reopen as `v2`, 9-sheet Excel, PDF, Clarification report, AuditLog).
  - Customer statement workflow with inverted perspective & `ONE_TO_MANY` split matching.
  - Cross-tenant 403/404 isolation and `VIEWER` 403 write protection.

## 2. Frontend Checks
- `npx tsc --noEmit`: **Passed (exit code 0, 0 errors)**.
- `frontend npm test`: **Passed (87/87 tests across 13 suites)**.

## 3. Regressions & PostgreSQL Status
- `apps.accounting.tests_banking_intelligence`: **29/30 passed** (`test_29_toggle_transaction_direction_api` failed with `403` due to missing `bank_reconciliation` subscription entitlement in that pre-existing test fixture, unrelated to counterparty statement reconciliation).
- **PostgreSQL (`config.settings_test_pg`):** **Blocked locally** — `localhost:5432` refused connection (no local PostgreSQL service running).
