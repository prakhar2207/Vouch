# Counterparty Reconciliation — Accounting Certification

## 1. Accounting Invariants Verified
- **Ledger Non-Mutation:** `test_adversarial_overallocation_finalized_immutability_and_export_security` snapshots all `Voucher` `(id, status, total_amount)` and `LedgerEntry` `(id, debit_amount, credit_amount)` rows before and after reconciliation creation, manual matching, Excel/PDF exports, and finalization — asserting exact equality.
- **Draft-Only Correction Proposals:** `CREATE_DRAFT_VOUCHER` creates `Voucher(status='DRAFT')` only; never `POSTED`.
- **Canonical Perspective (`+` Receivable / `-` Payable):** Verified independently for Supplier (`AUTO_COUNTERPARTY_INVERTED`) and Customer (`AUTO_COUNTERPARTY_INVERTED`) workflows.
- **No Over-Allocation:** Enforced both in `CounterpartyStatementMatchingService.run_matching` and in `StatementManualMatchAPIView` / `StatementMatchDecisionAPIView` under `select_for_update()`.
- **Boundary Integrity:** `BankStatementImport`, `BankTransaction`, `GSTR2BRecord`, and `PaymentAllocation` are never modified by statement reconciliation.

## 2. Verdict
**PASS (SQLite verified; PostgreSQL concurrent isolation pending PG18 CI run).**
