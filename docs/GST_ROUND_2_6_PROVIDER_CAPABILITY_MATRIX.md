# SriLekh GST — Round 2.6 Provider Capability Matrix

**Primary Configured Gateway:** Sandbox by Quicko (`SANDBOX_CO_IN` via `SandboxGSTClient` / `QuickoSandboxProvider`), with `GSPProvider` (`apps/gst/services/providers/gsp_provider.py`) and `MockGSTProvider` for testing.  
**Allowed Statuses:** `VERIFIED`, `DOCUMENTED BUT NOT TESTED`, `NOT AVAILABLE`, `NOT ENTITLED`, `NOT VERIFIED`.

---

| Capability | API Documented | Account Entitlement Confirmed | Sandbox Tested | Production Authorization | Source / Documentation Reference |
|---|---|---|---|---|---|
| GSTIN lookup | **VERIFIED** | **NOT VERIFIED** | **VERIFIED** (mocked/CI) | **NOT VERIFIED** | `SandboxGSTClient.search_taxpayer` (`GET /gst/compliance/tax-payer/search`) |
| GST Portal authentication (OTP) | **VERIFIED** | **NOT VERIFIED** | **VERIFIED** (mocked/CI) | **NOT VERIFIED** | `SandboxGSTClient.request_taxpayer_otp`, `verify_taxpayer_otp`, `refresh_taxpayer_session` |
| GSTR-1 preparation | **VERIFIED** | N/A (local engine) | **VERIFIED** | N/A (local engine) | `GSTReturnsService.prepare_gstr1` + `GSTRReportService.generate_gstr1` |
| GSTR-1 upload/save | **VERIFIED** | **NOT VERIFIED** | **VERIFIED** (mocked/CI) | **NOT VERIFIED** | `SandboxGSTClient.save_gstr1` (`POST /gst/compliance/tax-payer/gstrs/gstr-1/{year}/{month}` & `/new-proceed?is_nil=Y`) |
| GSTR-1 validation | **VERIFIED** | N/A (local engine) | **VERIFIED** | N/A (local engine) | `GSTValidationService` + `payload_validator.py` |
| GSTR-1 final filing (`RETFILE`) | **DOCUMENTED BUT NOT TESTED** | **NOT ENTITLED** | **NOT VERIFIED** | **NOT VERIFIED** | Sandbox.co.in docs (`POST /gst/compliance/tax-payer/gstrs/gstr-1/{year}/{month}/file`); blocked in `QuickoSandboxProvider.file_gstr1` (`LiveFilingProhibitedError`) & `GST_ENABLE_LIVE_EVC_FILING=False` |
| GSTR-3B preparation | **VERIFIED** | N/A (local engine) | **VERIFIED** | N/A (local engine) | `GSTReturnsService.prepare_gstr3b` + `apply_gstr3b_overrides` + `GSTR3BEditor` |
| GSTR-3B validation | **VERIFIED** | N/A (local engine) | **VERIFIED** | N/A (local engine) | `apply_gstr3b_overrides` validation + Rule 88A set-off |
| GSTR-3B final filing (`RETFILE`) | **DOCUMENTED BUT NOT TESTED** | **NOT ENTITLED** | **NOT VERIFIED** | **NOT VERIFIED** | Sandbox.co.in docs (`POST /gst/compliance/tax-payer/gstrs/gstr-3b/{year}/{month}/file`); blocked in `QuickoSandboxProvider.file_gstr3b` (`LiveFilingProhibitedError`) & `GST_ENABLE_LIVE_EVC_FILING=False` |
| EVC initiation | **DOCUMENTED BUT NOT TESTED** | **NOT ENTITLED** | **NOT VERIFIED** | **NOT VERIFIED** | Sandbox.co.in docs (`POST /gst/compliance/tax-payer/evc/otp?gstr=gstr-1|gstr-3b` with `{"pan": "<SIGNATORY_PAN>"}`); gated behind `GST_ENABLE_LIVE_EVC_FILING` |
| EVC verification | **DOCUMENTED BUT NOT TESTED** | **NOT ENTITLED** | **NOT VERIFIED** | **NOT VERIFIED** | Sandbox.co.in docs (OTP passed with PAN to `.../file` endpoint); gated behind `GST_ENABLE_LIVE_EVC_FILING` |
| DSC signing | **NOT AVAILABLE** | **NOT AVAILABLE** | **NOT AVAILABLE** | **NOT AVAILABLE** | Sandbox.co.in headless cloud APIs do not support hardware USB-token (`emSigner`) DSC signing; DSC-mandated entities (Companies/LLPs) must use `services.gst.gov.in` |
| ARN retrieval | **DOCUMENTED BUT NOT TESTED** | **NOT ENTITLED** | **VERIFIED** (mocked/CI) | **NOT VERIFIED** | `SandboxGSTClient.get_gstr_status` (`GET /gst/compliance/tax-payer/gstrs/{year}/{month}/status`) & `.../file` response |
| Filing status reconciliation | **VERIFIED** | **NOT VERIFIED** | **VERIFIED** (mocked/CI) | **NOT VERIFIED** | `GSTReturnFilingService.reconcile_operation_status` + `GSTPortalService` status check |
