# SriLekh — Razorpay Recurring Subscription Architecture

## 1. Overview
SriLekh uses **Razorpay Plans (`POST /v1/plans`)** and **Razorpay Subscriptions (`POST /v1/subscriptions`)** as the authoritative recurring billing engine, while preserving backward compatibility for legacy one-time Razorpay Orders (`POST /v1/orders`) and administrative enterprise grants.

---

## 2. Subscription State Machine & Entitlement Access Policy

| Razorpay Gateway State | Local `Subscription.status` | `EntitlementService.access_state` | `has_paid_access` | Operational Interpretation |
|---|---|---|---|---|
| `created` | `created` | `free` | `False` | Subscription created; awaiting customer mandate authorization in Checkout |
| `authenticated` | `authenticated` | `scheduled_future_start` or `trial` | `False` (unless within `trial_end_at`) | Mandate authorized; billing `start_at` is in the future |
| `active` | `active` | `active` | `True` | Recurring subscription active until `current_period_end` |
| `pending` | `pending` | `grace_period` (or `grace_expired_suspended`) | `True` within `grace_until` (default 3 days) | Renewal charge failed; Razorpay smart retries in progress |
| `halted` | `halted` | `halted` | `False` | Retries exhausted; automatic collection stopped; customer action required |
| `paused` | `paused` | `paused` | `False` | Billing paused via Razorpay Pause API |
| `cancelled` | `cancelled` | `cancelled_prepaid` (if `cancel_at_cycle_end`) / `expired` | `True` until `current_period_end` if `ended_at` is null/future | No future renewals; prepaid access preserved until cycle end |
| `completed` | `completed` | `expired` | `False` | Configured `total_count` cycles completed |
| `expired` | `expired` | `expired` | `False` | Checkout authorization / `expire_by` deadline lapsed |

---

## 3. Webhook-First Durable Processing
Endpoint: `POST /api/v1/billing/webhooks/razorpay/`

1. **Raw Body Signature Verification**: Verifies `X-Razorpay-Signature` via `HMAC-SHA256(raw_body, RAZORPAY_WEBHOOK_SECRET)` without prior JSON reserialization.
2. **Durable Inbox (`WebhookEvent`)**: Stores `event_id` (`X-Razorpay-Event-Id` -> `payload.event_id` -> `sha256(raw_body)`), `event_type`, `razorpay_subscription_id`, `razorpay_payment_id`, and `processing_status`.
3. **Trusted Tenant Resolution**: Resolves `Subscription` by stored `razorpay_subscription_id` under `transaction.atomic()` + `select_for_update()`.
4. **Supported Events**:
   - `subscription.authenticated`
   - `subscription.activated`
   - `subscription.charged` (extends period once per `razorpay_payment_id` / `cycle_number`, creates `SubscriptionPeriod`, `PaymentTransaction`, and `BillingInvoice`)
   - `subscription.pending`
   - `subscription.halted`
   - `subscription.paused`
   - `subscription.resumed`
   - `subscription.cancelled`
   - `subscription.completed`
   - `subscription.expired`
   - `subscription.updated`
   - `invoice.paid`
   - `payment.captured`, `payment.failed`, `refund.processed`
5. **Out-of-Order & Replay Guards**:
   - Duplicate `event_id` returns `200 {"status": "ignored", "reason": "duplicate_event"}`.
   - Terminal `cancelled` / `completed` subscriptions are never reactivated by stale `activated` / `pending` events.
   - `payment.failed` never overwrites `captured` or `refunded` transactions.

---

## 4. Scheduled Reconciliation
Celery Beat task `apps.billing.tasks.reconcile_open_subscriptions_task` runs hourly (`3600s` in `CELERY_BEAT_SCHEDULE`) and calls `SubscriptionService.reconcile_open_subscriptions()`, fetching authoritative subscription & paid invoice records from Razorpay to repair missed or delayed webhooks idempotently without creating duplicate charges.

---

## 5. Payment Method Restrictions (India / RBI / NPCI)
- **Cards & eMandate (e-NACH)**: Support recurring charges, `PATCH /v1/subscriptions/:id` plan changes (`cycle_end` / `now`), and Pause/Resume.
- **UPI AutoPay**: Supported for Checkout mandate authorization (within NPCI limits), while in-place `PATCH` plan changes and Pause/Resume are blocked cleanly with explicit customer guidance (`RazorpayService.is_plan_change_supported`).
