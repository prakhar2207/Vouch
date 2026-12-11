# CA Tax Period-Versioning Audit (Tax Year vs Assessment Year)

## 1. Defect Identified During Audit
- Initial `TaxFormVersioningService.resolve_form_for_period` inferred the legal regime solely from `int(tax_year.split('-')[0]) >= 2026`.
- This risked conflating **FY 2025–26 / AY 2026–27** (Income-tax Act, 1961 — Legacy Forms 3CA/3CB/3CD) with **Tax Year 2026–27** (Income-tax Act, 2025 — Form No. 26).

## 2. Targeted Remediation Implemented
- Added `period_regime` (`NEW_ACT_TAX_YEAR` | `OLD_ACT_ASSESSMENT_YEAR`) to `TaxWorkspace` ([tax_models.py](file:///C:/Users/prakh/OneDrive/Desktop/projects/B2B-ca-phase1/apps/ca_practice/tax_models.py)) with migration `0004_alter_taxworkspace_unique_together_and_more.py`.
- Updated `TaxFormVersioningService.resolve_period_regime` & `resolve_form_for_period` ([tax_services.py](file:///C:/Users/prakh/OneDrive/Desktop/projects/B2B-ca-phase1/apps/ca_practice/tax_services.py)) and `CATaxWorkspaceListCreateAPIView` ([phase3_6_views.py](file:///C:/Users/prakh/OneDrive/Desktop/projects/B2B-ca-phase1/apps/ca_practice/phase3_6_views.py)).
- Updated [ca/tax/page.tsx](file:///C:/Users/prakh/OneDrive/Desktop/projects/B2B-ca-phase1/frontend/src/app/ca/tax/page.tsx) to send `period_regime` explicitly.
- **Test Evidence:** `CAPhase8CertificationTests.test_1_ay_2026_27_vs_tax_year_2026_27_period_regime_separation` passed.
