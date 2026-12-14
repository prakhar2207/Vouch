# Counterparty Reconciliation — Storage Security Report

- **Private Access:** No public bucket ACL, no public URLs returned in API responses, no unbounded signed URLs. Every download goes through `StatementSourceFileDownloadAPIView` (`IsAuthenticated` + `IsCompanyMember` + `get_authorized_company`).
- **Path Traversal Prevention:** `_validate_rel_key` and `_disk_abs_path` reject `..`, leading `/`, null bytes, and paths escaping the configured storage root.
- **Integrity & Cache Protection:** SHA-256 verified on upload and every download (`409 Conflict` + `CHECKSUM_MISMATCH` on corruption); `Cache-Control: no-store, no-cache, must-revalidate, private` + `Pragma: no-cache`.
- **Logging:** Structured logs (`apps.accounting.statement_storage`) record batch/company IDs and backend only — never credentials, tokens, signed URLs, or statement contents.
