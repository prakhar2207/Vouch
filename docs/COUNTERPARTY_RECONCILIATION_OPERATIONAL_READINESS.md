# Counterparty Reconciliation — Operational Readiness

## 1. Configuration & Limits
- **Upload Limit:** 50 MB (`MAX_IMPORT_FILE_SIZE`), 50,000 rows (`MAX_IMPORT_ROWS`).
- **Supported Formats:** `.csv`, `.xlsx`, text-based `.pdf`, Manual Entry. (`.xls` unsupported without `xlrd`; scanned PDF OCR not enabled.)
- **Storage:** Private `MEDIA_ROOT/statement_reconciliations/<company_id>/<batch_id>/`. Ensure persistent volume / object storage backing `MEDIA_ROOT` in production so uploaded source files survive container restarts.
- **Performance (Measured SQLite):** 100 rows `0.0892s` (19 queries), 1,000 rows `0.8019s` (21 queries), 5,000 rows `4.1417s` (37 queries). Synchronous execution is safe up to ~5,000 rows per run within standard 15-30s API timeouts.

## 2. Rollback Plan
1. Revert frontend/backend deployment to `1caebaf6be7ab005432624af85eb2611537f2f06`.
2. If schema rollback is required: `python manage.py migrate accounting 0045` (drops only the 9 new statement-reconciliation tables; zero impact on `Voucher`, `LedgerEntry`, `BankTransaction`, or `GST` tables).
