# SriLekh GST — Return Capability Matrix

**Baseline SHA:** `d0149d8`  
**Feature Branch:** `feat/gst-unified-workspace`

| Return | Prepare | Editable | Validate | Save Draft | Submit / API | ARN / Filing Status | Rating |
|---|---|---|---|---|---|---|---|
| **GSTR-1** | Yes (`prepare_gstr1`, `GSTWorkspaceService`) | No (compiled from posted Sales/Notes) | Yes (`validate_period_vouchers`, `GSTRPreFilingExceptionsAPIView`) | Yes (`GSTReturnWorkspace`) | Yes (`POST /api/v1/gst/portal/upload-gstr1/` — Regular & Nil `is_nil=Y`) | Reference ID tracked (`SUBMITTED`); `FILED` via portal EVC/DSC + `Mark Period as Filed` | **PASS** |
| **GSTR-3B** | Yes (`prepare_gstr3b` + Table 3.1, 3.1.1, 3.2, 4, 5, 5.1, Rule 88A Table 6) | Yes (`GSTR3BEditor` with baseline vs manual overrides) | Yes (non-negative validation, CGST/SGST parity warnings, reversal warnings) | Yes (`POST /api/v1/gst/returns/gstr3b/<company_id>/save-draft/` -> `GSTReturnWorkspace`) | **Not supported by provider** (JSON export + manual `services.gst.gov.in` filing) | Manual `Mark as Filed` (`GSTFilingRecord`), never faked as portal-filed | **CONDITIONAL PASS** *(direct API filing unsupported by gateway)* |
| **GSTR-9** | Annual Report only (`generate_gstr9_summary`) | No | No | No | **Not supported** | Report only — no File button | **CONDITIONAL PASS** *(annual summary report only)* |
| **GSTR-2B** | Import & Reconcile (`fetch_and_ingest_from_sandbox`, JSON/Excel upload) | Not a filing form | Yes (11-category matching & statutory ITC checks) | N/A | Sync from Sandbox (`POST .../gstr2b/sync/<company_id>/`) | Import batch & reconciliation status (`PROCESSED` / `EMPTY_SUCCESS` / `NOT_APPLICABLE`) | **PASS** |
| **CMP-08** *(Composition)* | **Not supported** | No | No | No | No | Shown as `Not supported` when registration `taxpayer_type == COMPOSITION` | **UNSUPPORTED** *(explicitly gated)* |

## Provider & Security Notes
- Portal authentication uses OTP session tokens (`CompanyGSTConfig` / `GSTRegistration`), never stored in browser `localStorage` or frontend state.
- All return endpoints enforce `IsAuthenticated` + role permissions (`CanViewGST`, `CanPrepareGST`, `CanFileGST`, `CanReconcileGST`) and strict `company_id` tenant isolation.
- Editing a `FILED` GSTR-3B period is blocked server-side (`HTTP 400`).
