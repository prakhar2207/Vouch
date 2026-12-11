# SriLekh GST — Round 2.5 Accounting & Compliance Validation

**Scope:** `apps/gst/services/returns_service.py` (`prepare_gstr1`, `prepare_gstr3b`, `apply_gstr3b_overrides`, `build_official_gstr3b_json`), `apps/gst/views.py` (`GSTR3BWorkspaceAPIView`, `GSTR3BDraftSaveAPIView`), and `frontend/src/components/gst/GSTR3BEditor.tsx`.

---

## 1. GSTR-3B Table-by-Table Accounting Verification

| Table | Section | Source & Calculation | Status |
|---|---|---|---|
| **Table 3.1(a)** | Outward taxable supplies | Derived from `prepare_gstr1` net taxable supplies minus `nil_amt + expt_amt` (nil/exempt supplies). Credit notes (`CREDIT_NOTE` with tax) reduce net taxable value, CGST, SGST, and IGST. Cancelled/non-posted vouchers are excluded. | **PASS** (after R2.5-3 fix) |
| **Table 3.1(b)** | Zero-rated supplies | Export invoices (`EXPWP`/`EXPWOP`). | **PASS** |
| **Table 3.1(c)** | Nil-rated & exempted | 0%-rate outward supplies tracked in `nil_exempt_supplies` and no longer double-counted in Table 3.1(a). | **PASS** (after R2.5-3 fix) |
| **Table 3.1(d)** | Inward RCM supplies | Purchase vouchers with `is_reverse_charge=True`, separated from outward supplies; tax payable in cash (`rcm_cash_liability`). | **PASS** |
| **Table 3.1.1** | E-Commerce Operator (Sec 9(5) & Sec 52) | Editable in `GSTR3BEditor` and mapped to `official_gstr3b_json.eco_dtls` (`eco_sup` & `eco_reg_sup`). Sec 9(5) tax flows into cash liability. | **PASS** (after R2.5-2 fix) |
| **Table 3.2** | Inter-state supplies to Unregistered, Composition, UIN | Unregistered POS breakdown populated from outward inter-state unregistered supplies; Composition & UIN `details` arrays and summary values now map to `inter_sup.comp_details` and `inter_sup.uin_details`. | **PASS** (after R2.5-2 fix) |
| **Table 4** | Eligible ITC, Reversals (4(B)), Net ITC | `net_itc_available = max(0, sum(4(A)) - sum(4(B)))`. Warning emitted if reversals exceed available ITC. `itc_rev.rule42_43` in `official_gstr3b_json` now reflects `as_per_rules_38_42_43_sec_17_5` edits. | **PASS** (after R2.5-1 fix) |
| **Table 5** | Inward nil/exempt & non-GST | 0%-rate purchase vouchers mapped to `inward_nil_exempt.intrastate`; editable and exported in `inward_sup`. | **PASS** |
| **Table 5.1** | Interest & Late Fee | Editable per head; added directly to net cash payable (`tax_payable.breakdown.interest_and_late_fee`) and `official_gstr3b_json.intr_ltfee`. | **PASS** |
| **Table 6 / Rule 88A** | ITC Set-Off Waterfall | `calculate_rule88a_setoff` exhausts IGST credit against IGST -> CGST/SGST before utilizing CGST/SGST credits; RCM, ECO 9(5), and Interest/Late Fee are never offset by ITC and remain cash-only. | **PASS** |

---

## 2. Mandatory Scenarios Tested in Automated Suite

Covered by `GSTUnifiedWorkspaceAPITests`, `GSTUnifiedWorkspaceAuditRegressionTests` (`apps/gst/tests_unified_workspace.py`), and `GSTRound2ComplianceTests` (`apps/gst/tests_round2_compliance.py`):

- Intra-state taxable sales (CGST + SGST) and Inter-state taxable sales (IGST)
- Sales Credit Note (`CREDIT_NOTE`) netting against outward taxable value & tax
- Nil-rated / Exempt outward & inward supplies without double-counting
- Reverse Charge (`is_reverse_charge=True`) purchase liability & cash-only settlement
- Cancelled (`status='CANCELLED'`) and draft vouchers excluded from return totals
- Return period isolation (`082026` vs `092026`) and multi-GSTIN registration isolation
- Manual draft override recalculation, validation warnings/errors, and Reset to Books
