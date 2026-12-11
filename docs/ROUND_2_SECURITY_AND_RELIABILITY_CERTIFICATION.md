# Round 2 Security and Reliability Certification

## Revision

- Branch: `main`.
- Base SHA: `81aa9d73380865ac67c47d355b5b11990b56edaa`.
- Final implementation SHA: `bd345b40e087ac30cba380c536fabcba1a0f3bbc`.
- Push/deployment: none. No commit was pushed and no deployment was performed.
- Independent changes: pre-existing uncommitted billing files and billing migration were preserved and excluded from Round 2 changes.

## Verdicts

| Area | Verdict | Evidence summary |
| --- | --- | --- |
| EDI | **FAIL** | Hardened registered-device identity, authorization and replay path passed local two-company SQLite tests. Required PostgreSQL concurrency and bridge integration evidence did not run. |
| Notifications | **CONDITIONAL PASS** | Tenant-scoped model/API, unique event keys, Books Health and other producers, persisted in-app records and mocked push retry passed local coverage. Strict PostgreSQL concurrency gate remains unmet. |
| Books Health | **CONDITIONAL PASS** | Round 1 category normalization and duplicate overlay work were left intact; the prior 68-test suite and production build pass again. Round 2 alert-source integration itself has no dedicated service-level test. |

## Revision and migrations

- Base SHA: `81aa9d73380865ac67c47d355b5b11990b56edaa`.
- Final implementation SHA: `bd345b40e087ac30cba380c536fabcba1a0f3bbc`; the value identifies the Round 2 source revision. This documentation is delivered as a working-tree artifact after that source revision was recorded.
- Branch: `main`.
- New migrations: `apps/protocol/migrations/0007_tenant_identity_and_delivery.py`; `apps/notifications/migrations/0005_tenant_identity_and_delivery.py`; `apps/notifications/migrations/0006_push_delivery_sending_state.py`.
- Migration-backed focused tests ran on a disposable SQLite in-memory test database. No production/staging migration ran.

## Files changed

- EDI: `apps/protocol/handshake_api.py`, `apps/protocol/models.py`, `apps/protocol/urls.py`, `apps/protocol/views.py`, `apps/protocol/qr_bootstrap.py`, `apps/protocol/migrations/0007_tenant_identity_and_delivery.py`, `apps/protocol/test_round2_security.py`.
- Notification data and APIs: `apps/notifications/models.py`, `services.py`, `tasks.py`, `views.py`, `urls.py`, migrations 0005/0006, `apps/notifications/test_round2_reliability.py`.
- Producers/config/UI: `apps/accounting/services/edi_service.py`, `apps/accounting/services/integrity_engine.py`, `apps/gst/services/reconciliation_service.py`, `apps/payments/services/payment_notification_service.py`, `config/settings.py`, `frontend/src/components/NotificationBell.tsx`.
- Unrelated billing files were not included.

## Findings and severity

- **Critical EDI:** Client/context-derived identity and unbound session transitions. Fixed at the API boundary; historical unbound rows fail closed.
- **High EDI:** Missing cryptographic replay coupling and active-company/device revalidation. Added nonce uniqueness, signed actor/session/state binding, active membership checks, locking and expiry.
- **High notification:** Missing company scope and event idempotency. Added exact recipient/company scoping and database uniqueness.
- **High notification:** Push outcome could be lost or block business work. Added persistent delivery attempts, post-commit queueing, retry, permanent failure and expired endpoint handling.
- **Medium Books Health:** Repeated checks could repeat alerts or miss escalation/resolution. Added stable finding identity and source-managed lifecycle.

## Test and evidence ledger

| Evidence class | Result |
| --- | --- |
| Source inspection | EDI API, models, state machine, sync/bridge call path, devices/keys, notification model/services/views/tasks, frontend bell and current producers inspected. |
| Local automated tests | 14 focused backend tests passed on SQLite migration graph; 1 PostgreSQL concurrency test skipped. Frontend: 68/68 passed. |
| Django/schema checks | Django system check passed; makemigrations dry-run reported no changes; migration-backed test database upgraded successfully. |
| PostgreSQL integration | **Not verified.** Local PostgreSQL unavailable; configured remote was unreachable. No tests ran against shared remote DB. |
| Two-tenant security | Two and three local companies used for EDI identity, outsider, membership and notification tenant cases. This is SQLite unit/API evidence only. |
| Staging deployment | **Not performed / not verified.** |
| Browser push | **Mocked only.** No provider or browser delivery evidence. |
| Independent staging EDI participants | **Not performed / not verified.** |
| External EDI exchange/acknowledgement | **Not verified.** Local `COMMITTED` is not external delivery evidence. |
| Production deployment | **Not performed / not verified.** |

## Rollback and residual risk

Prefer code rollback with additive migrations left applied. Reversing the migrations drops newly added identity/delivery fields and per-subscription delivery records; back up before any reverse migration. No records were deleted or backfilled with guessed tenant identity. Legacy unbound EDI sessions remain inaccessible through the new route; legacy NULL-company notifications remain stored and are not exposed through tenant-scoped APIs.

The strict gates still require PostgreSQL concurrency, bridge authorization integration, broader lifecycle tests, staging evidence, actual provider/browser push evidence, and independently authenticated external EDI exchange before production certification.
