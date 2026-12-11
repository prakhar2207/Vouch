# CA Phase 4: Compliance Rules & Deadline Engine Report

- **Models:** `ComplianceRule`, `ComplianceRuleVersion`, `ComplianceObligation`, `ComplianceDeadlineExtension` in [compliance_models.py](file:///C:/Users/prakh/OneDrive/Desktop/projects/B2B-ca-phase1/apps/ca_practice/compliance_models.py).
- **Services:** `ComplianceRuleRegistryService` & `ComplianceEngineService` in [compliance_services.py](file:///C:/Users/prakh/OneDrive/Desktop/projects/B2B-ca-phase1/apps/ca_practice/compliance_services.py).
- **Key Guarantees:**
  - `original_due_date` is never overwritten when `apply_deadline_extension` updates `current_effective_due_date`.
  - `internal_target_date` is stored independently of statutory due dates.
  - `evaluate_tax_audit_applicability` checks turnover, cash receipt %, and presumptive taxation flags (never turnover-only) and requires CA review.
  - Form 26 rule is marked `REQUIRES_LEGAL_REVIEW` pending official utility JSON schema publication.
