# Counterparty Statement Parsing and Normalization

**Source:** [`apps/accounting/services/statement_parser_service.py`](../apps/accounting/services/statement_parser_service.py), [`apps/accounting/services/statement_perspective_service.py`](../apps/accounting/services/statement_perspective_service.py)

## 1. Supported Formats & Security
- **CSV (`.csv`)**: UTF-8 BOM, UTF-8, UTF-16, CP1252, Latin-1; delimiter sniffing (`,`, `;`, `\t`, `|`); binary/executable signature rejection (`validate_csv_bytes`).
- **Excel (`.xlsx`)**: `openpyxl` read-only extraction, multi-worksheet listing & selection, ZIP-bomb & path-traversal guard (`validate_xlsx_zip_bytes`).
- **PDF (`.pdf`)**: `pymupdf` (`page.find_tables()` + structured text line fallback) with page number tracking and optional `page_selection`.
- **Unsupported Formats:** Legacy `.xls` is explicitly rejected (`xlrd` is not installed in the environment). Scanned image-only PDFs are **not** silently invented or OCR-faked; the parser emits a warning directing the user to manual entry or CSV/XLSX.
- **Upload Limits & Storage:** Max 50 MB (`MAX_IMPORT_FILE_SIZE`), SHA-256 `file_hash` duplicate upload warning per `(company, party_ledger)`, stored privately under `MEDIA_ROOT/statement_reconciliations/<company_id>/<batch_id>/`.

## 2. Amount, Date & Reference Normalization
- **Amounts (`Decimal` only, zero float arithmetic):** Supports Indian grouping (`1,25,000.00`), currency prefixes (`₹125,000.00`, `INR`), parenthesized negatives (`(5,000.00)`), `-5,000.00`, and trailing `Dr`/`Cr` markers.
- **Dates:** Supports `DD/MM/YYYY`, `DD-MM-YYYY`, `YYYY-MM-DD`, `DD.MM.YYYY`, `DD-MMM-YYYY`, Excel serial dates (`1899-12-30` epoch), and timestamps; flags ambiguous numeric dates (`DD/MM` vs `MM/DD`) with a confirmation warning.
- **References:** `normalize_reference` strips non-alphanumeric delimiters (`/`, `-`, spaces) and uppercases while preserving `external_reference`.

## 3. Canonical Accounting Perspective
- **Canonical Rule:** `+` = receivable by our business from counterparty; `-` = payable by our business to counterparty.
- **Internal Books:** Generated via `PeriodBalanceService.calculate_ledger_period_balance` + `LedgerEntry` aggregated per `Voucher` (`EffectiveVoucherService.ACCOUNTING_STATUSES`), with `canonical_signed_amount = debit_amount - credit_amount`.
- **External Statement:** Supports `AUTO_COUNTERPARTY_INVERTED` (`raw_credit - raw_debit`, default for counterparty-issued statements) and `SAME_AS_OUR_BOOKS` (`raw_debit - raw_credit`).
- **Independent Balance Validation:** Verifies `Opening Balance + Sum(Canonical Signed Transactions) == Closing Balance` on both sides and records warnings in `balance_warnings` without altering source data.
