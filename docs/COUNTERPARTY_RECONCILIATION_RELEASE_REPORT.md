# Counterparty Reconciliation Release Report

- **Feature Branch:** `feat/counterparty-statement-reconciliation`
- **Base (`origin/main`):** `1caebaf6be7ab005432624af85eb2611537f2f06`
- **Merge / Deploy Status:** **Not merged into `main`, not deployed** (per policy).

## Feature Readiness Summary
- **Implemented & Tested:** Data models & migration `0046`, CSV/XLSX/text-PDF parsing, Indian amount/date normalization, canonical debit/credit perspective engine, internal snapshot generation (`PeriodBalanceService` + `LedgerEntry`), 5-level deterministic matching (1:1, 1:N, N:1, partial, duplicate, GST/TDS/date/amount discrepancies), safe bulk confirm, draft correction voucher creation, versioned reopen, 9-sheet Excel, PDF, Clarification report, tenant/RBAC security, Next.js Reconciliation Centre UI (`tsc --noEmit` 0 errors, `npm test` 87/87), 100/1,000/5,000-row benchmarks.
- **Unsupported by Design / Environment:** Legacy `.xls` (rejected cleanly; `xlrd` not installed); scanned-image PDF OCR (not enabled for statements; manual entry fallback provided).
- **Blocked Locally:** PostgreSQL test suite (`config.settings_test_pg`) could not connect to `localhost:5432`; recommend running `config.settings_test_pg` in CI against PostgreSQL before merging to `main`.
