# SriLekh GST — Round 2.6 Security & Authorization

---

## 1. Tenant, Registration & Role Authorization

- All 5 Round 2.6 endpoints enforce `[IsAuthenticated, CanPrepareGST]` and `get_company_or_404(request.user, company_id)`.
- Read-only `VIEWER` users receive `403 Forbidden`.
- Cross-company read/initiate/verify/reconcile attempts are rejected (`403`/`404`).
- Invalid `registration_id` returns `404 Not Found`.

---

## 2. Secret & OTP Hygiene

- `GSTFilingOperation` has **zero** columns for OTPs, portal passwords, API secrets, or private signing keys.
- `GSTReturnFilingService.verify_evc_and_file` never logs `otp` or `signatory_pan` in `GSTAuditLog.request_summary` or `response_summary` (verified by `test_evc_lifecycle_otp_never_logged_genuine_arn_and_reconciliation`).
- `FilingLifecyclePanel.tsx` uses masked `type="password"` input and clears `evcOtp` state immediately after submission.

---

## 3. Concurrency & Idempotency

- `initiate_filing` and `verify_evc_and_file` execute inside `transaction.atomic()` with `select_for_update()`.
- Concurrent EVC verification on the same operation (`test_concurrent_evc_verification_only_one_files`) allows exactly one `200 FILED` and rejects the racing request with `409 Conflict` (`ALREADY_FILED`).
- PostgreSQL partial `UniqueConstraint` (`unique_filed_gst_operation_per_reg_period`) enforces at most one `FILED` operation per `(company, gst_registration, return_type, return_period)`.
