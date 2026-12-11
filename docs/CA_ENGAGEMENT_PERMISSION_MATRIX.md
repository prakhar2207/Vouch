# CA Engagement Permission Matrix (Phase 2)

| Capability | Default Scope | Owner / Admin Editable | Backend Enforcement |
|---|---|---|---|
| Read accounting records (COA, ledgers, trial balance, P&L, balance sheet, vouchers) | `can_view_accounting=True` | Yes | `CADelegatedAccessService(..., required_module='ACCOUNTING')` |
| Edit / delete / reverse original vouchers | `False` (locked) | No (always blocked) | `required_action` in `WRITE_VOUCHER` / `DELETE_RECORD` → `403` |
| Read inventory & stock summary | `can_view_inventory=True` | Yes | `required_module='INVENTORY'` |
| Read bank accounts & statements | `can_view_banking=False` | Yes | `required_module='BANKING'` |
| View source documents | `can_view_documents=False` | Yes | `required_module='DOCUMENTS_VIEW'` + `allowed_document_categories` |
| Download source documents | `can_download_documents=False` | Yes | `required_module='DOCUMENTS_DOWNLOAD'` + `CAEngagementAuditLog` |
| View GST data & filing history | `can_view_gst=False` | Yes | `required_module='GST_VIEW'` + `allowed_gstins` |
| Prepare GST returns | `can_prepare_gst_returns=False` | Yes | `required_module='GST_PREPARE'` |
| Initiate GST return submission | `can_submit_gst_returns=False` | Yes (distinct from prepare) | `required_module='GST_SUBMIT'` |
| Restricted direct tax (Form 26 / 3CD / ITR / TDS) | Not implemented | N/A (Phase 4) | Not exposed in Phase 2 |
