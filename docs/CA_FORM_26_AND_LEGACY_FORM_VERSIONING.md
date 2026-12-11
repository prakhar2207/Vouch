# Form 26 & Legacy Form 3CA/3CB/3CD Versioning

- **Period-Based Selection (`TaxFormVersioningService`):**
  - `tax_year >= '2026-27'` → `FORM_26` (`ITA_2025`, `schema_version='2026.1-PROVISIONAL'`).
  - `tax_year < '2026-27'` → `FORM_3CB_3CD` or `FORM_3CA_3CD` (`ITA_1961`, `schema_version='1961.LEGACY'`).
- **Source-Data Provenance & Adjustments:** `AccountingToTaxMapperService` reads authoritative `Voucher` totals with provenance; `TaxAdjustment` records adjustments separately without mutating original vouchers.
- **UDIN & Filing Honesty:** `TaxApproval` validates 18-digit UDIN format (`^\d{18}$`) and records `RECORDED_UNVERIFIED` / `PENDING_UDIN`; `FilingSubmissionRecord` explicitly reports `LIVE_NOT_CONFIGURED`.
