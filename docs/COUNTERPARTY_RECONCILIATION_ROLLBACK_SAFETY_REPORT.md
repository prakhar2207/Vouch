# Counterparty Reconciliation — Rollback Safety Report

## 1. Migration `0046_internalstatementsnapshot_statementimportbatch_and_more`
- **Forward Migration:** Purely additive — creates 9 new `Statement*` / `InternalStatementSnapshot` tables and 15 indexes. Zero modifications to existing `Voucher`, `LedgerEntry`, `Ledger`, `BankTransaction`, or `GST` tables.
- **Reverse Migration (`python manage.py migrate accounting 0045`):** Technically reversible, **NOT data-preserving** — reversing drops all 9 new tables (`StatementReconciliation`, `StatementImportBatch`, `StatementLine`, `InternalStatementSnapshot`, `StatementMatch`, `StatementMatchLine`, `StatementDiscrepancy`, `StatementMappingTemplate`, `StatementReconciliationAuditLog`).

## 2. Safe Rollback Strategy
1. **Disable Feature / Roll Back App Code (Data-Safe):** Revert application deployment / routes to `1caebaf6be7ab005432624af85eb2611537f2f06` **without** reversing migration `0046`. All historical reconciliation records and audit logs remain preserved in PostgreSQL.
2. **Schema Rollback (Destructive to Feature Data Only):** Only run `migrate accounting 0045` after exporting/archiving the 9 reconciliation tables if permanent removal is explicitly authorized. Existing core accounting, banking, and GST tables remain completely unaffected.
