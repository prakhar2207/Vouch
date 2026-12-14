# Counterparty Matching Engine Specification

**Service:** `CounterpartyStatementMatchingService` in [`apps/accounting/services/statement_matching_service.py`](../apps/accounting/services/statement_matching_service.py)

## 1. Matching Hierarchy
1. **Level 1 — Exact (`EXACT`, score 100.00 / 88.00 if multiple candidates):** Matching `normalized_reference`, identical `canonical_signed_amount`, compatible document type, and date within `date_tolerance_days` (default 5).
2. **Level 2 — Strong Reference (`STRONG_REFERENCE`, score 80.00–92.00):** Matching `normalized_reference` (including `external_invoice_number` on SriLekh `PURCHASE` vouchers) with same direction; detects `DATE_MISMATCH`, `PARTIAL_SETTLEMENT`, `TDS_DIFFERENCE`, `GST_DIFFERENCE`, or `AMOUNT_MISMATCH`.
3. **Level 3 — Amount & Date (`AMOUNT_DATE`, score 74.00–82.00):** Exact `canonical_signed_amount` within `date_tolerance_days` and compatible document type even when reference numbers differ (e.g. `INV-100` vs `PUR-032` without external invoice ref). Marks competing candidates `AMBIGUOUS`.
4. **Level 4 — Split Allocation (`SPLIT_ALLOCATION`, score 82.00):** Bounded subset-sum (2–4 items within 30 days and `amount_tolerance`) for **One-to-Many (`ONE_TO_MANY`)** and **Many-to-One (`MANY_TO_ONE`)** settlements.
5. **Level 5 — Fuzzy (`FUZZY`, score 45.00–75.00, confidence `LOW`):** Same sign, within 2% or `amount_tolerance`, within 15 days, ranked by description/narration token overlap. Always `SUGGESTED`.

## 2. Safeguards
- **No Over-Allocation:** Tracks `ext_rem` and `int_rem` per line across all levels and pre-existing `CONFIRMED` matches.
- **Re-run Preservation:** Re-running matching deletes only `SUGGESTED`/`REJECTED` matches and `OPEN` discrepancies, preserving `CONFIRMED`/`DISPUTED` decisions.
- **Safe Bulk Confirmation:** `StatementBulkConfirmAPIView` only confirms `SUGGESTED` matches with `confidence_category in ('EXACT', 'HIGH')` and `amount_difference == 0.00`; `AMBIGUOUS`, `MEDIUM`, and `LOW` matches require manual review.
