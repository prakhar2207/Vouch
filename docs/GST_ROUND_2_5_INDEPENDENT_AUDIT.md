# SriLekh GST — Round 2.5 Independent Functional, Accounting & Compliance Audit

**Branch Audited:** `feat/gst-unified-workspace`  
**Initial Reported Commit:** `2bfdb354ef63777ede2898cabd0152c31460c71e`  
**Baseline (`origin/main`):** `d0149d830881b17ecebe078691b6b6e63c62324d`  
**Audit Scope:** Isolated worktree `B2B-gst-unified` (15 GST-only changed files in baseline commit; zero unrelated billing, Razorpay, Books Health, Notifications, or EDI changes).

---

## Executive Summary

An independent code, accounting, security, and end-to-end verification audit was conducted on the unified GST workspace (`/gst`, `/gst/returns` compatibility route, and `GSTR3BEditor`) and its Django backend (`GSTReturnsService`, `GSTR3BWorkspaceAPIView`, `GSTR3BDraftSaveAPIView`).

The baseline implementation (`2bfdb35`) had **6 material defects** (including 2 accounting/official-JSON parity defects, 1 HSN/GSTR-3B credit-note & nil-supply double-counting defect discovered during regression testing, 1 missing `GSTAuditService` import/concurrency guard, 1 GSTR-1 `SUBMITTED` vs `FILED` status conflation, and 1 frontend unsaved-changes/stale-state issue). All 6 defects were remediated on `feat/gst-unified-workspace` and covered by regression tests.

---

## Verified Findings & Remediations

| ID | Severity | Component | Defect Found | Remediation Applied |
|---|---|---|---|---|
| **R2.5-1** | **P1** | `apps/gst/services/returns_service.py` (`build_official_gstr3b_json`, `apply_gstr3b_overrides`) | Table 4(B)(1) reversal key mismatch: editor/overrides updated `as_per_rules_38_42_43_sec_17_5`, while `build_official_gstr3b_json` read `as_per_rules_42_43`, leaving `itc_elg.itc_rev.rule42_43` stale at baseline. | Updated `build_official_gstr3b_json` to read `as_per_rules_38_42_43_sec_17_5` (with `as_per_rules_42_43` fallback) and synced both keys in `apply_gstr3b_overrides`. |
| **R2.5-2** | **P1** | `apps/gst/services/returns_service.py` (`build_official_gstr3b_json`, `prepare_gstr3b`) | Official GSTR-3B JSON omitted `eco_dtls` (Table 3.1.1) and hardcoded `inter_sup.comp_details` / `uin_details` to `[]`; baseline `table_3_2` lacked `details: []` on Composition/UIN buckets and `build_official_gstr3b_json` checked `registered_supplies_via_eco` instead of `supplies_through_eco`. | Added `table_3_1_1` & `table_3_2` parameters to `build_official_gstr3b_json`, mapped `eco_dtls` (`eco_sup`, `eco_reg_sup`) and `comp_details`/`uin_details`, and added `details: []` to `table_3_2` baseline buckets. |
| **R2.5-3** | **P1** | `apps/gst/services/returns_service.py` (`prepare_gstr1`, `prepare_gstr3b`) | Discovered during regression testing: `hsn_summary_map` in `prepare_gstr1` added `CREDIT_NOTE` amounts positively instead of subtracting (`-1`), and `prepare_gstr3b` copied `s_summary["total_taxable_value"]` into Table 3.1(a) without excluding `nil_amt + expt_amt`, double-counting exempt/nil supplies in Table 3.1(a) and Table 3.1(c). | Applied `-1` sign for `CREDIT_NOTE` in `hsn_summary_map` (skipping tax-free commercial credit notes) and subtracted `nil_amt + expt_amt` when deriving `table_3_1.outward_taxable_supplies.taxable_value` in `prepare_gstr3b`. |
| **R2.5-4** | **P1** | `apps/gst/services/returns_service.py` & `apps/gst/views.py` (`GSTR3BDraftSaveAPIView`) | `apply_gstr3b_overrides` silently ignored unknown tables/fields; `GSTR3BDraftSaveAPIView` lacked `@transaction.atomic` + `select_for_update()` + `expected_updated_at` OCC check (`409 Conflict`), and `GSTAuditService` was not imported for `GSTR3B_DRAFT_SAVED` / `GSTR3B_DRAFT_RESET` logs. | Enforced strict schema validation (`ValidationError` -> HTTP 400) for unknown tables/fields/types; added atomic row locking + `expected_updated_at` HTTP 409 check; imported `GSTAuditService` and recorded draft save/reset audit logs. |
| **R2.5-5** | **P1** | `frontend/src/app/gst/page.tsx` | Treated GSTR-1 `status === "SUBMITTED"` as `isGstr1Filed = true` (`"Filed / Submitted"`), conflating portal upload pending EVC/DSC with completed filing. | Separated `isGstr1Filed` (`status === "FILED"`) from `isGstr1Submitted` (`status === "SUBMITTED"`), rendering distinct `"Filed"` vs `"Submitted • Pending Portal EVC"` vs `"Ready"` badges. |
| **R2.5-6** | **P2** | `frontend/src/components/gst/GSTR3BEditor.tsx`, `frontend/src/app/gst/page.tsx`, `frontend/src/lib/api/gst.ts` | Missing unsaved-edits tracking (`isDirty`), `beforeunload` guard, confirmation prompts on Reset/Mark-Filed, export guard on dirty/invalid drafts, and stale tab data cleanup on company/GSTIN switch. | Added `isDirty` badge + `beforeunload` warning, `expected_updated_at` forwarding, Reset/Mark-Filed `window.confirm` prompts, JSON export block on `isDirty` or invalid state, and state reset in `/gst` on `companyId`/`selectedRegId` change. |
