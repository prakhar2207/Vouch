# CA Tax Authorization & UDIN Final Audit

- **Centralized Gate:** `CARestrictedTaxAccessService.resolve_tax_context` ([tax_services.py](file:///C:/Users/prakh/OneDrive/Desktop/projects/B2B-ca-phase1/apps/ca_practice/tax_services.py)) enforces verified `CAProfile`, active `CAPractice`, active `CAPracticeMembership`, active `CAClientEngagement`, active `CAEngagementMemberAssignment`, and active CoP (`cop_status == 'ACTIVE'`) for signing.
- **Blocked Actors Verified (`403 Forbidden`):** Business Owner, Company Accountant, `UserCompany(role='CA')`, Platform Superuser without verified CA engagement, and verified CA with `cop_status='NOT_HELD'` on signing.
- **UDIN Honesty:** `TaxApproval` validates 18-digit UDIN syntax (`^\d{18}$`) and persists `RECORDED_UNVERIFIED` / `PENDING_UDIN`; no live UDIN portal authentication is claimed or fabricated (`test_2_ca_without_active_cop_cannot_sign_form26_and_udin_stays_unverified` passed).
