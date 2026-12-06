# SriLekh GST — Return Workflow Test Report

**Baseline SHA:** `d0149d8` (`origin/main`)  
**Feature Branch:** `feat/gst-unified-workspace`  
**Test Date:** 2026-12-06

---

## 1. Automated Backend Verification

| Suite | Scope | Result |
|---|---|---|
| `apps.gst.tests_unified_workspace` (3 tests) | `GSTOverviewAPIView` scheme adaptation (`MONTHLY`, `QRMP`, `COMPOSITION`), GSTR-3B baseline prefill excluding `DRAFT` vouchers, manual override persistence & Rule 88A recalculation, reset to baseline, negative-value rejection (`400`), `VIEWER` RBAC enforcement (`403`), cross-tenant isolation (`403`), and `FILED` lock enforcement (`400`). | **PASS (3/3)** |
| `apps.gst.tests_round2_4_7_gstr2b_sync` (15 tests) | GSTR-2B Sandbox sync, QRMP `FORM_NOT_APPLICABLE` handling, period-isolated ingestion, session reset notifications, and empty-statement handling. | **PASS (15/15)** |

**Total Backend Focused Run:** `Ran 18 tests in 6.449s — OK`.  
*(Note: Local test execution used Django's SQLite test database because no local PostgreSQL service is configured in `.env` on this workstation; PostgreSQL-specific verification remains pending CI/staging.)*

---

## 2. Automated Frontend Verification

| Check | Scope | Result |
|---|---|---|
| `node ./node_modules/typescript/bin/tsc --noEmit` | Full Next.js / TypeScript compilation across unified `/gst`, `GSTR3BEditor`, `DashboardGSTCard`, `PortalCreditLedgerCard`, `DashboardLayout`, `dashboard/page.tsx`, `/gst/returns` redirect, and `lib/api/gst.ts`. | **PASS (0 errors)** |
| `npm test` (9 suites, 66 tests) | All frontend unit & integration suites (sync, offline privacy, role capabilities, URL isolation, spreadsheets, health filters, MonthPicker, Razorpay wrapper). | **PASS (66/66)** |

---

## 3. Capability Ratings Summary

| Return | Status | Notes |
|---|---|---|
| **GSTR-1** | **PASS** | Preparation, validation, JSON export, and Direct Portal Upload (Regular + Nil) verified. |
| **GSTR-3B** | **CONDITIONAL PASS** | Editable preparation, draft save, Rule 88A recalculation, validation, preview, and JSON export verified. Direct GSTN GSTR-3B API submission is unsupported by Sandbox gateway and requires manual portal filing on `services.gst.gov.in`. |
| **GSTR-2B** | **PASS** | Portal sync, nested payload unwrapping, and 11-category reconciliation verified. |
| **GSTR-9** | **CONDITIONAL PASS** | Annual book summary report only; no File button or portal submission. |
| **CMP-08** | **NOT VERIFIED / UNSUPPORTED** | Explicitly marked `Not supported` for Composition registrations. |
