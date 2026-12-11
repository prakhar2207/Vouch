# CA API & Database Changelog

## Migrations (`apps/ca_practice/migrations/`)
1. `0001_initial.py`: `CAProfile`, `CAVerificationRecord`, `CAPractice`, `CAPracticeMembership`, `CAWorkspacePreference`, `CAActivityLog`.
2. `0002_caclientengagement_caengagementauditlog_and_more.py`: `CAClientEngagement`, `CAEngagementScope`, `CAEngagementMemberAssignment`, `CAEngagementInvitation`, `CAEngagementAuditLog`.
3. `0003_compliancerule_breakglassaccessrecord_and_more.py`: `BreakGlassAccessRecord`, `ComplianceRule`, `ComplianceRuleVersion`, `ComplianceObligation`, `ComplianceDeadlineExtension`, `TaxWorkspace`, `TaxWorkpaper`, `TaxAdjustment`, `TaxApproval`, `TaxpayerActionRecord`, `FilingSubmissionRecord`, `CAClientGroup`, `CAWorkItem`, `CAClientDocumentRequest`, `CAReminderPreference`.

## API Surface (`/api/v1/ca/`)
- Phase 1: `context/`, `profile/`, `profile/evidence/`, `verification-history/`, `admin/verifications/...`, `practices/...`, `invitations/...`, `preferences/`, `activity-logs/`.
- Phase 2: `clients/`, `engagements/...`, `owner/engagements/...`, `clients/<id>/(overview|ledgers|trial-balance|financial-statements|vouchers|inventory|banking|gst|documents)/`.
- Phases 3–6: `dashboard/`, `compliance/(rules|obligations|tax-audit-applicability)/...`, `tax/workspaces/...`, `owner/tax-workspaces/...`, `work-items/`, `document-requests/...`, `owner/document-requests/...`, `client-groups/`, `reminder-preferences/`.
