# SriLekh GST — Round 2.6.1 EVC Implementation Audit

**Repository:** `prakhar2207/Vouch`  
**Branch:** `feat/gst-evc-provider-certification`  
**Verified Code Commit:** `cfca1fba5e2637111f72723703260d6d3fa9c8e9`  
**Baseline (`origin/main`):** `41e5b20674fc15837f7de511f5b6defcd1beff14`

---

## 1. Execution Path Traced

`FilingLifecyclePanel.tsx` -> `/api/v1/gst/filing/{initiate,verify-evc,reconcile}/<company_id>/` -> `GSTReturnFilingService` -> `SandboxEVCProviderAdapter` -> `SandboxGSTClient.{request_evc_otp,file_return_with_evc,get_gstr_status}` -> `GSTFilingOperation` + `GSTFilingRecord` + `GSTAuditLog`.

---

## 2. Phase A Audit Findings & Remediations Applied

| Defect | Severity | Root Cause Found in `41e5b206` | Remediation in `cfca1fb` |
|---|---|---|---|
| **A1** — `504` Timeout Misclassified as `INVALID_EVC` | **P1** | `SandboxGSTClient.execute_request` catches `requests.Timeout` / `ConnectionError` and returns `{"success": False, "status_code": 504}`, which `SandboxEVCProviderAdapter.submit_evc_filing` returned as `code="INVALID_EVC"` instead of raising `TimeoutError`. | `SandboxEVCProviderAdapter.submit_evc_filing` now raises `TimeoutError` on `status_code in (502, 503, 504)` or `"timeout"` error strings, ensuring `verify_evc_and_file` transitions to `RECONCILIATION_REQUIRED`. |
| **A2** — Unvalidated Signatory PAN & Malformed Gateway Responses | **P2** | `SandboxEVCProviderAdapter` forwarded unvalidated PAN strings and assumed `res` / `res["data"]` were always `dict`s. | Added `PAN_PATTERN` (`^[A-Z]{5}\d{4}[A-Z]$`) validation (`INVALID_PAN`) and `isinstance(..., dict)` guards (`MALFORMED_RESPONSE` / `RECONCILIATION_REQUIRED`). |
| **A3** — `reconcile_operation_status` Skipped Live Adapter & `GSTFilingRecord` Sync | **P1** | When `provider_adapter=None`, `reconcile_operation_status` only updated `last_reconciled_at` locally and did not update `GSTFilingRecord` or `GSTReturnWorkspace` on `FILED` reconciliation. | Wired `SandboxEVCProviderAdapter` when `GST_ENABLE_LIVE_EVC_FILING=True` and `provider_operation_ref` is present, and synced `GSTFilingRecord` + `GSTReturnWorkspace` on genuine `FILED` ARN confirmation. |
| **A4** — `submit_evc_filing` Payload Parameter | **P2** | `SandboxEVCProviderAdapter.submit_evc_filing` omitted `payload` parameter when calling `file_return_with_evc`. | Added optional `payload` forwarding to `file_return_with_evc`. |

---

## 3. Feature Flag & Secret Hygiene

- `GST_ENABLE_LIVE_EVC_FILING` remains `False` by default.
- OTPs are never stored in `GSTFilingOperation`, `GSTFilingRecord`, or `GSTAuditLog` (`redact_sensitive_payload` + explicit audit omission).
- Synthetic ARNs (`REF-...`) and HTTP 200 without genuine `^[A-Z]{2}\d{13}$` ARN never mark a return `FILED`.
