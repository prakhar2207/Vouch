# SriLekh Round 2.2 Final Certification

**Date:** 2026-12-06  
**Repository:** Vouch  
**Branch:** `main`  
**HEAD:** `bd345b40e087ac30cba380c536fabcba1a0f3bbc`  
**Working tree:** source and report changes are uncommitted; existing billing changes and unrelated release documents remain untouched.

## Certification result: BLOCKED — NOT PRODUCTION CERTIFIED

The round closed three source-level gaps and added direct regression evidence:

1. EDI session rejection now requires a bound participant.
2. Canonical EDI accounting payloads cannot bridge without a committed, active, identity-bound session, matching transaction and matching parties.
3. Books Health corrective mutations require an OWNER, ADMIN, or CA company role.

Notifications now enforce company-scoped event keys at service and database level, log creation/deduplication and tenant denials, and carry company identity into push click navigation. Health and bell requests now discard stale tenant responses.

## Evidence

- Frontend: **68/68 tests passed**; TypeScript passed.
- Backend: **16 focused SQLite tests passed**, including the new EDI rejection, notification event-key, and finance-role regressions.
- Additional backend delta: **2 canonical sync API tests** and **1 post-migration notification event-key test** passed on SQLite.
- Migration model state: **no changes detected** beyond the authored migration; remote migration-history inspection warned that Neon DNS resolution failed.
- No PostgreSQL test was run. No migration was applied to a shared database.

The code-level regressions have targeted SQLite evidence, but PostgreSQL and the successful EDI-to-accounting path are mandatory release evidence for this security-sensitive work. Their absence blocks certification rather than being treated as a non-blocking condition.

## Previous findings and disposition

| Finding | Disposition |
|---|---|
| Round 2 category leakage concern | Current frontend predicates pass; persisted backend-to-UI fixture remains NOT VERIFIED |
| Round 2 tenant/session authorization concern | Current handshake tests and new outsider-reject regression pass on SQLite |
| Round 2.1 PostgreSQL findings | Prompt/report unavailable; claims cannot be independently confirmed or inherited |
| Older November EDI verification | Different historical code state; not accepted as Round 2.1 evidence |

## New findings and fixes

| Severity | Finding | Source and regression evidence |
|---|---|---|
| P1 | Outsider could reject because null actor side was accepted for an `either` transition | `apps/protocol/handshake_api.py`; `apps/protocol/test_round2_security.py` verifies outsider 403/state unchanged and participant success |
| P1 | Canonical bridge lacked committed handshake and party binding | `apps/protocol/views.py`; `apps/protocol/tests.py` checks hash mismatch and missing-session denial |
| P1 | Health corrective mutations lacked finance-role authorization | `apps/accounting/health_views.py`; employee denial in `apps/accounting/tests_accountant_trust.py` |
| P2 | Company-less notification keys could evade tenant-aware uniqueness | `apps/notifications/services.py`, `models.py`, migration 0007; regression in `test_round2_reliability.py` |
| P2 | Old tenant responses could repaint health/bell UI | Health page and bell use generation guards; TypeScript passes, browser race NOT VERIFIED |
| P2 | Push click omitted company context | `apps/notifications/tasks.py`, service worker, CompanyContext; TypeScript passes, browser flow NOT VERIFIED |

## Modified files in this round

- `apps/accounting/health_views.py`, `apps/accounting/tests_accountant_trust.py`
- `apps/notifications/models.py`, `services.py`, `tasks.py`, `views.py`, `test_round2_reliability.py`, migration `0007_event_key_requires_company.py`
- `apps/protocol/handshake_api.py`, `views.py`, `tests.py`, `test_round2_security.py`
- `frontend/src/app/health/page.tsx`, `frontend/src/app/sw.ts`, `frontend/src/components/NotificationBell.tsx`, `frontend/src/context/CompanyContext.tsx`
- Five Round 2.2 reports

Additional billing work appeared in the shared working tree during this round; it remains outside scope and was not modified by this work.

## Remaining gates

- PostgreSQL session-transition and notification-dedup concurrency tests.
- Database-to-API-to-render Books Health classification fixtures and accounting-table before/after integrity snapshot.
- Browser-level rapid company switching and real service-worker push click flow.
- A successful committed EDI session through bridge execution, verifying balanced debit/credit totals, GST/inventory handling, idempotency, rollback, and audit trail.
- Real external EDI partner connectivity and acknowledgement.

The Round 2.1 assignment and its actual report could not be located. Its claimed PostgreSQL evidence is therefore not carried forward. The older November EDI verification report refers to a different code state and is not treated as Round 2.1 evidence.

## Scope and release status

No Razorpay files were changed by this round. No push, deployment, external EDI transaction, or shared/prod migration was performed. The new migration `apps/notifications/migrations/0007_event_key_requires_company.py` is local and unapplied. Production certification is blocked by the remaining gates above.
