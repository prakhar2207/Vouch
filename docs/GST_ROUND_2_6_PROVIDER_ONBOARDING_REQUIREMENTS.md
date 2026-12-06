# SriLekh GST — Round 2.6 Provider Onboarding Requirements

**Status:** Live EVC/RETFILE filing is safely **disabled by default** (`GST_ENABLE_LIVE_EVC_FILING = False`) until the requirements below are fulfilled and verified.

---

## 1. Missing Entitlements & Credentials

1. **Sandbox.co.in GST Compliance Plan / GSP Entitlement:**
   - Written confirmation from Sandbox.co.in that the deployed `SANDBOX_API_KEY` / `SANDBOX_API_SECRET` account is entitled to:
     - `POST /gst/compliance/tax-payer/evc/otp`
     - `POST /gst/compliance/tax-payer/gstrs/gstr-1/{year}/{month}/file`
     - `POST /gst/compliance/tax-payer/gstrs/gstr-3b/{year}/{month}/save` / `.../offset` / `.../file`
2. **Test Taxpayer Sandbox Credentials:**
   - Dedicated GSTN Sandbox taxpayer GSTIN, registered signatory PAN, and sandbox EVC test OTP behavior documented by Sandbox.co.in.
3. **Production GSP/ASP Authorization:**
   - Signed GSP/ASP agreement, production API keys (strictly separate from staging/CI), IP allowlisting if required, and GSTN taxpayer consent flow approval.

---

## 2. DSC Limitation (Companies / LLPs)

- Headless cloud GSP APIs (`api.sandbox.co.in`) do **not** support hardware USB-token (`emSigner`) DSC signing.
- Entities mandated to file via Class 3 DSC on GSTN must continue using `services.gst.gov.in` after exporting official JSON or uploading via Direct Portal Upload, and record their genuine ARN in SriLekh only after portal completion.

---

## 3. Questions Requiring Written Provider Confirmation

1. Exact `evc/otp` rate limits, OTP TTL (expiry minutes), and resend cooldown per GSTIN/PAN.
2. Exact GSTR-3B `save` -> `offset` -> `file` sequence and error codes on `api.sandbox.co.in` v1.0.0.
3. Whether webhooks are supported for asynchronous `RETFILE` ARN delivery or whether `GET /gstrs/{year}/{month}/status?ref_id=...` polling is required.
