# Delegated Accounting Data Access (Phase 2)

## Architecture

```mermaid
flowchart LR
    CA["Delegated CA Request"] --> Gate["CADelegatedAccessService.resolve_context"]
    Gate --> Auth["Authoritative Services"]
    Auth --> TB["ReportService.generate_trial_balance(company)"]
    Auth --> V["Voucher / Ledger / Product (company=ctx.company)"]
    Auth --> GST["GSTRReportService / GSTFilingRecord (company=ctx.company)"]
```

- **Single Authoritative Dataset:** Zero duplicate ledgers or CA-only copies of vouchers.
- **Trial Balance & Financial Statements:** Consumes `ReportService.generate_trial_balance(ctx.company, ...)` directly so CA View and Business View always match to the paisa.
- **No `UserCompany` Side Effects:** Delegated CA engagements never insert rows into `UserCompany`.
