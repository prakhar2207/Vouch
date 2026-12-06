# SriLekh GST — Round 2.6.1 Provider Onboarding Checklist & Support Request

## 1. Onboarding Checklist (Before Enabling `GST_ENABLE_LIVE_EVC_FILING=True`)

- [ ] **Sandbox.co.in Product & Plan:** Confirm active subscription to Sandbox.co.in GST Compliance (Taxpayer Return Filing) APIs.
- [ ] **EVC Entitlement:** Written confirmation that `/gst/compliance/tax-payer/evc/otp` is enabled for the account's `x-api-key`.
- [ ] **GSTR-1 & GSTR-3B Filing Entitlements:** Written confirmation for `POST /gstrs/gstr-1/{year}/{month}/file` and `POST /gstrs/gstr-3b/{year}/{month}/file` (plus GSTR-3B `save` / `offset` sequence).
- [ ] **Credentials Separation:** Separate staging/sandbox `SANDBOX_API_KEY` / `SANDBOX_API_SECRET` vs. production credentials stored only in server environment secrets.
- [ ] **Sandbox vs. Production Availability:** Confirm whether `test-api.sandbox.co.in` supports full `evc/otp` + `.../file` + `status` end-to-end or only `api.sandbox.co.in` production.
- [ ] **Webhook / Polling Contract:** Confirm whether filing acknowledgements use webhook callbacks (and signature headers) or `GET /gstrs/{year}/{month}/status?ref_id=...` polling.
- [ ] **ARN & Status Contract:** Obtain sample response JSON for successful `.../file` and `.../status` confirming `arn`, `status_cd`, and error codes.

---

## 2. Draft Support Request for Sandbox.co.in

> Subject: GST Compliance API Entitlement & EVC Return Filing Confirmation (`api.sandbox.co.in` v1.0.0)
>
> Please confirm in writing for our account:
> 1. Whether `POST /gst/compliance/tax-payer/evc/otp?gstr=gstr-1|gstr-3b`, `POST /gst/compliance/tax-payer/gstrs/gstr-1/{year}/{month}/file`, and `POST /gst/compliance/tax-payer/gstrs/gstr-3b/{year}/{month}/file` are enabled on our plan, and what onboarding/GSP approval is required for production activation.
> 2. The exact required request body (e.g. `chksum`/`sec_sum`, GSTR-3B `save` and `offset` prerequisites) and sample success/error/ARN response schemas for both endpoints.
> 3. Whether `evc/otp` and `.../file` are testable in `test-api.sandbox.co.in` with sandbox taxpayer credentials, along with OTP TTL, retry limits, and polling vs. webhook behaviour.
