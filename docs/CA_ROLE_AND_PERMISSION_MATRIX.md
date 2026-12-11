# CA Role & Permission Matrix

| Feature / Workflow | Company Owner / Admin | Company Accountant | Legacy `UserCompany(CA)` | Verified & Assigned CA | Platform Superuser (without CAProfile) |
|---|---|---|---|---|---|
| Bookkeeping, Vouchers, Ledgers, Inventory | Full (Company-scoped) | Full (Company-scoped) | Existing company role | Read-only (if scoped) | Break-glass / Admin only |
| GST Return Workflows (GSTR-1/3B) | Permitted (existing) | Permitted (existing) | Permitted (existing) | Permitted only if scoped | Denied on tenant prep |
| Approve / Revoke CA Engagement | **Yes** | No (`403`) | No (`403`) | No (`403`) | No (`403`) |
| Upload CA-Requested Documents | **Yes** | **Yes** | No | Reviews/Accepts | No |
| Form 26 / Legacy 3CD / ITR / TDS Prep | **No (`403`)** | **No (`403`)** | **No (`403`)** | **Yes** (+ CoP for signing) | **No (`403`)** |
| Taxpayer Acceptance of Finalized Tax Report | **Yes** (cannot edit report) | No | No | No | No |
