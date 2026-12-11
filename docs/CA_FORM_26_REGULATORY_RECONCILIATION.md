# Form 26 Regulatory Reconciliation (Income-tax Act, 2025 & Rules, 2026)

## 1. Official Sources Inspected
- `https://www.incometaxindia.gov.in/` — Section 63 of Income-tax Act, 2025; Rule 47 of Income-tax Rules, 2026; Form No. 26.
- `https://www.incometax.gov.in/` — Tax Audit transition guidance.
- `https://www.icai.org/` — ICAI UDIN & full-time Certificate of Practice (CoP) guidelines.

## 2. Reconciled Structural Discrepancy
- **Notified Rules, 2026 structure:** Parts A & B cover Particulars of Assessee & Statement of Particulars u/s 63; Parts C & D cover Audit Reports (3CA / 3CB equivalents).
- **ITD FAQ & Guidance Note structure:** Parts A & B cover Audit Reports (3CA / 3CB equivalents); Part C covers Particulars of Assessee (Clauses 1–8); Part D covers Statement of Particulars (Clauses 9–53 across 11 thematic categories, including accounting software logs and offshore data storage disclosures).
- **Resolution in Code:** Both structures are explicitly documented in `FORM_26_PARTS_METADATA` ([tax_services.py](file:///C:/Users/prakh/OneDrive/Desktop/projects/B2B-ca-phase1/apps/ca_practice/tax_services.py)), `schema_version` remains `'2026.1-PROVISIONAL'`, `reconciliation_status` remains `'REQUIRES_LEGAL_REVIEW'`, and authoritative electronic JSON/XML export & live filing remain disabled (`LIVE_NOT_CONFIGURED`) until the official ITD Form 26 utility schema is published.

## 3. Infrastructure & Data-Residency Honesty
- **Source-code verified:** `TaxWorkspace` & `TaxWorkpaper` store provisional schedules and disclosures.
- **Not verified:** Actual cloud/database region residency and backup-region compliance for any tenant are **NOT VERIFIED** from infrastructure evidence and are not claimed as satisfied.
