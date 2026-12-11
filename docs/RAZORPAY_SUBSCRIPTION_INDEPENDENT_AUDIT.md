# SriLekh — Razorpay Subscriptions Independent Source Audit (Updated Round 2)

## 1. Baseline & Scope
- **Repository**: `https://github.com/prakhar2207/Vouch`
- **Branch**: `main`
- **Base Commit**: `ffb48ff879eed27a36b2b13f38c83e8c393e7dc8`
- **Implementation Commit Reviewed**: `3297ba6f075adef053aa44d07983597b84fcc1eb` (`feat(billing): implement Razorpay Subscriptions recurring billing platform`)
- **Local HEAD**: `81aa9d73380865ac67c47d355b5b11990b56edaa` (`fix: classify health findings and improve notification delivery`; Round 1 remediations remain uncommitted in local working tree)
- **Staging Deployment Observed (`https://vouch-u3u7.onrender.com`)**:
  - `GET /api/v1/health/environment/` -> `environment: "staging"`, `commit: "dd1a7ca2"`, `database: "neondb_staging"` (`identity_fingerprint: "6f4741bdaaf4"`).
  - `GET /api/v1/billing/plans/` -> 4 plans (legacy catalog only).
  - `GET /api/v1/billing/subscriptions/create/` -> `404 Not Found`.
  - `neondb_staging` migrations: `billing.0001`–`0003` applied; `billing.0004` and `billing.0005` **not** applied.
- **Razorpay Test-Mode Environment (`rzp_test_...`)**:
  - `ENV: test` (`KEY_PREFIX: rzp_test_`).
  - `RAZORPAY_WEBHOOK_SECRET` in local `.env`: **not set** (`WH_SECRET_SET: False`).
  - `GET https://api.razorpay.com/v1/webhooks` -> `{"entity": "collection", "count": 0, "items": []}` (no Dashboard webhooks configured in test mode).

---

## 2. Source Audit Findings (Round 1 — All Remediated Locally)

### [P0 — CRITICAL — REMEDIATED] Fail-Open Subscription Checkout Verification
- **Location**: `apps/billing/services/subscription_service.py` — `SubscriptionService.verify_subscription_checkout()`
- **Original Defect**: Caught exceptions from `RazorpayService.fetch_payment()` and `RazorpayService.fetch_subscription()` and continued with locally assumed amount/status. Did not strictly validate payment-to-subscription linkage or `captured` status.
- **Status**: Remediated locally; **not yet deployed to staging (`dd1a7ca2`)**.

### [P1 — HIGH — REMEDIATED] Fixed-Duration Billing Period Arithmetic
- **Location**: `apps/billing/services/subscription_service.py` — `_compute_period_end()` and `_activate_transaction_subscription_locked()`
- **Original Defect**: Used `timedelta(days=30 * count)` and `timedelta(days=365 * count)`.
- **Status**: Remediated locally with calendar-aware `_add_calendar_months()`; **not yet deployed to staging**.

### [P1 — HIGH — REMEDIATED] Invoice Numbering Race Condition Under PostgreSQL Concurrency
- **Location**: `apps/billing/services/invoice_service.py` — `InvoiceService.generate_invoice_number()`
- **Original Defect**: `select_for_update()` on `BillingInvoice` locked zero rows when empty and did not serialize concurrent inserts under PostgreSQL `READ COMMITTED`.
- **Status**: Remediated locally with `InvoiceSequence` (`billing/migrations/0005_invoicesequence.py`); **not yet deployed to staging**.

### [P1 — HIGH — REMEDIATED] Authentication Payments Routed Through Recurring Charge Path
- **Location**: `apps/billing/services/subscription_service.py` — `verify_subscription_checkout()`, `_record_subscription_charge_locked()`
- **Original Defect**: `subscription_auth` transactions created a `paid` `SubscriptionPeriod(cycle_number=1)` and `BillingInvoice`, blocking the real Cycle #1 charge.
- **Status**: Remediated locally via `_record_subscription_auth_locked()`; **not yet deployed to staging**.

### [P1 — HIGH — REMEDIATED] Gateway Lifecycle & Out-of-Order Webhook Edge Cases
- **Location**: `apps/billing/services/subscription_service.py` & `apps/billing/views.py`
- **Original Defect**: Lifecycle methods did not validate returned gateway `id`/`status`; `subscription.cancelled` skipped `ended_at` updates on `cancel_at_cycle_end` subscriptions; `subscription.pending` lacked a `paid_count` out-of-order guard; `invoice.paid` ignored `quantity` and `billing_start`/`billing_end`.
- **Status**: Remediated locally; **not yet deployed to staging**.

### [P2 — VERIFIED] Pricing, Tax, Plan Sync & Entitlement Enforcement
- All 12 `APPROVED_PLANS` verified (`base_amount_paise + tax_amount_paise == total_amount_paise`, exact 18% GST).
- Backend feature/quota enforcement confirmed in `apps/analytics/views.py` (`RequiresFeature.enforce`) and `apps/accounting/ocr_views.py` (`EntitlementService.check_and_increment_usage`).

---

## 3. Round 2 External / Staging Blockers Discovered
1. **Staging Deployment Lag**: Staging (`https://vouch-u3u7.onrender.com`) is running `dd1a7ca2`, which predates both `3297ba6` and the Round 1 remediations.
2. **Webhook Configuration Missing**: Razorpay Test Mode has `0` webhooks configured (`GET /v1/webhooks` -> `count: 0`), and `RAZORPAY_WEBHOOK_SECRET` is unset in `.env`.
3. **Interactive Payment Submission Boundary**: Automated browser tooling cannot submit payment credentials in the Razorpay Checkout modal (`BLOCKED / PAYMENT_REQUIRED`); human test-card/UPI submission in Razorpay Checkout is required to complete mandate authentication and trigger Cycle #1.

---

## Round 3 — Controlled Staging Release & External Lifecycle Verification (Preflight)

- **Baseline Local SHA**: `main` at `81aa9d73380865ac67c47d355b5b11990b56edaa`
- **Deployed Staging SHA**: `dd1a7ca2` (`https://vouch-u3u7.onrender.com/api/v1/health/environment/`, `environment: "staging"`, `database: "neondb_staging"`, `identity_fingerprint: "6f4741bdaaf4"`, `is_isolated: true`)
- **Deployed Production SHA (Untouched)**: `3297ba6f` (`https://api.srilekh.com/api/v1/health/environment/`, `environment: "production"`, `database: "neondb"`, `identity_fingerprint: "1f2263fa6ab9"`, `is_isolated: true`)
- **Database Separation**: Confirmed — staging (`6f4741bdaaf4`) and production (`1f2263fa6ab9`) are distinct PostgreSQL databases.
- **Staging Migration Preflight (`neondb_staging`)**: `billing.0001`–`0003` applied; `billing.0004` and `billing.0005` pending. Existing staging records: `STAGING_SUBS: 1`, `STAGING_INVOICES: 0` (no historical invoice collisions).
- **Scoped Release Manifest (Billing + Docs Only)**:
  - `apps/billing/models.py`
  - `apps/billing/migrations/0005_invoicesequence.py`
  - `apps/billing/services/invoice_service.py`
  - `apps/billing/services/subscription_service.py`
  - `apps/billing/views.py`
  - `apps/billing/tests_subscriptions.py`
  - `docs/RAZORPAY_SUBSCRIPTION_INDEPENDENT_AUDIT.md`
  - `docs/RAZORPAY_SUBSCRIPTION_REMEDIATION_REPORT.md`
  - `docs/RAZORPAY_SUBSCRIPTION_CERTIFICATION_REPORT.md`
- **Excluded Unrelated Working-Tree Changes (Preserved Untouched)**:
  - `apps/accounting/services/edi_service.py`, `apps/accounting/services/integrity_engine.py`, `apps/gst/services/reconciliation_service.py`, `apps/notifications/*`, `apps/payments/*`, `apps/protocol/*`, `config/settings.py`, `config/round2_sqlite_migrations.py`, `frontend/src/components/NotificationBell.tsx`.
- **Gate Status**: Stopped at Human Approval Gate prior to `git commit`, `git push`, staging deployment, `neondb_staging` migration, webhook registration, and interactive Checkout submission.
