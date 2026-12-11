# CA Security Test Report

- **Command:** `manage.py test apps.ca_practice apps.notifications apps.accounts --verbosity=1`
- **Result:** `Ran 97 tests in 118.940s — OK (skipped=1)` (`0` failures, `0` errors).
- **Verified Security Controls:**
  - Unauthenticated requests blocked (`401`).
  - Verification status spoofing ignored; self-approval blocked even for `is_staff=True` (`403`).
  - Suspension & verification expiry immediately revoke access (`403`).
  - Practice membership alone grants zero client access (`403`).
  - Only Company Owner/Admin can approve/revoke engagements (`403` for Accountant/unrelated owner).
  - Read-only enforcement blocks `POST`/`PATCH`/`DELETE` on client vouchers (`403`).
  - GSTIN, financial year, banking, and document category scoping enforced (`403`).
  - Restricted tax workspace blocks Owners, Accountants, `UserCompany(role='CA')`, and Superusers without verified CA engagement (`403`).
  - `CAActivityLog` & `CAEngagementAuditLog` immutability enforced (`PermissionDenied` on update/delete).
