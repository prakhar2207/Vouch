# Round 2.2 Integration Test Report

**Date:** 2026-12-06  
**Base HEAD:** `bd345b40e087ac30cba380c536fabcba1a0f3bbc`

## Executed

| Check | Result | Notes |
|---|---|---|
| Frontend test suite | PASS — 68 passed, 0 failed | Includes Books Health classification/counts and existing offline tenant isolation tests |
| Frontend TypeScript | PASS | `npx tsc --noEmit` |
| Focused backend SQLite suite | PASS — 16 tests | Handshake security, notification reliability, and employee finance-mutation denial |
| Canonical sync API regressions | PASS — 2 tests | Hash mismatch stays 400; valid hash without committed session is denied |
| Notification event-key migration/regression | PASS — 1 test rerun | Fresh SQLite migration and tenant event key test after final migration change |
| Migration model-state check | PASS — no changes detected | Django emitted a warning that configured Neon DNS could not resolve while checking remote migration history; no database migration was applied |
| PostgreSQL concurrency suite | NOT RUN | No reachable PostgreSQL test database; previous Round 2.1 report was not found |
| Browser/service-worker manual flow | NOT RUN | Automated type validation only |
| Valid committed EDI session to accounting voucher | NOT RUN | Missing-session bridge denial is covered separately; balanced voucher integration remains unverified |

The first backend invocation inherited configured PostgreSQL test environment and stalled during connection setup; it was interrupted before any test or migration ran. The successful backend run explicitly cleared test database URL overrides so Django used its isolated SQLite test database. That runner created and destroyed its temporary test database.

## Delta evidence

- Outsider EDI REJECTED transition: rejected; session unchanged. Participant rejection: accepted.
- Notification event key requires a tenant: service rejects missing company; database constraint rejects direct insert; equal keys in different companies create distinct events.
- Employee attempting to reject a Books Health finding: HTTP 403.
- Canonical transaction hash mismatch remains HTTP 400; valid hash without committed session now returns HTTP 403 `SESSION_REQUIRED`.
- Migration 0007 applies cleanly to a fresh SQLite test database, including legacy-key cleanup, the tenant key check constraint, and company cascade behavior.

## Limits

SQLite evidence does not prove PostgreSQL row-lock or concurrent uniqueness behavior. No production/staging APIs were called; no migrations were applied to a shared database; no push was sent to a real browser; no external EDI counterparty was contacted.
