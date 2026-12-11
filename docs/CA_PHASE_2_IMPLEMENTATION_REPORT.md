# SriLekh — Phase 2 Implementation Report
## CA–Client Engagement Management, Multi-Company Access, Granular Permissions & Secure Client Switching

**Branch:** `feat/ca-client-engagement-access`  
**Base Commit:** `d3459644f1cc7aa865ac4dcddba9b18ac9b1f421` (`feat/ca-identity-practice-foundation`)  
**Scope:** Phase 2 ONLY (Client Engagements, Individual CA Assignments, Scoped Delegated Access, Client Portfolio & Switcher, Owner Governance)

---

## 1. Executive Summary

Phase 2 connects verified CA practices (`CAPractice`) to real SriLekh client companies (`Company`) through an explicit, revocable, least-privilege **Delegated Engagement Layer** without creating `UserCompany` memberships, without duplicating accounting ledgers, and without allowing original-ledger mutations.

---

## 2. Backend Artifacts Created
- `apps/ca_practice/engagement_models.py`: `CAClientEngagement`, `CAEngagementScope`, `CAEngagementMemberAssignment`, `CAEngagementInvitation`, `CAEngagementAuditLog`
- `apps/ca_practice/migrations/0002_caclientengagement_caengagementauditlog_and_more.py`
- `apps/ca_practice/engagement_services.py`: `CADelegatedAccessService`, `CAEngagementLifecycleService`
- `apps/ca_practice/engagement_serializers.py`
- `apps/ca_practice/engagement_views.py`: Portfolio, engagement lifecycle, and business-owner governance APIs
- `apps/ca_practice/delegated_views.py`: Read-only delegated access to overview, ledgers, trial balance, P&L & Balance Sheet, vouchers, inventory, banking, GST, and documents
- `apps/ca_practice/urls.py`: Mounted all Phase 2 endpoints under `/api/v1/ca/`
- `apps/ca_practice/test_phase2_engagements.py`: Phase 2 security, scope, isolation, and revocation tests

## 3. Frontend Artifacts Created / Updated
- `frontend/src/lib/api/ca.ts`: Extended with Phase 2 engagement, owner governance, and delegated client-data methods
- `frontend/src/components/ca/CALayout.tsx`: Unlocked **My Clients** (`/ca/clients`) and added **Client Switcher** dropdown
- `frontend/src/app/ca/clients/page.tsx`: Paginated, searchable, filterable My Clients portfolio
- `frontend/src/app/ca/clients/new/page.tsx`: Request Client Engagement form with least-privilege scopes
- `frontend/src/app/ca/clients/[engagementId]/page.tsx`: Client-specific read-only CA Workspace with context clearing on client switch
- `frontend/src/app/settings/ca-requests/page.tsx`: Business Owner / Admin CA Access Requests & Active Engagements governance UI
- `frontend/src/components/DashboardLayout.tsx`: Added "CA Access Requests" link for Owners/Admins

## 4. Deferred to Phase 3+
- Compliance calendar & deadline engine (Phase 3)
- Form 26, legacy Form 3CA/3CB/3CD, ITR, TDS/TCS workspaces (Phase 4)
