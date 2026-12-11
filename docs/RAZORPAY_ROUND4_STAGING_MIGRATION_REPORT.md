# SriLekh — Razorpay Round 4: Staging Migration Execution & Post-Migration Verification Report

## Overall Status: **PASS** *(Staging migrations `billing.0004` & `billing.0005`, schema, endpoints, and Razorpay test-mode smoke test verified; Production remains untouched & NOT READY until Round 3 interactive/recurring/webhook lifecycle completes)*

---

## 1. Deployed Commit & Database Identity
- **Staging Backend (`https://vouch-u3u7.onrender.com`)**: Deployed commit **`a789fe42`** (`a789fe42e8cf2d9b92ccbe62f7de74764368502c`), `environment: "staging"`.
- **Staging Database**: `neondb_staging` (`postgresql`), **Fingerprint**: `6f4741bdaaf4`, **Isolation**: `is_isolated = true`.
- **Production (`https://api.srilekh.com`, `neondb`, fingerprint `1f2263fa6ab9`)**: Untouched.

## 2. PITR / Snapshot Verification
- **Status**: **PASS (User Confirmed)** — User confirmed Neon Console PITR / branch snapshot availability for `neondb_staging` (`6f4741bdaaf4`) prior to migration execution.

## 3. Initial Migration State (`showmigrations billing`)
- `[X] 0001_initial`
- `[X] 0002_grant_enterprise_maa_annapurna`
- `[X] 0003_fix_paymenttransaction_payment_id_null`
- `[ ] 0004_planchangehistory_subscriptionperiod_and_more`
- `[ ] 0005_invoicesequence`

## 4. Migration Plan (`manage.py migrate billing --plan`)
- Only `billing.0004_planchangehistory_subscriptionperiod_and_more` and `billing.0005_invoicesequence` were planned.

## 5. Exact Migration Execution Result (`manage.py migrate billing --noinput`)
- **Status**: **PASS** (Exit code `0`)
  - `Applying billing.0004_planchangehistory_subscriptionperiod_and_more... OK`
  - `Applying billing.0005_invoicesequence... OK`

## 6. Final Migration State (`showmigrations billing` & `migrate billing --check`)
- **Status**: **PASS**
  - `[X] 0001_initial` through `[X] 0005_invoicesequence` all marked `[X]`.
  - `manage.py migrate billing --check` exited `0`.
  - *(Note: global `manage.py migrate --check` exited `1` only because the local primary workspace contains unrelated unpushed `notifications.0005/0006` and `protocol.0007` migrations that are excluded from `a789fe42`.)*

## 7. PostgreSQL Schema Verification (`neondb_staging`)
- **Status**: **PASS**
  - **All 9 `billing_*` tables present**: `billing_billinginvoice`, `billing_dailyusagetracker`, `billing_invoicesequence`, `billing_paymenttransaction`, `billing_planchangehistory`, `billing_subscription`, `billing_subscriptionperiod`, `billing_subscriptionplan`, `billing_webhookevent`.
  - **`billing_subscriptionplan` columns verified**: includes `plan_code`, `billing_period`, `billing_interval_count`, `default_total_count`, `razorpay_plan_environment`, `razorpay_plan_synced_at`, `trial_days`.
  - **Constraints verified**: `billing_invoicesequence_pkey`, `billing_subscriptionperiod_pkey`, `billing_planchangehistory_pkey`, `unique_subscription_cycle_number` (`u`), plus all expected FK (`f`), check (`c`), and not-null (`n`) constraints.
  - **`billing_invoicesequence` row count**: `0` (no unexpected duplicate sequence rows).

## 8. Django System Checks (`manage.py check`)
- **Status**: **PASS** (`System check identified no issues (0 silenced).`, exit code `0`).

## 9. Staging Endpoint Verification (`https://vouch-u3u7.onrender.com`)
- **Status**: **PASS**

| Endpoint | HTTP Status | Observed Sanitized Summary |
|---|---|---|
| `GET /api/v1/billing/plans/` | **200** | `12` active plans returned (`starter`, `growth`, `pro_ai`, `enterprise` across annual, monthly, quarterly) |
| `GET /api/v1/billing/subscriptions/create/` | **401** | `{"detail":"Authentication credentials were not provided."}` (route active, auth enforced, no 500/404) |
| `POST /api/v1/billing/webhooks/razorpay/` | **400** | `{"error":"Missing X-Razorpay-Signature header"}` (signature enforced, no 500) |

## 10. Razorpay Test-Mode Integration Smoke Test (`Apex Belting & Industrial Store (Demo)` — `4e62863a-08f9-4e99-b0bd-64873acfdd33`)
- **Status**: **PASS**
  - **Plan & 18% GST Verification**: All `12` active plans in `neondb_staging` verified (`base_amount_paise + tax_amount_paise == total_amount_paise` and `round(base * 0.18) == tax_amount_paise`).
  - **Test-Mode Subscription Created**: `sub_U8eG8D1sb3bX7e` (`starter_monthly`, `status='created'`, `gateway_status='created'`, `short_url='https://rzp.io/rzp/8gx9IHbY'`).
  - **Fail-Closed Timeout Verification**: Simulated `RazorpayService.fetch_payment` timeout raised `RazorpayAPIError`, preserved `pending_checkout_verification` on `metadata`, and created `0` captured `PaymentTransaction`, `0` `SubscriptionPeriod`, `0` `BillingInvoice`, and did not grant entitlement to `sub_U8eG8D1sb3bX7e`.
  - **Auth-Only Separation Verification**: Simulated `authenticated` mandate payment (`500` paise, `subscription_auth`) created `0` `SubscriptionPeriod` and `0` `BillingInvoice` and did not grant paid entitlement (rolled back cleanly).

## 11. Remaining Blockers & Production Readiness
- **Remaining Blockers for End-to-End Lifecycle**:
  1. Register `https://vouch-u3u7.onrender.com/api/v1/billing/webhooks/razorpay/` in Razorpay Test-Mode Dashboard and set `RAZORPAY_WEBHOOK_SECRET` on Render staging.
  2. Complete human-authorized interactive Checkout / mandate authentication (`https://rzp.io/rzp/8gx9IHbY` or staging `/pricing`), Cycle #1, Cycle #2 (if supported in test mode), and Dashboard webhook delivery verification.
- **Production Readiness**: **NOT READY** — Staging schema and deployment at `a789fe42` are **PASS** and ready for external test-mode lifecycle verification, while production remains untouched and gated until external lifecycle verification completes.
