# Counterparty Reconciliation Permission Matrix

**Enforcement:** [`apps/accounting/statement_recon_views.py`](../apps/accounting/statement_recon_views.py) using `IsAuthenticated`, `IsCompanyMember`, `get_authorized_company`, and `user_has_company_roles`.

| Action / Endpoint | OWNER / ADMIN | CA / ACCOUNTANT | VIEWER / EMPLOYEE | Cross-Tenant User |
|---|---|---|---|---|
| View Dashboard / Runs / Detail | Allow | Allow | Allow | 403 / 404 |
| Download Exports (PDF / Excel / Clarification) | Allow | Allow | Allow | 403 / 404 |
| Download Private Source Statement File | Allow (Audited) | Allow (Audited) | Allow (Audited) | 403 / 404 |
| Create Reconciliation Run | Allow | Allow | 403 Forbidden | 403 |
| Upload Statement / Map Columns | Allow | Allow | 403 Forbidden | 403 / 404 |
| Generate Internal Snapshot / Run Matching | Allow | Allow | 403 Forbidden | 403 / 404 |
| Confirm / Reject / Bulk Confirm / Manual Match | Allow | Allow | 403 Forbidden | 403 / 404 |
| Resolve Discrepancy / Create Draft Voucher | Allow | Allow | 403 Forbidden | 403 / 404 |
| Finalize / Reopen as New Version | Allow | Allow | 403 Forbidden | 403 / 404 |
