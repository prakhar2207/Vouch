# CA GST Exception Regression Report

- **Existing Business Permissions Preserved:** `CanViewGST`, `CanPrepareGST`, `CanReconcileGST`, `CanFileGST` in [apps/accounts/permissions.py](file:///C:/Users/prakh/OneDrive/Desktop/projects/B2B-ca-phase1/apps/accounts/permissions.py) remain intact for `OWNER`, `ADMIN`, `EMPLOYEE`, and `VIEWER`.
- **Delegated CA GST Scope:** `/api/v1/ca/clients/<engagement_id>/gst/` checks `required_module='GST_VIEW'` and `allowed_gstins`, and keeps `can_prepare_gst_returns` distinct from `can_submit_gst_returns`.
- **No Tax-Scope Bleed:** Verified by `CAPhase8CertificationTests.test_3_gst_exception_preserved_for_owner_and_accountant_without_granting_tax_access` — Owners and Accountants retain GST permissions while receiving `403 Forbidden` on `/api/v1/ca/tax/workspaces/`.
