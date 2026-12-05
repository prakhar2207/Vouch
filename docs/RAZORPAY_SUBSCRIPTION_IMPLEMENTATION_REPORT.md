# SriLekh — Razorpay Subscription Platform Implementation Report

## 1. Metadata
- **Branch**: `main`
- **Base Commit SHA**: `ffb48ff879eed27a36b2b13f38c83e8c393e7dc8`
- **Final Verdict**: **CONDITIONAL PASS** (Complete backend, frontend, migrations, unit/integration suite, and Razorpay test-mode Plan/Subscription/Cancel API roundtrip verified; `RAZORPAY_WEBHOOK_SECRET`, live Razorpay Dashboard webhook registration, and live credentials remain external owner actions).

---

## 2. Initial Audit Mapping (Existing vs. Implemented)

| Existing capability | Pre-change implementation | Action taken |
|---|---|---|
| One-time Orders checkout | `CheckoutCreateOrderAPIView` (`POST /v1/orders`) | Retained for backward compatibility |
| Payment verification | Order signature verification only | Extended with `verify_subscription_payment_signature` + `SubscriptionVerifyAPIView` |
| Subscription activation | `_activate_transaction_subscription_locked` | Adapted + added recurring `_record_subscription_charge_locked` |
| Razorpay webhooks | 4 events (`payment.captured`, `payment.failed`, `refund.processed`, `subscription.cancelled`) | Extended to all 10+ subscription lifecycle & invoice events with out-of-order guards |
| Recurring subscriptions | Not implemented | Implemented via `POST /v1/plans` & `POST /v1/subscriptions` |
| Automatic renewal | None | Integrated via `subscription.charged` webhook + hourly `reconcile_open_subscriptions_task` |
| Failed-payment recovery | None | Implemented `pending` (3-day grace) & `halted` recovery UI + webhooks |
| Plan changes | None | Implemented `PATCH /v1/subscriptions/:id`, `PlanChangeHistory`, UPI AutoPay restriction guard |
| Cancellation | Local DB status update only | Integrated with `POST /v1/subscriptions/:id/cancel` (`cancel_at_cycle_end` + immediate) |
| Billing history | `PaymentTransaction` list | Extended with `SubscriptionPeriod` cycle history & `PlanChangeHistory` |
| Invoices | `BillingInvoice` + PDF | Added row-lock numbering, `razorpay_invoice_id` dedup, and refund credit-note tracking |
| Entitlement enforcement | Active/cancelled check | Strengthened with trial, grace period, halted/paused suspension, and future-start checks |

---

## 3. Files Changed & Created

### Backend (`apps/billing` & `config`)
- `apps/billing/constants.py` — Multi-interval plan catalogue (12 plans: Annual, Monthly, Quarterly for Starter, Growth, Pro AI, Enterprise).
- `apps/billing/models.py` — Extended `SubscriptionPlan`, `Subscription`, `PaymentTransaction`, `BillingInvoice`, `WebhookEvent`; added `SubscriptionPeriod` and `PlanChangeHistory`.
- `apps/billing/migrations/0004_planchangehistory_subscriptionperiod_and_more.py` — Non-destructive additive schema migration.
- `apps/billing/services/razorpay_service.py` — Added `create_plan`, `fetch_plan`, `create_subscription`, `fetch_subscription`, `update_subscription`, `fetch_pending_update`, `cancel_scheduled_changes`, `cancel_subscription`, `pause_subscription`, `resume_subscription`, `fetch_payment`, `fetch_invoice`, `fetch_subscription_invoices`, `is_plan_change_supported`, `get_environment`.
- `apps/billing/services/entitlement_service.py` — Centralized access-policy state machine (`active`, `trial`, `grace_period`, `cancelled_prepaid`, `scheduled_future_start`, `halted`, `paused`, `expired`, `free`).
- `apps/billing/services/invoice_service.py` — Row-locked sequential invoice/credit-note numbering (`SL-INV-*`, `SL-CN-*`), `razorpay_invoice_id` idempotency, and refund reconciliation.
- `apps/billing/services/subscription_service.py` — Full recurring subscription lifecycle, webhook inbox processor, and Razorpay reconciliation engine.
- `apps/billing/serializers.py` — Added plan, period, plan-change, and recurring checkout/lifecycle serializers.
- `apps/billing/views.py` & `apps/billing/urls.py` — Added endpoints below.
- `apps/billing/tasks.py` & `config/settings.py` — Added `reconcile_open_subscriptions_task` on hourly Celery Beat schedule.
- `apps/billing/management/commands/sync_razorpay_plans.py` — Controlled CLI command to sync plans with Razorpay.
- `apps/billing/admin.py` — Registered `SubscriptionPeriod` and `PlanChangeHistory`.
- `apps/billing/tests.py` & `apps/billing/tests_subscriptions.py` — Updated & expanded test suite.

### Frontend (`frontend/src`)
- `frontend/src/lib/billing/razorpay-checkout.ts` — Supports both `subscription_id` and legacy `order_id` Razorpay Checkout.
- `frontend/src/lib/billing/razorpay-checkout.test.ts` — Added `subscription_id` checkout test.
- `frontend/src/components/public/PricingView.tsx` — Added Monthly / Quarterly / Annual switcher, mandate authorization notice, recurring `/subscriptions/create/` + `/subscriptions/verify/` checkout, and in-place plan change support.
- `frontend/src/components/billing/BillingSettingsView.tsx` — Added pending/halted recovery banners, scheduled plan change visibility & cancel, pause/resume, cancel at cycle end vs immediate, sync status button, and PWA pending-checkout recovery.

### Documentation (`docs/`)
- `docs/RAZORPAY_SUBSCRIPTION_ARCHITECTURE.md`
- `docs/RAZORPAY_SUBSCRIPTION_IMPLEMENTATION_REPORT.md`
- `docs/RAZORPAY_SUBSCRIPTION_TEST_REPORT.md`
- `docs/RAZORPAY_SUBSCRIPTION_LIVE_READINESS_CHECKLIST.md`

---

## 4. APIs Added / Modified
- `POST /api/v1/billing/subscriptions/create/` (`SubscriptionCreateAPIView`)
- `POST /api/v1/billing/subscriptions/verify/` (`SubscriptionVerifyAPIView`)
- `POST /api/v1/billing/subscriptions/change-plan/` (`SubscriptionChangePlanAPIView`)
- `POST /api/v1/billing/subscriptions/cancel-pending-change/` (`SubscriptionCancelPendingChangeAPIView`)
- `POST /api/v1/billing/subscriptions/pause/` (`SubscriptionPauseAPIView`)
- `POST /api/v1/billing/subscriptions/resume/` (`SubscriptionResumeAPIView`)
- `POST /api/v1/billing/subscriptions/reconcile/` (`SubscriptionReconcileAPIView`)
- `POST /api/v1/billing/subscription/cancel/` (extended with `cancel_at_cycle_end` and Razorpay gateway call)
- `GET /api/v1/billing/subscription/` (extended with `latest_subscription`, `periods`, `plan_changes`, and `entitlements` access state)

---

## 5. Known Limitations & External Dependencies
- `RAZORPAY_WEBHOOK_SECRET` is not set in local `.env`; live/staging webhook delivery requires configuring `RAZORPAY_WEBHOOK_SECRET` and registering `https://api.srilekh.com/api/v1/billing/webhooks/razorpay/` in Razorpay Dashboard.
- Interactive Checkout mandate completion (card 3DS / UPI AutoPay app approval) and live `rzp_live_*` charges require browser/UPI user interaction and production Razorpay Dashboard activation.
