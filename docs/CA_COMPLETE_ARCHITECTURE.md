# SriLekh Complete CA Practice Management Architecture

```mermaid
flowchart TB
    User["Authenticated User (accounts.User)"] -->|"Business Tenant"| UC["UserCompany (OWNER / ADMIN / ACCOUNTANT / EMPLOYEE / VIEWER)"]
    User -->|"Professional Identity"| CAP["CAProfile (VERIFIED + CoP)"]
    CAP --> PM["CAPracticeMembership (PRACTICE_OWNER / ADMIN / CA_MEMBER)"]
    PM --> PRAC["CAPractice (INDIVIDUAL / CA_FIRM)"]
    PRAC --> ENG["CAClientEngagement (ACTIVE)"]
    ENG --> SCOPE["CAEngagementScope (Read-Only Books + Scoped Banking/Docs/GST)"]
    ENG --> ASSIGN["CAEngagementMemberAssignment (Client-Approved)"]
    ENG --> COMP["Company (Single Authoritative Accounting Dataset)"]
    ENG --> OBL["ComplianceObligation & CAWorkItem"]
    ENG --> TAX["TaxWorkspace (CA-Only: Form 26 / 3CD / ITR / TDS)"]
```
