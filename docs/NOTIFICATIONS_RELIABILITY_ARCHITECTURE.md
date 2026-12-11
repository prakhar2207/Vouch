# Notifications Reliability Architecture — Round 2

## Revision

- Branch: `main`.
- Base SHA: `81aa9d73380865ac67c47d355b5b11990b56edaa`.
- Final implementation SHA: `bd345b40e087ac30cba380c536fabcba1a0f3bbc`.

## Event and delivery flow

```text
Business finding/event
    │ same database transaction
    ├── update/create tenant-scoped Notification (stable event key + unique constraint)
    └── transaction.on_commit → Celery push task (optional)
                                  │
                                  ├── per-notification/subscription delivery lease
                                  ├── sent / retry_pending / failed / expired
                                  └── bounded retries + scheduled recovery sweep

In-app API reads the persisted Notification independently of push permission or outcome.
```

`NotificationService.send_notification()` persists the in-app row first. The caller's business transaction controls commit; the push task is enqueued only after commit. Queue-enqueue failures are recorded for retry. No external push call blocks a payment, health scan or EDI request.

## Data model and tenant boundary

- `Notification`: recipient, nullable company for historical compatibility, event type/key, title/message, severity, category, related object, internal route, timestamps for read/resolved/dismissed, metadata, and aggregate push state.
- Unique constraint: `(user, company, event_key)` when event key is non-empty. This scopes dedupe per recipient and tenant while permitting unrelated event types/messages to repeat.
- `NotificationPushDelivery`: unique notification/subscription pair; per-subscription state, attempt count, retry/lease time, error and sent timestamp.
- `PushSubscription`: user-owned endpoint and keys plus `is_active`; invalid 404/410 endpoints are deactivated without deleting their evidence.
- List, unread count, read, dismiss and lifecycle lookups require the authenticated recipient and an active company membership. Explicit company headers are authorization-checked. Guessed IDs from another recipient/tenant return 404.
- Resolve is source-managed, not user-managed. Dismissal changes visibility only; it does not resolve the accounting/GST finding.
- Old notifications retain company `NULL` because historical tenant identity cannot safely be inferred. They are not deleted, but the tenant API does not expose unclassified records.

## Idempotent producers covered

| Producer | Event identity and behavior |
| --- | --- |
| Books Health | `books-health:<finding id>`; first warning/critical finding or escalation notifies active OWNER/ADMIN/CA recipients. Repeated report polls reuse the same event. When the authoritative scan resolves a finding, its notification gets `resolved_at`. |
| EDI inward request | `edi-inward-request:<request id>`; tenant-scoped request alert. |
| EDI signature failure, expiry and local COMMITTED | Stable session/tenant event keys. Commit message states that external receipt/acknowledgement is not established. |
| GST reconciliation reset | Company/GST registration/date key; only unresolved work produces the warning. |
| Payment success/failure | Payment-request, outcome and company keys; a successful outflow resolves the matching prior failure alert. |
| Bank/inventory/accounting checks | Existing Books Health detections cover applicable bank reconciliation, inventory and ledger findings through the Books Health producer. Dedicated independent event producers for every subsystem were not added in this round. |

## Push reliability

- Browser push remains optional; the persistent row survives denied permission, missing dependency/configuration, expired endpoint and provider error.
- Subscription create validates HTTPS endpoint and key shape; resubscribe reactivates; user deletion deactivates only that user's endpoint.
- VAPID P-256 private/public consistency is checked before delivery.
- Per-subscription attempts use bounded exponential backoff (30–300 seconds), max four attempts. Provider 400/401/403 are permanent failures. 404/410 deactivate the endpoint and mark delivery expired.
- A 60-second Celery beat sweep queues due notifications, recovers abandoned leases and marks exhausted leases failed.
- Failure status and sanitized reason are stored; logs carry notification/subscription correlation IDs without subscription secrets.
- Frontend foreground feedback, notification click routing, permission UX and prior unread-count behavior remain from Round 1; the Round 2 bell now parses company-scoped pagination and status fields.

## Migrations and rollback

- `apps/notifications/migrations/0005_tenant_identity_and_delivery.py`: additive notification fields and delivery table, company-aware uniqueness, subscription active flag.
- `apps/notifications/migrations/0006_push_delivery_sending_state.py`: adds the in-progress delivery lease state.
- Existing notifications and subscriptions are preserved. Existing notifications are not guessed into tenants.
- Rollback: prefer rolling back application code while leaving additive migrations in place. Reversing 0006 loses delivery-state enum values; reversing 0005 drops new event/lifecycle/delivery columns and delivery rows, so back up first and make that data-loss choice explicitly. No shared database migration was applied.

## Verification limits

SQLite migration-backed tests validate tenant scoping, event idempotency, lifecycle, mocked delivery success/failure, retry scheduling and endpoint expiry cleanup. PostgreSQL duplicate-event concurrency is not tested. No real browser push provider delivery or staging deployment occurred.
