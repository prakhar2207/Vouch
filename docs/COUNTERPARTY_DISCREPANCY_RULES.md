# Counterparty Discrepancy Rules

**Model:** `StatementDiscrepancy` in [`apps/accounting/statement_recon_models.py`](../apps/accounting/statement_recon_models.py)

## Supported Discrepancy Codes
| Code | Trigger Condition |
|---|---|
| `MISSING_IN_OUR_BOOKS` | Unmatched external line (not near period boundary, not CN/DN) |
| `MISSING_IN_COUNTERPARTY_BOOKS` | Unmatched internal snapshot (not near period boundary, not CN/DN) |
| `AMOUNT_MISMATCH` | Reference/fuzzy matched pair with `abs(diff) > amount_tolerance` |
| `DATE_MISMATCH` | Reference matched pair with `abs(days) > date_tolerance_days` |
| `REFERENCE_MISMATCH` | Amount/date matched pair where both have non-empty differing refs |
| `DUPLICATE_EXTERNAL_ENTRY` | Repeated `(normalized_reference, signed_amount)` or `(date, amount, desc)` in statement |
| `DUPLICATE_INTERNAL_ENTRY` | Repeated `(normalized_ref, signed_amount, voucher_type)` in SriLekh |
| `PARTIAL_SETTLEMENT` | Reference matched where `abs(external) < abs(internal)` |
| `ALLOCATION_MISMATCH` | Available for manual/audit discrepancy tagging |
| `CREDIT_NOTE_MISSING` | Unmatched `CREDIT_NOTE` on either side |
| `DEBIT_NOTE_MISSING` | Unmatched `DEBIT_NOTE` on either side |
| `GST_DIFFERENCE` | Reference matched where external tax differs from internal `gst_total` (`> ₹1`) |
| `TDS_DIFFERENCE` | Reference matched where amount diff aligns with `tds_amount` (`<= ₹2`) |
| `OPENING_BALANCE_MISMATCH` | `external_opening_balance != internal_opening_balance` |
| `CLOSING_BALANCE_MISMATCH` | `external_closing_balance != internal_closing_balance` |
| `TIMING_DIFFERENCE` | Unmatched entry within `<= 5` days of `period_start` or `period_end` |
| `UNCLASSIFIED_DIFFERENCE` | Fallback discrepancy category |

## Resolution Actions
- `MARK_TIMING`, `MARK_ADJUSTED`, `MARK_DISPUTED`, `MARK_DUPLICATE`, `RESOLVE`, `CARRY_FORWARD`, `CREATE_DRAFT_VOUCHER` (creates `Voucher` with `status='DRAFT'` only).
