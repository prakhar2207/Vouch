# Round 2.2 Books Health Independent Audit

**Date:** 2026-12-06  
**Repository:** Vouch  
**Branch / base HEAD:** `main` / `bd345b40e087ac30cba380c536fabcba1a0f3bbc`

## Scope and recovered evidence

Reviewed the Round 2 implementation report and the current Books Health source. No Round 2.1 prompt or report could be found in the repository, adjacent worktrees, or available attachments; PostgreSQL claims therefore cannot be inherited. The working tree already contained unrelated Razorpay billing edits and release reports. Those were left untouched.

## Category classification

The primary frontend classification continues to use the backend category, with duplicate overlays represented separately. The focused frontend suite passed **68/68** tests, including negative inventory, bank reconciliation, duplicate bank/inventory overlays, category counts, search conjunction, malformed evidence, and empty categories. This confirms the current category filter behavior. A fresh database-to-serializer-to-rendered finding fixture was not run, so the complete data pipeline remains **NOT VERIFIED** in this round.

## Tenant switching and stale responses

The health page now increments a request generation on company change, aborts the prior health request, clears the prior report/diagnostic/preview state, and ignores responses from an obsolete generation. The explicit company header and query identifier remain attached to the report fetch. TypeScript validation passed. There is no component-level deferred-response test in this repository, so browser behavior under rapid company changes remains **NOT VERIFIED**.

## Accounting integrity and corrective actions

Read-only health scans call the integrity engine and do not invoke the finding-fix service. Existing Round 2 reports describe the scan as advisory, but no fresh before/after snapshot was taken for vouchers, ledger entries, inventory, GST, bank reconciliation, trial balance, P&L, or balance sheet. Those invariants remain **NOT VERIFIED** here.

Finding preview remains available to company members. Execute, reject, edit-and-execute, and reverse endpoints now require OWNER, ADMIN, or CA membership (or platform superuser), after resolving the authorized active company. A new employee-role API test passed with HTTP 403. Earlier Round 2 coverage is relied on for transactional/idempotent fix behavior; a new reversibility and concurrent duplicate-fix run was not performed.

## Finding register

| ID | Previous finding / concern | Current implementation and evidence | Status |
|---|---|---|---|
| BH-01 | GST / Bank & Cash tabs previously showed inventory warnings | Frontend category tests pass 68/68; end-to-end persisted finding flow not freshly exercised | PARTIALLY FIXED |
| BH-02 | Old-company report could overwrite the newly selected company | Generation fence, abort, and state reset added; TS passes; no component race test | PARTIALLY FIXED |
| BH-03 | Health scan must remain advisory | Source path inspected; no multi-table snapshot test this round | NOT VERIFIED |
| BH-04 | Corrective endpoints need finance authorization | Mutation role guard added; employee reject test returns 403 | FIXED |
| BH-05 | Fix history, reversal, idempotency, and concurrency | Prior Round 2 report only; no new transaction/concurrency run | NOT VERIFIED |

## Conclusion

Category rendering and mutation authorization have direct evidence. Full engine-to-UI classification, stale response behavior in a browser, and accounting-table immutability still need integration evidence before Books Health can be independently certified production-ready.
