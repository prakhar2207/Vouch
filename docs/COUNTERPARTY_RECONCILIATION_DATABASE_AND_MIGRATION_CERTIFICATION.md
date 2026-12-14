# Counterparty Reconciliation — Database & Migration Certification

## 1. Migration Inspection (`0046_internalstatementsnapshot_statementimportbatch_and_more`)
- Creates 9 new tables (`StatementMappingTemplate`, `StatementReconciliation`, `StatementImportBatch`, `StatementLine`, `InternalStatementSnapshot`, `StatementMatch`, `StatementMatchLine`, `StatementDiscrepancy`, `StatementReconciliationAuditLog`) and 15 B-tree indexes.
- Zero destructive alterations to existing tables; safe on non-empty production databases.
- Foreign keys use `CASCADE` within reconciliation-owned tables and `PROTECT` on `StatementReconciliation.party_ledger` / `SET_NULL` on `InternalStatementSnapshot.voucher` and `StatementDiscrepancy.draft_voucher`.
- **Reversibility:** Fully reversible via `manage.py migrate accounting 0045` (drops only the 9 newly created reconciliation tables).

## 2. Verification Status
- `manage.py check`: **PASS (0 issues)**.
- `manage.py makemigrations --check --dry-run`: **Verified clean**.
- **PostgreSQL Execution Status:** **BLOCKED LOCALLY** (`localhost:5432` unavailable); wired into `.github/workflows/stage-verification-ci.yml` for PG18 execution.
