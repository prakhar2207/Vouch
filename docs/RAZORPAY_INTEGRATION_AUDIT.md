# SriLekh — Razorpay Payment Gateway: Independent Integration Audit

**Audit Date:** 2026-12-05  
**Repository Branch:** `main`  
**Scope:** Django REST backend (`apps/billing`, `config/`) and Next.js frontend (`frontend/src/app/pricing`, `frontend/src/components/public/PricingView.tsx`, `frontend/src/components/billing/BillingSettingsView.tsx`, `frontend/src/lib/billing/razorpay-checkout.ts`, `frontend/next.config.ts`)  
**Verdict:** **TEST MODE ONLY**

---

## 1. Executive Summary & Architectural Reality

SriLekh's Razorpay integration lives exclusively in the isolated SaaS billing module (`apps/billing`) and pricing/billing frontend views, intentionally decoupled from double-entry tenant accounting ledgers (`Voucher`, `LedgerEntry`).  

**Crucial Architectural Clarification (One-Time Orders vs Recurring Subscriptions):**
- Although `SubscriptionPlan`, `Subscription`, `RazorpayService.verify_subscription_payment_signature`, and the `subscription.cancelled` webhook stub contain fields for Razorpay Subscriptions (`razorpay_subscription_id`, `razorpay_plan_id`, `next_billing_at`), **the active checkout flow creates one-time Razorpay Orders (`POST https://api.razorpay.com/v1/orders`)** via `RazorpayService.create_order()` (`apps/billing/services/razorpay_service.py`) and grants a fixed 365-day annual (or 30-day monthly) entitlement window (`current_period_end`).
- Automatic recurring billing (Razorpay Plans API, Razorpay Subscriptions API `POST /v1/subscriptions`, mandate authorization, recurring `subscription.charged` / `subscription.halted` / `subscription.pending` lifecycle handling, and scheduled expiry sweepers) is **NOT IMPLEMENTED**. Subscriptions do not auto-renew at period end without creating a new checkout order.

---

## 2. Inventory of Existing Implementation

| Layer | Component | Purpose |
|---|---|---|
| **SDK / Dependencies** | `requirements.txt` (`razorpay>=2.0.1`) | Official Razorpay Python SDK (`2.0.1`) installed in `venv` and system Python. |
| **Backend Config** | `config/settings.py` | Loads `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET`, `RAZORPAY_ENVIRONMENT` via `django-environ`. |
| **Models & Schema** | `apps/billing/models.py` (`0001_initial`, `0002_*`, `0003_*`) | `SubscriptionPlan`, `Subscription`, `PaymentTransaction`, `BillingInvoice`, `WebhookEvent`, `DailyUsageTracker`. |
| **Gateway Client** | `apps/billing/services/razorpay_service.py` | `RazorpayService`: client instantiation, order creation, SHA-256 HMAC verification (`verify_payment_signature`, `verify_webhook_signature`). |
| **Orchestration** | `apps/billing/services/subscription_service.py` | Order persistence, checkout verification, subscription activation, cancellation, webhook handling. |
| **Entitlements & Quotas** | `apps/billing/services/entitlement_service.py`, `apps/billing/permissions.py` | `RequiresFeature` (analytics gating in `apps/analytics/views.py`) and `DailyUsageTracker` (OCR gating in `apps/accounting/ocr_views.py`). |
| **Invoicing** | `apps/billing/services/invoice_service.py` | `SL-INV-{YYYYMM}-{seq}` sequential SaaS invoice records and ReportLab PDF generation (`CGST 9% + SGST 9%` for state code `09`; `IGST 18%` otherwise). |
| **REST Endpoints** | `apps/billing/urls.py`, `apps/billing/views.py` | `/api/v1/billing/plans/`, `/checkout/create-order/`, `/checkout/verify/`, `/subscription/`, `/subscription/cancel/`, `/payments/`, `/invoices/`, `/invoices/<id>/download/`, `/webhooks/razorpay/`. |
| **Frontend Checkout** | `frontend/src/lib/billing/razorpay-checkout.ts`, `PricingView.tsx`, `src/app/pricing/page.tsx`, `BillingSettingsView.tsx` | Dynamically loads `https://checkout.razorpay.com/v1/checkout.js`, initiates backend order, opens Razorpay modal, posts verification signature, displays invoices and transactions. |
| **Security Headers** | `frontend/next.config.ts` | `Content-Security-Policy` (`frame-src`, `connect-src`, `form-action`) and `Permissions-Policy` (`payment`). |

*Note:* `apps/payments` (`MerchantPaymentAccount`, `Beneficiary`, `PaymentRequest`) implements B2B vendor/customer Setu UPI & Bank Transfer workflows and is unrelated to Razorpay SaaS billing.

---

## 3. Configuration & Deployment Audit

- **Local Development / Staging (`.env`, `frontend/.env.local`)**:
  - Backend `.env` and `frontend/.env.local` (both gitignored) are configured with matching **Test Mode** credentials (`rzp_test_*`).
  - Verified live via authenticated Razorpay API calls (`client.order.all()` and `client.order.create()`); no secrets exist in tracked source files or `frontend/src`.
  - `RAZORPAY_WEBHOOK_SECRET` is not set in local `.env` (unconfigured locally; tested via `@override_settings` in test suite).
- **Deployed Backend (`https://api.srilekh.com` / Render)**:
  - Health endpoint `/api/v1/health/environment/` returned `200 OK` serving production PostgreSQL (`neondb`), confirming `/api/v1/billing/plans/` is live (`200 OK`).
  - Staging Render endpoint `vouch-u3u7.onrender.com` timed out during initial 12s cold-start probe.
  - **Unavailable via Code Access (`BLOCKED`)**: Render environment variables (`RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET`, live vs test mode flags) cannot be read without Render Dashboard access.
- **Deployed Frontend (`https://srilekh.com/pricing` / Vercel)**:
  - Returned `200 OK` serving interactive `PricingView` with updated `frame-src`, `connect-src`, `form-action`, and `Permissions-Policy` allowing Razorpay Checkout.
  - **Unavailable via Code Access (`BLOCKED`)**: Vercel `NEXT_PUBLIC_RAZORPAY_KEY_ID` environment setting, Razorpay Dashboard Live KYC/payment activation status, and configured live Webhook URL/secret cannot be inspected without dashboard access.

---

## 4. Defects Identified & Remediated

| ID | Severity | Affected Files & Symbols | Root Cause & Reproducible Failure | Fix Implemented & Regression Coverage |
|---|---|---|---|---|
| **DEF-A1** | **CRITICAL** | `frontend/src/app/pricing/page.tsx`, `frontend/src/components/public/PricingView.tsx` | `/pricing` rendered static `<Link href="/register">Get Started</Link>` cards after a merge conflict; interactive `PricingView` Razorpay Checkout component was unused and unreachable from billing upgrade links. | Wired `<PricingView embeddedInPricingPage />` directly into `src/app/pricing/page.tsx` preserving comparison matrix, FAQs, and `NativeCommercialGuard`. |
| **DEF-A2** | **CRITICAL** | `frontend/next.config.ts` (`headers()`) | Strict `Content-Security-Policy` (`default-src 'self'` without `frame-src`, narrow `connect-src`) and `Permissions-Policy: payment=()` blocked `https://api.razorpay.com` modal iframe and telemetry/payment calls. | Added `frame-src 'self' https://api.razorpay.com https://checkout.razorpay.com`, Razorpay domains in `connect-src` & `form-action`, and `payment=(self ...)`. Verified zero CSP violations in live browser check. |
| **DEF-A3** | **CRITICAL** | `apps/billing/services/razorpay_service.py` (`create_order`, `get_key_*`), `config/settings.py` | Hardcoded placeholder credentials persisted in source fallbacks; `create_order` accepted `< 100` paise and silently caught API failures to return fake `order_*` UUID stubs (masking 401 auth errors and 500 gateway errors). | Removed hardcoded secret literals; enforced `>= 100` paise validation (`400`), `RazorpayAuthError` (`401`), and `RazorpayAPIError` (`500`). Regression-tested in `apps/billing/tests.py`. |
| **DEF-01** | **CRITICAL** | `apps/billing/models.py` (`PaymentTransaction.razorpay_payment_id`), `subscription_service.py` (`create_checkout_order`) | `razorpay_payment_id` used `default=""` with `unique=True`. In SQL (`PostgreSQL`/`SQLite`), `UNIQUE` permits multiple `NULL`s but only **one** `""`. Any second order created across the entire database crashed with `IntegrityError`. | Changed field to `default=None`, explicitly saved `razorpay_payment_id=None`, created migration `0003_fix_paymenttransaction_payment_id_null` converting `"" -> NULL` (applied to staging DB). Tested multi-order creation both in unit tests and live Razorpay test mode (`order_U8LBpx1IHtbHCb`, `order_U8LjBpkkOQESOh`). |
| **DEF-02** | **CRITICAL** | `apps/billing/services/subscription_service.py` (`process_webhook_event`, `_activate_transaction_subscription_locked`) | When client disconnected before `/checkout/verify/`, Razorpay `payment.captured` webhook only marked `txn.status='captured'` without creating `Subscription` or `BillingInvoice`; subsequent `/verify/` returned `already_processed: True` with `subscription_id: None`. | Extracted `_activate_transaction_subscription_locked()` invoked atomically by both `/verify/` and `payment.captured` webhook; validated webhook `amount` & `currency` match `txn`. Regression-tested in `test_webhook_payment_captured_activates_subscription_and_invoice_when_callback_missed`. |
| **DEF-03** | **HIGH** | `apps/billing/views.py` (`RazorpayWebhookAPIView`), `subscription_service.py` | Real Razorpay v2 webhook JSON bodies omit `event_id`/`id` and send the unique identifier in HTTP header `X-Razorpay-Event-Id`. Fallback to `uuid.uuid4()` bypassed `WebhookEvent` deduplication on every retry. | Extracted `X-Razorpay-Event-Id` header with deterministic SHA-256 raw-body fallback. Verified in `test_webhook_uses_x_razorpay_event_id_header_for_idempotency`. |
| **DEF-04** | **HIGH** | `apps/billing/services/subscription_service.py` (`process_webhook_event`) | Delayed out-of-order `payment.failed` webhooks unconditionally overwrote `txn.status = 'captured'` with `'failed'`. | Added `select_for_update()` row locking and guarded status transition so `captured`/`refunded` records cannot regress to `failed`. |
| **DEF-05** | **HIGH** | `apps/billing/services/entitlement_service.py` (`get_company_subscription`), `models.py` (`is_currently_active`) | Cancelled subscriptions promised access until `current_period_end`, yet `get_company_subscription` filtered strictly `status='active'`, stripping paid features immediately upon cancel. | Included `status__in=('active', 'cancelled')` with `ended_at` null/future check; purchasing/upgrading supersedes older subscriptions cleanly (`status='completed'`, `ended_at=now`). |
| **DEF-06** | **MEDIUM** | `apps/billing/services/subscription_service.py` (`verify_and_activate_checkout`) | Replaying an already-captured `order_id` with a mismatched `payment_id` or forged signature returned `200 {already_processed: True}` without checking HMAC or payment ID equality. | Enforced unconditional HMAC check prior to idempotency return and rejected `razorpay_payment_id` mismatches (`400`). |
| **DEF-07** | **MEDIUM** | `frontend/src/lib/billing/razorpay-checkout.ts`, `PricingView.tsx` | Missing script deduplication, `modal.ondismiss` could fire after `payment.failed` masking failure errors, missing `NEXT_PUBLIC_RAZORPAY_KEY_ID` fallback, missing cancellation UI alert. | Hardened script singleton loader, added `paymentFailed` / `paymentSucceeded` guards, key & `>=100` paise validation, and cancellation notice banner. |
| **DEF-08** | **MEDIUM** | `frontend/src/utils/auth.ts`, `CompanyContext.tsx`, `PricingView.tsx` | Client-side redirect from `/login?next=/pricing` left `activeCompany = null` until manual browser reload (`F5`). | Added `vouch:auth-session-updated` event in `auth.ts`, listener in `CompanyContext`, and auto-refresh trigger in `PricingView`; confirmed in browser Stage C re-test without reload. |

---

## 5. Outstanding Observations & Non-Code Limitations

1. **Billing Invoice Supplier Metadata (`apps/billing/services/invoice_service.py`)**:
   - The SaaS invoice tax logic assumes UP state code `'09'` as place of origin (`9% CGST + 9% SGST` for `'09'`, `18% IGST` for other states) and stores exact taxable/tax/total amounts matching `SubscriptionPlan`.
   - However, `BillingInvoice` PDF rendering displays `billing@srilekh.com` / `support@srilekh.com` (whereas public pages use `admin@srilekh.com`) and does **not** print SriLekh's own supplier legal entity name/GSTIN on the PDF header. *(Left intact to avoid inventing unverified statutory registration fields.)*
2. **Sequential Invoice Number Generation (`InvoiceService.generate_invoice_number`)**:
   - Uses `BillingInvoice.objects.filter(invoice_number__startswith=prefix).order_by('-invoice_number').first()`, which is protected per-transaction via `select_for_update()` on `PaymentTransaction`, though cross-company concurrent activations at the exact same millisecond could theoretically contend on `SL-INV-YYYYMM-NNNN` uniqueness.
3. **Recurring Subscriptions Not Implemented**:
   - Scheduled expiry notifications, renewal retries, auto-debit mandates, and `subscription.authenticated` / `subscription.activated` / `subscription.charged` / `subscription.pending` / `subscription.halted` webhooks are not built.

---

## 6. Overall Integration Status Matrix

| Area | Status | Evidence Summary |
|---|---|---|
| Razorpay credentials | **BLOCKED** | Local `.env` & `frontend/.env.local` Test-Mode keys verified live; live `rzp_live_*` keys, webhook secret, and Render/Vercel dashboard env vars unavailable without dashboard access. |
| Test/live environment | **PASS** | Strict isolation verified (`neondb_staging` + Test Mode locally vs `neondb` on `api.srilekh.com`); no test data leaked to production tenants (`Maa Annapurna Belting Store` untouched). |
| Checkout initialization | **PASS** | Live browser E2E verified on `/pricing`: post-login hydration, script load (`200`), zero CSP errors, Test Mode modal iframe attached (`api.razorpay.com`). |
| Order/subscription creation | **PASS** | Live Razorpay Orders API created real test orders (`order_U8LBpx1IHtbHCb`, `order_U8LjBpkkOQESOh`) matching exact plan INR/paise totals + `neondb_staging` persistence. Recurring Subscriptions API is `NOT IMPLEMENTED`. |
| Payment verification | **PASS** | Verified via 31 deterministic integration tests (SHA-256 HMAC `order_id\|payment_id`, invalid sig `400`, missing fields `400`, replay mismatch `400`). Live interactive capture in browser frame paused on agent `PAYMENT_REQUIRED` policy. |
| Webhook signature | **PASS** | Verified raw-body SHA-256 HMAC validation against `X-Razorpay-Signature` header (`200` valid, `400` missing/tampered). |
| Webhook delivery | **BLOCKED** | Cannot trigger or inspect external delivery from Razorpay servers without Razorpay Dashboard webhook configuration and public secret alignment. |
| Webhook idempotency | **PASS** | Verified deduplication via `X-Razorpay-Event-Id` header, payload ID fallback, raw-body SHA-256 fallback, and `WebhookEvent` row lock. |
| Database persistence | **PASS** | Migration `0003` applied cleanly to `neondb_staging`; verified multi-order `PaymentTransaction` rows with `razorpay_payment_id=None`, `Subscription`, `BillingInvoice`, and `WebhookEvent` integrity. |
| Subscription activation | **PASS** | Verified atomically on both `/checkout/verify/` and `payment.captured` webhook fallback, superseding prior subscriptions without creating duplicate active rows. |
| Entitlement activation | **PASS** | Verified `RequiresFeature` (Analytics BI) and `DailyUsageTracker` (OCR limits) unlock immediately per tier cleanly via `EntitlementService`. |
| Recurring payment | **NOT IMPLEMENTED** | Current system issues fixed-term one-time Razorpay Orders (`POST /v1/orders`); Razorpay Subscriptions/AutoPay recurring charges are not implemented. |
| Failed payment handling | **PASS** | Verified invalid signatures mark `failed`, `<100` paise rejected (`400`), missing/bad keys return `401`, API errors return `500`, out-of-order `payment.failed` cannot overwrite `captured`, frontend modal errors/dismiss feedback handled cleanly. |
| Cancellation | **PASS** | Verified owner/admin cancel retains paid entitlements until `current_period_end`, sets `cancelled_at`, and records reason safely. |
| Invoice generation | **PASS** | Verified sequential `SL-INV-*` tax invoice creation, UP intra-state CGST+SGST (9%+9%) vs inter-state IGST (18%), PDF download (`%PDF-`), and non-interference with tenant accounting ledgers. |
| Cross-company isolation | **PASS** | Verified cross-tenant order creation (`403`), cross-tenant verify (`400`), cross-tenant invoice download (`404`/`403`), and `EMPLOYEE` role blocking (`403`). |

---

## 7. Final Verdict

**TEST MODE ONLY**

- **Source-Code Correctness:** Verified after fixing `DEF-A1..A3` and `DEF-01..08` (`31/31` backend tests, `65/65` frontend tests, `eslint`, `tsc --noEmit`).
- **Razorpay Test-Mode Execution:** Backend order creation and frontend modal initialization verified live against Razorpay Test API and `neondb_staging` using sandbox company `Apex Belting & Industrial Store (Demo)`; interactive payment entry inside the Razorpay iframe paused under agent `PAYMENT_REQUIRED` guard awaiting direct user submission.
- **Deployed Staging & Live Verification:** Production frontend/backend code commit `1f5f3b9` observed live (`srilekh.com/pricing`, `api.srilekh.com`); server-side Render/Vercel Razorpay secrets and live webhook delivery remain unverified (`BLOCKED`) pending dashboard inspection.
