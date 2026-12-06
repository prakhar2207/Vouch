# SriLekh GST — Round 2.6 EVC & DSC Workflow

---

## 1. EVC Workflow (`GST_ENABLE_LIVE_EVC_FILING` Gated)

1. Taxpayer reviews prepared/validated GSTR-1 or GSTR-3B in `/gst`, enters Authorized Signatory PAN, and checks explicit authorization confirmation.
2. `POST /api/v1/gst/filing/initiate/<company_id>/` checks feature flag & provider entitlement (`403 PROVIDER_ENTITLEMENT_REQUIRED` when disabled).
3. When enabled with an entitled provider:
   - Generates/validates `idempotency_key`, creates `GSTFilingOperation`, calls provider EVC challenge, and transitions to `AWAITING_EVC_OR_DSC` with `challenge_reference` & `challenge_expires_at` (no OTP stored).
4. Taxpayer enters the 6-digit EVC OTP in `FilingLifecyclePanel` (`type="password"`, cleared immediately after submit).
5. `POST /api/v1/gst/filing/verify-evc/<company_id>/` enforces expiry (`OTP_EXPIRED`), max 3 attempts (`RATE_LIMITED`), and genuine ARN (`^[A-Z]{2}\d{13}$`) before transitioning to `FILED`.
6. Gateway timeouts or missing/synthetic ARNs transition to `RECONCILIATION_REQUIRED` and block blind retries.

---

## 2. DSC Signing Workflow

- Hardware USB-token DSC signing (`emSigner`) is **NOT AVAILABLE** via headless cloud APIs (`Sandbox.co.in`).
- `initiate_filing(..., filing_method="DSC")` explicitly returns `400 DSC_UNAVAILABLE`, and `FilingLifecyclePanel` informs DSC-mandated entities (Companies/LLPs) to export Official JSON or use Direct Portal Upload and complete DSC sign-off on `services.gst.gov.in`.
