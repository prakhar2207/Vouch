# Counterparty Reconciliation — Security Certification

## 1. Tenant & Role Isolation
- Every endpoint enforces `[IsAuthenticated, IsCompanyMember]` and scopes queries strictly via `get_authorized_company(request)`.
- Cross-tenant access to `detail`, `upload`, `exports`, `source-file`, `matches`, `discrepancies`, `finalize`, and `reopen` returns `403` or `404`.
- Write endpoints enforce `user_has_company_roles(request.user, company, ["ADMIN", "OWNER", "CA", "ACCOUNTANT"])`; `VIEWER` receives `403` on mutations.

## 2. File & Export Security
- **Upload Validation:** Extension allowlist (`.pdf`, `.xlsx`, `.csv`), 50 MB size cap, empty/corrupt file rejection, ZIP-bomb & path-traversal check (`validate_xlsx_zip_bytes`), binary signature check (`validate_csv_bytes`), `.xls` rejected cleanly.
- **Private Storage & Caching:** Uploaded files are stored under `MEDIA_ROOT/statement_reconciliations/<company_id>/<batch_id>/` and served only through `StatementSourceFileDownloadAPIView` with `Cache-Control: no-store, no-cache, must-revalidate, private` and audit logging.
- **Injection Neutralization:** Excel formula injection (`_safe_excel_cell`) and PDF `reportlab` XML markup injection (`xml_escape`) verified neutralized.

## 3. Verdict
**PASS.**
