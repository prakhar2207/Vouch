# SriLekh GST — Round 2.6 Return Filing Architecture

**Branch:** `feat/gst-unified-workspace`  
**Verified Code Commit:** `803b82ec4f6c1fbdc64c2bc67055a1c301ef7824`

---

## 1. Provider-Neutral Backend Components

- **Model (`apps/gst/models.py` + `apps/gst/migrations/0032_gstfilingoperation.py`):** `GSTFilingOperation` tracks return filing operations across `(company, gst_registration, return_type, return_period)` with `idempotency_key` (unique), `payload_fingerprint` (SHA-256), `provider_operation_ref`, `lifecycle_state`, `filing_method` (`EVC` / `DSC` / `PORTAL_MANUAL`), `challenge_reference` (non-secret metadata only), `challenge_expires_at`, `attempt_count` (`max_attempts=3`), `arn`, `filed_at`, `last_reconciled_at`, and `UniqueConstraint(fields=['company', 'gst_registration', 'return_type', 'return_period'], condition=Q(lifecycle_state='FILED'))`.
- **Service (`apps/gst/services/filing_lifecycle_service.py`):** `GSTReturnFilingService` implements:
  - `get_capabilities(company, registration)`
  - `initiate_filing(...)` (atomic `select_for_update()`, duplicate `FILED` / `RECONCILIATION_REQUIRED` guards, feature flag `GST_ENABLE_LIVE_EVC_FILING`)
  - `verify_evc_and_file(...)` (6-digit OTP validation, expiry & attempt limit, genuine `^[A-Z]{2}\d{13}$` ARN check, updates `GSTFilingRecord` & `GSTReturnWorkspace` only on confirmed acceptance)
  - `reconcile_operation_status(...)`
- **REST API (`apps/gst/views.py`, `apps/gst/urls.py`):**
  - `GET /api/v1/gst/filing/capabilities/<company_id>/`
  - `GET /api/v1/gst/filing/operations/<company_id>/`
  - `POST /api/v1/gst/filing/initiate/<company_id>/`
  - `POST /api/v1/gst/filing/verify-evc/<company_id>/`
  - `POST /api/v1/gst/filing/reconcile/<company_id>/`
- **Unified UI (`frontend/src/components/gst/FilingLifecyclePanel.tsx`, `frontend/src/app/gst/page.tsx`):** Integrated directly into `/gst` Returns tab for both `GSTR1` and `GSTR3B`.

---

## 2. Lifecycle State Transitions

```
READY_FOR_SUBMISSION -> SUBMISSION_INITIATED -> AWAITING_EVC_OR_DSC -> VERIFICATION_IN_PROGRESS -> FILED
                              |                        |                          |
                              v                        v                          v
                      SUBMISSION_FAILED       EXPIRED / VERIFICATION_FAILED   RECONCILIATION_REQUIRED -> FILED
```

- `SUBMITTED` / `AWAITING_EVC_OR_DSC` / `RECONCILIATION_REQUIRED` are never labeled `FILED`.
- **Deployment Default:** `GST_ENABLE_LIVE_EVC_FILING` defaults to `False` until GSP/Sandbox.co.in production EVC & `RETFILE` account entitlements are confirmed.
