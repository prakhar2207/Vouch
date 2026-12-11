# SriLekh GST — Round 2.6.2 Provider Onboarding Handover (Sandbox.co.in / GSP)

---

## 1. 12-Point Provider Confirmation Matrix

| # | Question for Sandbox.co.in / GSP | Current Evidence Status |
|---|---|---|
| 1 | Is EVC OTP initiation (`POST /gst/compliance/tax-payer/evc/otp`) enabled for this account? | **Officially documented**; account entitlement **Not verified** |
| 2 | Is EVC OTP verification enabled? | **Officially documented**; **Not verified** |
| 3 | Is EVC-based GSTR-1 filing (`POST /gstrs/gstr-1/{year}/{month}/file`) supported? | **Officially documented**; **Not verified** |
| 4 | Is EVC-based GSTR-3B filing (`POST /gstrs/gstr-3b/{year}/{month}/file`) supported? | **Officially documented**; **Not verified** |
| 5 | What are the official sandbox endpoint paths (`test-api.sandbox.co.in`)? | **Officially documented**; sandbox availability **Not verified** |
| 6 | What are the exact required request/response schemas (`chksum`, `sec_sum`, GSTR-3B `save`/`offset`)? | Partially **Officially documented**; full payload schema **Not verified** |
| 7 | Does the provider support sandbox OTP delivery? | **Not verified** |
| 8 | Is a separate product subscription or GSP approval required? | **Not verified** |
| 9 | How is the final ARN returned (`arn` vs `ack_num`)? | **Officially documented**; live response **Not verified** |
| 10 | How is filing status reconciled after a timeout (`GET /gstrs/{year}/{month}/status`)? | **Officially documented**; live response **Not verified** |
| 11 | Are webhooks available for async filing acknowledgements? | **Not verified** |
| 12 | What production entitlement and onboarding requirements apply? | **Not verified** |

*(Note: USB-token DSC signing via `emSigner` is **Not supported** on headless cloud APIs; DSC-mandated entities must continue using `services.gst.gov.in`.)*

---

## 2. Ready-to-Send Support Email for Business Owner

> **To:** Sandbox.co.in Support (`support@sandbox.co.in`)  
> **Subject:** Written Confirmation Required: GST Compliance EVC & Return Filing Entitlement (`api.sandbox.co.in`)
>
> Hello Sandbox.co.in Team,
>
> We are integrating SriLekh ERP with Sandbox.co.in GST Compliance APIs (`v1.0.0`) for GSTR-1 and GSTR-3B preparation and EVC-based return filing. Before enabling live EVC filing in our staging/production environments, please confirm in writing for our account:
>
> 1. Whether `POST /gst/compliance/tax-payer/evc/otp?gstr=gstr-1|gstr-3b`, `POST /gst/compliance/tax-payer/gstrs/gstr-1/{year}/{month}/file`, and `POST /gst/compliance/tax-payer/gstrs/gstr-3b/{year}/{month}/file` are active on our current subscription/plan, or whether separate GSP/ASP onboarding approval is required.
> 2. Whether these endpoints are testable in `test-api.sandbox.co.in` with sandbox taxpayer credentials and simulated EVC OTPs.
> 3. The exact required request body (including `chksum`/`sec_sum` for GSTR-1 and `save`/`offset` prerequisites for GSTR-3B) and sample JSON responses (including `arn`, `status_cd`, OTP TTL, and retry limits).
> 4. Whether webhooks are supported for asynchronous filing confirmation or whether `GET /gst/compliance/tax-payer/gstrs/{year}/{month}/status?ref_id=...` polling is the authoritative reconciliation path.
>
> Thank you.
