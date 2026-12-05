# SriLekh — Razorpay Subscriptions Live-Readiness Checklist

## 1. Environment & Credentials (Account Owner Action Required)
- [ ] **Razorpay Live API Keys**: Set `RAZORPAY_KEY_ID=rzp_live_...`, `RAZORPAY_KEY_SECRET=...`, and `RAZORPAY_ENVIRONMENT=live` in Render backend environment variables.
- [ ] **Frontend Public Key**: Set `NEXT_PUBLIC_RAZORPAY_KEY_ID=rzp_live_...` in Vercel frontend environment variables (matching backend `RAZORPAY_KEY_ID`).
- [ ] **Razorpay Webhook Secret**: Configure `RAZORPAY_WEBHOOK_SECRET` in Render backend environment variables matching the live webhook secret in Razorpay Dashboard *(currently unset in local `.env`)*.

## 2. Razorpay Dashboard Configuration
- [ ] **Subscriptions Feature Enabled**: Confirm Razorpay Subscriptions, UPI AutoPay, Cards (SI/Tokenisation), and eMandate are activated on the live merchant account.
- [ ] **Live Webhook URL**: Register `https://api.srilekh.com/api/v1/billing/webhooks/razorpay/`.
- [ ] **Subscribed Webhook Events**:
  - `subscription.authenticated`
  - `subscription.activated`
  - `subscription.charged`
  - `subscription.pending`
  - `subscription.halted`
  - `subscription.paused`
  - `subscription.resumed`
  - `subscription.cancelled`
  - `subscription.completed`
  - `subscription.updated`
  - `invoice.paid`
  - `payment.captured`
  - `payment.failed`
  - `refund.processed`

## 3. Database & Plan Synchronization
- [ ] **Apply Migration**: Run `python manage.py migrate billing` on production PostgreSQL (`0004_planchangehistory_subscriptionperiod_and_more`).
- [ ] **Sync Live Plans**: Run `python manage.py sync_razorpay_plans` using live credentials so `SubscriptionPlan.razorpay_plan_id` is populated for `razorpay_plan_environment='live'`.
- [ ] **Celery Worker & Beat**: Verify `reconcile-razorpay-subscriptions` task is active in Celery Beat.

## 4. Controlled Live Smoke Verification
- [ ] Verify `GET /api/v1/billing/plans/` returns all 12 active INR plans (Annual, Monthly, Quarterly).
- [ ] Execute 1 controlled live subscription checkout on a test/internal company workspace with explicit approval.
- [ ] Confirm webhook delivery in `WebhookEvent` (`signature_verified=True`, `processing_status='processed'`).
- [ ] Confirm `BillingInvoice` PDF generation and `SubscriptionPeriod` cycle #1 persistence.
- [ ] Cancel test subscription at cycle end and verify `POST /v1/subscriptions/:id/cancel` succeeded.
