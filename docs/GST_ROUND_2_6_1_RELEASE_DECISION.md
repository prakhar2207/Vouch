# SriLekh GST — Round 2.6.1 Release Decision

**Branch:** `feat/gst-unified-workspace` -> `feat/gst-evc-provider-certification`  
**Verified Code Commit:** `cfca1fba5e2637111f72723703260d6d3fa9c8e9`  
**CI Run:** `47677145075` (`Stage Verification CI` — all 3 jobs `success`)

---

## 1. Area-by-Area Certification Verdicts

| Area | Required Verdict | Basis |
|---|---|---|
| Adapter initialization | **PASS** | `SandboxEVCProviderAdapter` defaults cleanly in `GSTReturnFilingService`; dependency injection override preserved; unconfigured/missing-session states fail closed (`AUTHENTICATION_REQUIRED`). |
| Provider API contract | **PASS (mocked) / NOT VERIFIED (live)** | `POST /evc/otp`, `POST .../file`, and `GET .../status` contracts wired; `504` timeout maps to `RECONCILIATION_REQUIRED`; live Sandbox.co.in schema unverified against live API. |
| Provider account entitlement | **NOT CONFIRMED** | No written Sandbox.co.in entitlement or live EVC test credentials in this environment. |
| Sandbox OTP request | **NOT VERIFIED** | Mocked contract tested (`PASS`); live `test-api.sandbox.co.in` call not executed. |
| Sandbox OTP verification | **NOT VERIFIED** | Mocked contract tested (`PASS`); live `test-api.sandbox.co.in` call not executed. |
| GSTR-1 EVC filing | **NOT VERIFIED** | Code & lifecycle tested with mocks; `GST_ENABLE_LIVE_EVC_FILING=False` blocks live filing until entitlement confirmed. |
| GSTR-3B EVC filing | **NOT VERIFIED** | Code & lifecycle tested with mocks; `GST_ENABLE_LIVE_EVC_FILING=False` blocks live filing until entitlement confirmed. |
| ARN confirmation | **PASS (logic) / NOT VERIFIED (live)** | `is_genuine_arn` rejects synthetic `REF-*` and requires `^[A-Z]{2}\d{13}$`; live GSTN ARN response not observed. |
| Lifecycle integrity | **PASS** | `GSTFilingOperation` state machine, idempotency, expiry, retry limits, `504` -> `RECONCILIATION_REQUIRED`, and OTP redaction verified. |
| Tenant isolation | **PASS** | Company, registration, `VIEWER` RBAC, and guessed `operation_id` cross-tenant protections verified. |
| PostgreSQL concurrency | **PASS** | `50/50` tests passed on `PostgreSQL 16.16` in CI run `47677145075`, including concurrent EVC verification (`200` vs `409`). |
| Production readiness (live EVC) | **NOT READY** | Keep `GST_ENABLE_LIVE_EVC_FILING=False` until provider entitlement, sandbox certification, and staging EVC verification are complete. |

---

## 2. Final Recommendation

- **Overall Verdict:** **CONDITIONAL PASS** (Software integration, security, and PostgreSQL 16 concurrency are verified; live EVC filing remains safely disabled via `GST_ENABLE_LIVE_EVC_FILING=False` pending Sandbox.co.in entitlement & live sandbox verification).
- **What SriLekh Can Do Today:** Unified `/gst` workspace, GSTR-1 & editable GSTR-3B preparation, Rule 88A set-off, validation, draft OCC persistence, Official JSON export, Direct GST Portal Upload (GSTR-1), and `SUBMITTED` vs `FILED` tracking.
- **What Still Requires Provider Authorization:** Enabling `GST_ENABLE_LIVE_EVC_FILING=True` for in-app EVC OTP filing & live ARN confirmation.
