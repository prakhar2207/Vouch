# Counterparty Statement Reconciliation Architecture

**Feature Branch:** `feat/counterparty-statement-reconciliation`  
**Base Commit (`origin/main`):** `1caebaf6be7ab005432624af85eb2611537f2f06`  
**Module:** SriLekh Reconciliation Centre (`apps/accounting`)

## 1. Overview
The Counterparty Statement Reconciliation system compares an external Supplier or Customer account statement (PDF, XLSX, CSV, or Manual Entry) transaction-by-transaction against SriLekh's authoritative double-entry ledger (`Voucher`, `LedgerEntry`, `PaymentAllocation`, `PeriodBalanceService`) without mutating accounting books.

## 2. Backend Components
- **Models:** [`apps/accounting/statement_recon_models.py`](../apps/accounting/statement_recon_models.py), migration [`0046_internalstatementsnapshot_statementimportbatch_and_more.py`](../apps/accounting/migrations/0046_internalstatementsnapshot_statementimportbatch_and_more.py):
  - `StatementMappingTemplate`
  - `StatementReconciliation`
  - `StatementImportBatch`
  - `StatementLine`
  - `InternalStatementSnapshot`
  - `StatementMatch`
  - `StatementMatchLine`
  - `StatementDiscrepancy`
  - `StatementReconciliationAuditLog`
- **Services:**
  - [`StatementParserService`](../apps/accounting/services/statement_parser_service.py): File validation, SHA-256 duplicate detection, private storage, PDF/XLSX/CSV extraction, Indian amount & date normalization.
  - [`StatementPerspectiveService`](../apps/accounting/services/statement_perspective_service.py): Canonical perspective normalization (`+` receivable / `-` payable), `PeriodBalanceService` + voucher-level `LedgerEntry` snapshot generation, independent balance arithmetic validation.
  - [`CounterpartyStatementMatchingService`](../apps/accounting/services/statement_matching_service.py): Multi-level deterministic matching (Exact, Strong Reference, Amount/Date, 1:N & N:1 Split Allocation, Fuzzy), duplicate detection, discrepancy classification, summary recalculation.
  - [`StatementExportService`](../apps/accounting/services/statement_export_service.py): 9-sheet Excel workbook (`openpyxl`), landscape PDF (`reportlab`), and Counterparty Clarification message/table generator.
- **API Views & URLs:** [`statement_recon_views.py`](../apps/accounting/statement_recon_views.py), [`statement_recon_urls.py`](../apps/accounting/statement_recon_urls.py), mounted at `/api/v1/accounting/statement-reconciliations/`.

## 3. Frontend Components (Next.js App Router)
- API Client: `frontend/src/lib/api/statement-reconciliation.ts`
- Dashboard View: `frontend/src/components/reconciliation/StatementReconDashboardView.tsx`
- Review Cockpit: `frontend/src/components/reconciliation/StatementReconDetailView.tsx`
- Routes:
  - `/reconciliation/statements`
  - `/reconciliation/statements/suppliers`
  - `/reconciliation/statements/customers`
  - `/reconciliation/statements/new`
  - `/reconciliation/statements/[id]`
  - `/reconciliation/statements/[id]/matches`
  - `/reconciliation/statements/[id]/discrepancies`
  - `/reconciliation/statements/history`

## 4. Accounting Integrity & Isolation
- Original `Voucher`, `LedgerEntry`, `Ledger`, and `PaymentAllocation` records are **never** silently altered.
- Resolving a discrepancy via `CREATE_DRAFT_VOUCHER` creates a `Voucher` strictly with `status='DRAFT'`.
- Bank Reconciliation (`BankStatementImport`, `BankTransaction`) and GST Reconciliation (`GSTR2BRecord`) remain completely isolated and untouched.
