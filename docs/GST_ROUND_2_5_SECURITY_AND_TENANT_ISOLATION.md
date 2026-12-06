# SriLekh GST — Round 2.5 Security, Concurrency & Tenant Isolation Audit

---

## 1. Tenant & Registration Isolation

- **Company Boundary:** `GSTR3BWorkspaceAPIView` and `GSTR3BDraftSaveAPIView` resolve the company via `get_company_or_404(request.user, company_id)` enforcing `UserCompany` membership.
- **GSTIN Registration Boundary:** Both `GET` and `POST` views now return `HTTP 404` if an explicit `registration_id` is supplied that does not belong to `company` (eliminating silent fallback on `GET` to the primary GSTIN).
- **Multi-GSTIN Draft Isolation:** Verified by `test_registration_isolation_within_same_company` that draft overrides saved for `reg1` (`09AAACA1234A1Z5`) do not leak into `reg2` (`27AAACA1234A1Z8`) for the same company and period.
- **Protected Production Tenant:** All audit regression tests strictly target the dedicated sandbox company `Apex Belting & Industrial Store (Demo)` (`4e62863a-08f9-4e99-b0bd-64873acfdd33`) and never touch `Maa Annapurna Belting Store` (`5d2e5dea-ff86-4871-b2af-fe1c5a05c03c`).

---

## 2. Role-Based Access Control (RBAC) & Filing Lock

- Both GSTR-3B workspace read and draft save require `[IsAuthenticated, CanPrepareGST]`.
- Read-only `VIEWER` users are blocked from saving drafts (`403 Forbidden`) and the UI suppresses edit/save/reset/mark-filed controls when `isReadOnly` is true.
- Once a period is marked `FILED` in `GSTFilingRecord`, `GSTR3BDraftSaveAPIView` rejects draft edits with `400 Bad Request` (`test_filed_gstr3b_locks_draft_edits`).

---

## 3. Input Validation, Optimistic Concurrency & Audit Trail

- **Strict Schema Validation:** `apply_gstr3b_overrides` rejects unknown top-level table keys, unknown nested field keys, non-object sections, invalid numeric strings, and negative values with `ValidationError` (`HTTP 400`).
- **Optimistic Concurrency Control (OCC):** `GSTR3BDraftSaveAPIView` wraps workspace updates in `transaction.atomic()` with `select_for_update()` and compares `expected_updated_at` against `ws.updated_at.isoformat()`, returning `HTTP 409 Conflict` (`code: "CONFLICT"`) when a stale session attempts to overwrite a newer draft.
- **Audit Logging:** Every draft save and reset records `GSTR3B_DRAFT_SAVED` or `GSTR3B_DRAFT_RESET` via `GSTAuditService.log_action` in `GSTAuditLog`.
- **UI Safeguards:** `GSTR3BEditor` tracks `isDirty`, warns on `beforeunload`, requires confirmation before `Reset to Books` and `Mark as Filed`, and blocks official JSON export while unsaved edits or blocking validation errors exist.

---

## 4. Portal Status Truthfulness

- `/gst` (`frontend/src/app/gst/page.tsx`) separates `GSTFilingRecord.status === "FILED"` from `status === "SUBMITTED"`, displaying `"Submitted • Pending Portal EVC"` rather than `"Filed / Submitted"` when EVC/DSC sign-off on `services.gst.gov.in` is still pending.
