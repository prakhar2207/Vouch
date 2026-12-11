# CA Multi-Client Engagement Model

- **Entities:** `CAClientEngagement`, `CAEngagementScope`, `CAEngagementMemberAssignment`, `CAEngagementInvitation`, `CAEngagementAuditLog` ([engagement_models.py](file:///C:/Users/prakh/OneDrive/Desktop/projects/B2B-ca-phase1/apps/ca_practice/engagement_models.py)).
- **Partial Uniqueness:** `uniq_active_or_pending_practice_company_engagement` prevents duplicate active/pending engagements between the same practice and company; `uniq_active_or_pending_ca_engagement_assignment` prevents duplicate assignments.
- **No `UserCompany` Leakage:** Delegated CAs never receive `UserCompany` rows.
