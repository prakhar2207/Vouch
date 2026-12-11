# SriLekh GST — Unified Workspace Implementation Summary

**Baseline SHA:** `d0149d8`  
**Feature Branch:** `feat/gst-unified-workspace`

## 1. Unified Canonical Workspace (`/gst`)
- Replaced the split `/gst` vs `/gst/returns` experience with one unified workspace in `frontend/src/app/gst/page.tsx`.
- **Shared Header** (single instance across all sections):
  - Workspace title, active company, GSTIN/registration selector (`filing_frequency` & `taxpayer_type`), Financial Year selector, Return Period selector (Monthly `YYYY-MM` or Quarterly `Q1`–`Q4` for `QRMP`), and live GST Portal connection badge.
- **7 Unified Sections**:
  1. `Overview`: Live Electronic Credit Ledger (`PortalCreditLedgerCard`), registration/portal/GSTR-1/GSTR-3B/ITC statuses, upcoming deadlines (scheme-aware), clickable pending actions, and primary **Prepare GST Return** CTA.
  2. `Returns`: Applicability-aware return cards (`GSTR1`, `GSTR3B`, `GSTR2B`, `GSTR9`, or `CMP08` for Composition) with canonical status badges and dedicated workflows:
     - **GSTR-1**: Pre-filing exceptions, JSON export, Direct GST Portal Upload modal (OTP + Regular/Nil upload), and `Mark Period as Filed`.
     - **GSTR-3B**: Interactive `GSTR3BEditor` (`frontend/src/components/gst/GSTR3BEditor.tsx`) with Table 3.1, 3.1.1, 3.2, 4, 5, 5.1, Rule 88A Table 6 set-off, baseline vs override separation, Save Draft, Reset to Books, Preview modal, Official JSON export, and manual portal filing disclosure.
     - **GSTR-9**: Labeled **Report Only • Not a Filing Form** with no File button.
  3. `ITC & Reconciliation`: `PortalCreditLedgerCard`, GSTR-2B sync & 11-category reconciliation table, Accept action, and link to `/gst/itc-shield`.
  4. `E-Invoice`: Recent IRN lifecycle records & link to Sales Invoices.
  5. `E-Way Bill`: Recent E-Way Bill records & link to Sales Invoices.
  6. `GST Registration`: Embedded `GSTRegistrationsView` for multi-GSTIN management & verification.
  7. `Reports & Audit Trail`: GSTIN Verifier + GST Compliance & API Audit Trail.
- `/gst/returns` (`frontend/src/app/gst/returns/page.tsx`) now acts as a clean compatibility redirect to `/gst?tab=returns`, preserving existing bookmarks and query params.

## 2. Navigation & Dashboard Access
- `frontend/src/components/DashboardLayout.tsx`: Added top-level **GST** navigation item in the desktop bar (active on all `/gst*` routes), updated `More → GST & Statutory` to link to `/gst`, and added **GST Workspace** (`/gst`) to the mobile navigation drawer.
- `frontend/src/components/gst/DashboardGSTCard.tsx` + `frontend/src/app/dashboard/page.tsx`: Added the GST Overview card on the main dashboard showing GSTIN (or Setup CTA), Portal connection status, current period, GSTR-1/GSTR-3B/2B statuses, pending actions count, and **Open GST Workspace** button.

## 3. Backend Enhancements
- `apps/gst/services/returns_service.py`: Added `table_3_1_1` & `table_5_1` to `prepare_gstr3b`, scoped `GSTFilingRecord` lookup to `registration`, and added `apply_gstr3b_overrides` (non-negative validation, CGST/SGST parity warnings, Table 4 Net ITC & Rule 88A cash/setoff recalculation, and official JSON v1.4 rebuild).
- `apps/gst/views.py` & `apps/gst/urls.py`: Enhanced `GSTOverviewAPIView` with `active_registration`, `is_portal_connected`, `applicable_returns`, `upcoming_deadlines`, and `pending_actions`; enhanced `GSTR3BWorkspaceAPIView` to merge saved `GSTReturnWorkspace` overrides; added `GSTR3BDraftSaveAPIView` (`POST /api/v1/gst/returns/gstr3b/<company_id>/save-draft/`).
