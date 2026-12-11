# SriLekh — Phase 1 Implementation Report
## CA Identity, Professional Verification, CA Practice Management & Dedicated CA Workspace Foundation

**Branch:** `feat/ca-identity-practice-foundation`  
**Base Commit:** `f2cb7d8db0297fc392b1dc875cac41854fd29f5e` (`origin/main`)  
**Scope:** Phase 1 ONLY (Identity, Verification, Practice, Membership, Dedicated CA Shell)

---

## 1. Executive Summary

Phase 1 establishes an independent Chartered Accountant (CA) identity and practice layer in SriLekh, cleanly decoupled from business company tenants (`Company` / `UserCompany`). A CA now has:

- A dedicated `CAProfile` with controlled verification states (`PENDING_VERIFICATION`, `VERIFIED`, `VERIFICATION_REJECTED`, `VERIFICATION_EXPIRED`, `SUSPENDED`) and an immutable `CAVerificationRecord` audit trail.
- A platform-reviewer-only verification workflow (`IsPlatformCAReviewer`) that blocks self-approval and serves verification evidence only via authenticated download endpoints.
- `CAPractice` (`INDIVIDUAL` or `CA_FIRM`) and `CAPracticeMembership` (`PRACTICE_OWNER`, `PRACTICE_ADMIN`, `CA_MEMBER`; replay-safe invitations).
- `CAWorkspacePreference` and hash-chained, immutable `CAActivityLog`.
- A dedicated CA Frontend Workspace (`/ca/*`) using `CALayout`, completely separate from the business `DashboardLayout`.

---

## 2. Files Added & Modified

### Backend (`apps/ca_practice/` & `config/`, `apps/notifications/`)
- `apps/ca_practice/__init__.py`, `apps.py`, `admin.py`
- `apps/ca_practice/models.py`: `CAProfile`, `CAVerificationRecord`, `CAPractice`, `CAPracticeMembership`, `CAWorkspacePreference`, `CAActivityLog`
- `apps/ca_practice/migrations/0001_initial.py`
- `apps/ca_practice/services.py`: `CAStatusService`, `CAVerificationService`, `CAPracticeService`, `CAMembershipService`
- `apps/ca_practice/permissions.py`: `IsVerifiedCA`, `IsPlatformCAReviewer`, `IsActivePracticeMember`, `IsPracticeAdminOrOwner`
- `apps/ca_practice/serializers.py`
- `apps/ca_practice/views.py` & `apps/ca_practice/urls.py`
- `apps/ca_practice/tests.py`
- `config/settings.py`: Registered `'apps.ca_practice'` in `INSTALLED_APPS`.
- `config/urls.py`: Mounted `path('api/v1/ca/', include('apps.ca_practice.urls'))`.
- `apps/notifications/models.py`: Updated `CheckConstraint(check=...)` to `CheckConstraint(condition=...)` for Django 6.1 compatibility.

### Frontend (`frontend/src/`)
- `frontend/src/lib/api/ca.ts`: Typed API client for `/api/v1/ca/*`.
- `frontend/src/components/ca/CALayout.tsx`: Dedicated CA View shell with identity badge, practice switcher, Phase 2+ locked placeholders, and optional Business View switcher.
- `frontend/src/components/DashboardLayout.tsx`: Added "CA Practice Workspace" (`/ca`) link in user dropdown.
- `frontend/src/app/ca/page.tsx`: Practice Overview
- `frontend/src/app/ca/onboarding/page.tsx`: CA Application & Verification Status
- `frontend/src/app/ca/profile/page.tsx`: CA Profile & Verification Audit History
- `frontend/src/app/ca/practice/new/page.tsx`: Create Individual or CA Firm Practice
- `frontend/src/app/ca/practice/page.tsx`: Practice Details & Archive
- `frontend/src/app/ca/members/page.tsx`: Team & Members Management
- `frontend/src/app/ca/invitations/page.tsx`: Pending Practice Invitations
- `frontend/src/app/ca/settings/page.tsx`: CA Workspace Preferences
- `frontend/src/app/ca/admin/verifications/page.tsx`: Platform CA Reviewer Queue

---

## 3. Deferred to Phase 2+

- Multi-client engagements (`CAClientEngagement`), client data access, and client switching (Phase 2).
- Compliance calendar & deadline engine (Phase 3).
- Form 26, legacy Form 3CA/3CB/3CD, ITR, and TDS/TCS workspaces (Phase 4).
