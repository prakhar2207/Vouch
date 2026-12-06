# SriLekh GST — Unified Workspace Audit Report

**Baseline SHA:** `d0149d8` (`origin/main`)  
**Feature Branch:** `feat/gst-unified-workspace`  
**Audit Date:** 2026-12-06

---

## 1. Pre-Consolidation Frontend Findings

Prior to consolidation, GST was fragmented across two competing routes:
1. `/gst` (`frontend/src/app/gst/page.tsx`) — "GST Compliance Center" with 6 tabs (`Overview`, `GSTR-1 Returns`, `GSTR-3B Summary`, `GSTR-2B Reconciliation`, `GSTIN Verifier`, `Audit Trail`).
   - Had broken URL paths in `frontend/src/lib/api/gst.ts` (fixed in `d0149d8`).
   - GSTR-3B was read-only; no GSTR-1 OTP upload modal; no E-Invoice / E-Way Bill / Registration tabs; no GSTR-9 view.
2. `/gst/returns` (`frontend/src/app/gst/returns/page.tsx`) — "GST Return & Compliance Center" with Monthly / QRMP / Annual tabs, `Direct GST Portal Return Upload` modal (OTP + Nil/Regular GSTR-1), GSTR-3B plain-English summary, GSTR-9 annual summary, pre-filing exceptions audit, and `Mark Period as Filed`.
   - Duplicated GSTR-1 and GSTR-3B summaries separately from `/gst`, had no GSTR-3B editing/drafting, and had no GSTR-2B reconciliation or multi-GSTIN management.
3. `DashboardLayout.tsx` & `dashboard/page.tsx`:
   - Desktop and mobile navigation only linked inside `More → GST & Statutory` to `/gst/returns` and `/gst/itc-shield`, with no top-level **GST** link and no link to `/gst`.
   - The main dashboard (`/dashboard`) had no GST compliance overview card.

---

## 2. Backend & Provider Audit

Inspected `apps/gst/urls.py`, `apps/gst/views.py`, `apps/gst/models.py`, `apps/gst/services/returns_service.py`, `apps/gst/services/workspace_service.py`, `apps/gst/services/gstr_report_service.py`, `apps/gst/services/gst_sandbox_service.py`, and `apps/gst/services/sandbox_client.py`.

### Verified Backend Engines
- **GSTR-1**: `GSTReturnsService.prepare_gstr1`, `GSTValidationService.validate_period_vouchers`, `GSTWorkspaceService`, `GSTRDirectPortalUploadGSTR1APIView` (`SandboxGSTClient.save_gstr1` supporting both regular `POST .../gstr-1/{year}/{month}` and Nil `POST .../gstr-1/{year}/{month}/new-proceed?is_nil=Y`).
- **GSTR-3B**: `GSTReturnsService.prepare_gstr3b` computes Table 3.1, Table 3.2, Table 4 (ITC available, Rule 37/37A/42/17(5) reversals, 4(D)(1) reclaims, 4(D)(2) ineligible), Table 5, Rule 88A waterfall set-off, and official JSON v1.4. Previously lacked an editable draft-save endpoint (`POST /api/v1/gst/returns/gstr3b/<company_id>/save-draft/`), which has now been implemented.
- **GSTR-2B & Electronic Credit Ledger**: `GSTReconciliationService.fetch_and_ingest_from_sandbox` (fixed nested `data.data.docdata` unwrapping), `ITCReconciliationService`, and `GSTPortalService.fetch_portal_itc_balance` (`GET /gst/compliance/tax-payer/ledgers/itc`).
- **GSTR-9**: `GSTRReportService.generate_gstr9_summary` is an annual book summary report only (no draft/validation/portal submission).
- **Provider Gaps**: Sandbox by Quicko (`SandboxGSTClient`) does **not** implement GSTR-3B save/offset/filing or GSTR-9 filing, and GSTR-1 final EVC/DSC sign-off (`.../file`) is completed on `services.gst.gov.in` after API upload.
