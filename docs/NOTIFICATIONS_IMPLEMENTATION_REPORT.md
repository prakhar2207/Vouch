# Notifications Implementation Report — Round 2

## Revision and files

- Branch: `main`.
- Base SHA: `81aa9d73380865ac67c47d355b5b11990b56edaa`.
- Final implementation SHA: `bd345b40e087ac30cba380c536fabcba1a0f3bbc`.
- Changed files: `apps/notifications/models.py`, `services.py`, `tasks.py`, `views.py`, `urls.py`; migrations `0005_tenant_identity_and_delivery.py` and `0006_push_delivery_sending_state.py`; producer updates in `apps/accounting/services/edi_service.py`, `apps/accounting/services/integrity_engine.py`, `apps/gst/services/reconciliation_service.py`, and `apps/payments/services/payment_notification_service.py`; `config/settings.py`; and `frontend/src/components/NotificationBell.tsx`.

## Remediated findings

| Severity | Finding | Result |
| --- | --- | --- |
| High | Notification rows were not tenant-scoped and notification/read APIs did not enforce a company boundary. | Company field, active membership resolution, exact user/company querysets, scoped unread/read/dismiss and 404 for inaccessible IDs. |
| High | Repeated processing could create duplicate notices and had no database dedupe identity. | Event type/key plus conditional unique constraint on user/company/event key; service converges concurrent duplicates on the database constraint. |
| High | Push was coupled to request processing and delivery results were not durable/retryable. | Persist-first in-app record, post-commit Celery dispatch, per-subscription delivery model, bounded retry/backoff and sweeper. |
| Medium | Missing or inconsistent VAPID configuration and expired endpoints were not actionable. | Key consistency validation, durable failure states, sanitized errors and safe subscription deactivation. |
| Medium | Read/dismiss could be confused with resolving the underlying issue. | User resolve API is rejected; Books Health source resolution marks associated alerts resolved. Dismissal leaves `resolved_at` unset. |
| Medium | Books Health alerts could repeat on each poll or fail to track severity/resolution. | Stable finding event key; first critical/warning and severity escalation notify; authoritative scan resolves stale finding alerts. |

## Tests executed

- `manage.py test apps.protocol.test_round2_security apps.notifications.test_round2_reliability --settings=config.round2_sqlite_migrations --verbosity=1`: 14 tests passed, 1 PostgreSQL-only test skipped. Full Django migration graph ran on isolated SQLite `:memory:`; no shared DB was used.
- The same targeted suite previously passed under SQLite syncdb mode. Repeated with the real migration graph to verify migration compatibility after the schema changes.
- `manage.py check --settings=config.round2_sqlite_settings`: passed.
- `manage.py makemigrations --check --dry-run --settings=config.round2_sqlite_settings`: no changes detected.
- Frontend `npm test -- --run`: 68 passed, 0 failed. Repeated because NotificationBell changed.
- Frontend `npm run build`: passed. Repeated because NotificationBell changed.
- Python `compileall` passed for touched Python modules before final view/QR edits; those final edits were exercised through the migration-backed Django test suite.
- `git diff --check`: scoped Round 2 changes are clean; pre-existing unrelated billing whitespace was excluded from Round 2 review.

## Data, external channels and limits

- No production or staging migration was applied. The configured remote PostgreSQL endpoint was inaccessible from this environment; local PostgreSQL was not listening.
- The one concurrency test is explicitly PostgreSQL-only and was skipped. There is no PostgreSQL evidence for row locks, concurrent duplicate events or uniqueness races.
- Web Push provider was mocked. No actual browser push delivery was verified.
- No staging deployment, external EDI counterparty exchange or authenticated external acknowledgement was verified.
- Existing NULL-company historical notifications remain stored and are hidden from tenant-scoped APIs pending safe classification.
- Dedicated bank/inventory alert producers were not added; applicable detected discrepancies feed Books Health alerts.

## Verdict

**Notifications verdict: CONDITIONAL PASS for local implementation behavior; FAIL against the strict acceptance gate until PostgreSQL concurrency/tenant tests pass.** Persistent in-app behavior, source event integration, push retry and tenant checks passed local SQLite/mocked coverage. Staging and real push delivery remain NOT VERIFIED.
