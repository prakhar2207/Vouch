# CA Phase 5: Restricted Tax Workspace & Form 26 Report

- **Models:** `TaxWorkspace`, `TaxWorkpaper`, `TaxAdjustment`, `TaxApproval`, `TaxpayerActionRecord`, `FilingSubmissionRecord` in [tax_models.py](file:///C:/Users/prakh/OneDrive/Desktop/projects/B2B-ca-phase1/apps/ca_practice/tax_models.py).
- **Access Control:** `CARestrictedTaxAccessService` ([tax_services.py](file:///C:/Users/prakh/OneDrive/Desktop/projects/B2B-ca-phase1/apps/ca_practice/tax_services.py)) enforces verified CA + active CoP (for signing) + active engagement + individual assignment; blocks owners, accountants, `UserCompany(role='CA')`, and superusers without verified CA engagement (`403`).
- **Period-Based Form Versioning:** `2026-27+` resolves to `FORM_26` (`ITA_2025`, Sec 63 / Rule 47, `2026.1-PROVISIONAL`); `<2026-27` resolves to `FORM_3CB_3CD` / `FORM_3CA_3CD` (`ITA_1961`).
- **Tax Adjustments & Taxpayer Action:** `TaxAdjustment` never modifies `Voucher`/`Ledger`. `OwnerTaxpayerActionAPIView` lets owners accept/reject finalized reports without editing CA workpapers. `FilingSubmissionRecord` honestly reports `LIVE_NOT_CONFIGURED`.
