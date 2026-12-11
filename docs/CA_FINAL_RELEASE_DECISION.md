# CA Practice Management — Final Release Decision

## Decision: **CONDITIONAL GO** (Approved for Independent Human Review & Staging PostgreSQL Verification; **Do Not Merge or Deploy Yet**)

### Summary of Evidence
- **Backend CA Suite (`apps.ca_practice`, SQLite):** `Ran 29 tests in 99.487s — OK` (`0` failures, `0` errors, `0` skipped; `System check identified no issues`).
- **Frontend (`npx tsc --noEmit` & `npm test`):** `0` TypeScript errors; `87/87` tests passed across `13` suites.
- **Period Versioning Remediated:** Added `period_regime` (`OLD_ACT_ASSESSMENT_YEAR` vs `NEW_ACT_TAX_YEAR`, migration `0004_...`) so FY 2025–26 / AY 2026–27 cannot be confused with Tax Year 2026–27.

### Mandatory Blockers Before Production Merge
1. **PostgreSQL Certification:** Run `manage.py migrate ca_practice` (`0001`–`0004`) and `manage.py test apps.ca_practice` on an isolated PostgreSQL 16 test database (blocked locally because Docker daemon & local Postgres are not running).
2. **Form No. 26 Utility Schema:** Retain `2026.1-PROVISIONAL` / `REQUIRES_LEGAL_REVIEW` and keep electronic export/live filing disabled until the official ITD Form 26 JSON/XML utility schema is published.
3. **External Integrations:** Live ICAI, UDIN, and ITD e-Filing APIs remain unconfigured (`LIVE_NOT_CONFIGURED` / `RECORDED_UNVERIFIED`).
