# CA Phase 9 — Tenant Isolation Certification

- **SQLite API & Service Verification:** **PASS** (`29/29` non-skipped `apps.ca_practice` tests passing).
- **PostgreSQL Verification:** **BLOCKED** (requires running Docker Desktop or local PostgreSQL).
- **Verified Behaviors (Direct API Requests):**
  - Unassigned CA, cross-practice CA, and non-CA practice member receive `403 Forbidden`.
  - Practice membership alone grants `0` clients in `/api/v1/ca/clients/`.
  - Suspended CA, expired reverification, removed practice member, and revoked engagement immediately receive `403 Forbidden`.
  - Unauthorized GSTIN, unauthorized FY, unauthorized banking/documents, and `POST`/`PATCH`/`DELETE` voucher mutations return `403 Forbidden`.
  - Business Owner, Accountant, `UserCompany(role='CA')`, and Superuser without verified CA engagement receive `403 Forbidden` on `/api/v1/ca/tax/workspaces/`.
