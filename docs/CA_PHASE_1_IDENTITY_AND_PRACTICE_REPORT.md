# CA Phase 1: Identity & Practice Management Report

- **Models:** `CAProfile`, `CAVerificationRecord`, `CAPractice`, `CAPracticeMembership`, `CAWorkspacePreference`, `CAActivityLog` in [models.py](file:///C:/Users/prakh/OneDrive/Desktop/projects/B2B-ca-phase1/apps/ca_practice/models.py) (`0001_initial.py`).
- **Verification Model:** Manual platform review (`IsPlatformCAReviewer`); self-approval is explicitly blocked even for `is_staff=True`. Live ICAI API is not available and is not fabricated.
- **UI:** Dedicated `/ca`, `/ca/onboarding`, `/ca/profile`, `/ca/practice`, `/ca/members`, `/ca/invitations`, `/ca/settings`, `/ca/admin/verifications`.
- **Test Evidence:** `15/15` tests in `apps/ca_practice/tests.py` passing.
