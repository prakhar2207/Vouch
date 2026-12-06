# SriLekh GST — Round 2.6.1 Provider Capability Matrix (Sandbox.co.in / GSP)

**Allowed Statuses:** `DOCUMENTED`, `ENTITLEMENT CONFIRMED`, `SANDBOX VERIFIED`, `PRODUCTION VERIFIED`, `UNSUPPORTED`, `NOT VERIFIED`.

| Capability | Required Evidence | Result | Notes |
|---|---|---|---|
| EVC OTP request | Official provider contract (`POST /gst/compliance/tax-payer/evc/otp`) | **DOCUMENTED** | Implemented in `SandboxGSTClient.request_evc_otp`; live account entitlement not yet confirmed. |
| EVC OTP verification | Official provider contract (`otp` + `pan` in `.../file`) | **DOCUMENTED** | Implemented in `SandboxGSTClient.file_return_with_evc`; live sandbox OTP verification not executed. |
| GSTR-1 filing with EVC | Official provider contract (`POST /gst/compliance/tax-payer/gstrs/gstr-1/{year}/{month}/file`) | **DOCUMENTED** | Implemented behind `GST_ENABLE_LIVE_EVC_FILING=False`; live sandbox/prod not verified. |
| GSTR-3B filing with EVC | Official provider contract (`POST /gst/compliance/tax-payer/gstrs/gstr-3b/{year}/{month}/file`) | **DOCUMENTED** | Implemented behind `GST_ENABLE_LIVE_EVC_FILING=False`; GSTR-3B save/offset contract & entitlement require written confirmation. |
| GSTN acknowledgement | Provider/GSTN response contract | **NOT VERIFIED** | Mocked contract tested; live GSTN response not observed. |
| ARN retrieval | Provider/GSTN response contract (`arn` / `ack_num`) | **DOCUMENTED** | Validated via `is_genuine_arn` (`^[A-Z]{2}\d{13}$`); live response not observed. |
| Webhook or polling | Official provider contract (`GET /gstrs/{year}/{month}/status`) | **DOCUMENTED** | Polling implemented in `SandboxEVCProviderAdapter.get_filing_status`; webhook availability unconfirmed. |
| Sandbox access | Confirmed account access | **NOT VERIFIED** | No live Sandbox.co.in EVC/RETFILE test run executed in this environment. |
| Production access | Explicit provider entitlement | **NOT VERIFIED** | `GST_ENABLE_LIVE_EVC_FILING=False`; production GSP activation not confirmed. |
| USB-Token DSC (`emSigner`) | Hardware token signing | **UNSUPPORTED** | Headless cloud APIs do not support USB-token DSC; blocked with `400 DSC_UNAVAILABLE`. |
