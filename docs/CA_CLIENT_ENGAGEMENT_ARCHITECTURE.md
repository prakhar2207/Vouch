# CA–Client Engagement Architecture (Phase 2)

## 1. Practice-to-Client Relationship

```mermaid
flowchart LR
    CA["Verified CA User (CAProfile)"] --> PM["CAPracticeMembership (ACTIVE)"]
    PM --> P["CAPractice (ACTIVE)"]
    P --> E["CAClientEngagement (ACTIVE)"]
    E --> S["CAEngagementScope (Least-Privilege)"]
    E --> A["CAEngagementMemberAssignment (ACTIVE, Client-Approved)"]
    E --> C["Company (Authoritative Accounting Tenant)"]
    CA --> A
```

## 2. Engagement Invitation & Acceptance

```mermaid
sequenceDiagram
    participant CA as Verified CA
    participant API as CAEngagementLifecycleService
    participant DB as Engagement + Scope + Invitation
    participant Owner as Company Owner/Admin

    CA->>API: POST /api/v1/ca/engagements/
    API->>DB: Create PENDING_CLIENT_ACCEPTANCE + SHA-256 token_hash + PENDING lead assignment
    API-->>CA: Return engagement + one-time raw_token
    Owner->>API: POST /api/v1/ca/owner/engagements/{id}/respond/ (accept=true)
    API->>DB: Verify UserCompany OWNER/ADMIN + atomic token check -> ACTIVE
    API-->>Owner: Engagement & Lead CA Assignment ACTIVE
```

## 3. Individual CA Assignment

```mermaid
flowchart TD
    M["Practice Member (ACTIVE)"] -->|Does NOT grant client access| X["403 Forbidden on Client Data"]
    M -->|"Practice Admin requests assignment"| P["CAEngagementMemberAssignment (PENDING)"]
    P -->|"Company Owner/Admin approves"| ACT["CAEngagementMemberAssignment (ACTIVE)"]
    ACT -->|"Member removed or engagement revoked"| REV["Immediate 403 Access Denied"]
```

## 4. Backend Authorization Sequence (`CADelegatedAccessService`)

```mermaid
flowchart TD
    R["Incoming /api/v1/ca/clients/{engagement_id}/..."] --> U["1. Authenticated User"]
    U --> RO["2. Reject WRITE_VOUCHER / DELETE_RECORD"]
    RO --> VP["3. Verified Non-Expired CAProfile"]
    VP --> PR["4. Practice ACTIVE & Membership ACTIVE"]
    PR --> EN["5. Engagement ACTIVE & within valid_from..valid_to"]
    EN --> AS["6. Individual Assignment ACTIVE & not expired"]
    AS --> SC["7. Module + GSTIN + Financial Year + Doc Category Scope"]
    SC --> OK["Authoritative Company Data (Read-Only)"]
```

## 5. Engagement Revocation

```mermaid
sequenceDiagram
    participant Owner as Company Owner/Admin
    participant API as OwnerCAEngagementStatusAPIView
    participant DB as Engagement + Assignments + Invitations
    participant CA as Assigned CA

    Owner->>API: POST /api/v1/ca/owner/engagements/{id}/status/ (REVOKED)
    API->>DB: Set engagement=REVOKED, assignments=REVOKED, invitations=REVOKED + AuditLog
    CA->>API: GET /api/v1/ca/clients/{id}/overview/
    API-->>CA: 403 Forbidden (Logged as ACCESS_DENIED)
```
