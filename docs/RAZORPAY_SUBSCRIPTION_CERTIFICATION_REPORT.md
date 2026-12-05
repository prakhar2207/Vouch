# SriLekh — Razorpay Subscriptions Round 2 Certification Report

## 1. Revision & Environment Baseline
- **Base Commit**: `ffb48ff879eed27a36b2b13f38c83e8c393e7dc8`
- **Implementation Commit**: `3297ba6f075adef053aa44d07983597b84fcc1eb`
- **Local HEAD**: `81aa9d73380865ac67c47d355b5b11990b56edaa` (with Round 1 P0/P1 remediations uncommitted in working tree)
- **Staging Backend (`https://vouch-u3u7.onrender.com`)**: Running commit **`dd1a7ca2`**, `environment: "staging"`, `database: "neondb_staging"` (`identity_fingerprint: "6f4741bdaaf4"`). `billing.0004` and `billing.0005` are **not** applied; `/api/v1/billing/subscriptions/create/` returns `404`.
- **Staging Frontend (`https://vouch-pi-one.vercel.app`)**: `GET /pricing` returns HTTP `200`.
- **Production (`https://api.srilekh.com`, `https://srilekh.com`)**: Untouched (`environment: "production"`).
- **Razorpay Test Mode (`rzp_test_...`)**: Active locally (`ENV: test`). `RAZORPAY_WEBHOOK_SECRET` is **not** set (`WH_SECRET_SET: False`). `GET /v1/webhooks` returned `count: 0`.

---

## 2. Evidence Classification (A–J)

| Category | Description | Status | Observed Evidence |
|---|---|---|---|
| **A** | Source verified | **PASSED** | Round 1 audit & P0/P1 remediations verified in `apps/billing/` |
| **B** | Local automated tests passed | **PASSED** | `manage.py test apps.billing`: **46 passed, 1 skipped** (PostgreSQL-only test skipped on SQLite) |
| **C** | PostgreSQL integration tests passed | **PASSED** | `PostgresInvoiceConcurrencyTransactionTests` on Neon `test_neondb_staging`: **1/1 passed** (8 concurrent threads, `SL-INV` & `SL-CN` unique `0001..0008`) |
| **D** | Razorpay test-mode Checkout completed | **PARTIAL / BLOCKED AT PAYMENT** | Created `sub_U8RwaH2DOumt5K` (`plan_U8RwZKvrP8WDsq`, ₹81.42/mo); browser opened `https://rzp.io/rzp/CWEpl2K1` -> `https://api.razorpay.com/v1/t/subscriptions/sub_U8RwaH2DOumt5K` & Checkout modal; paused at `BLOCKED / PAYMENT_REQUIRED` |
| **E** | Mandate authentication completed | **NOT VERIFIED** | Created future-start `sub_U8RwZeZ1kAMsEE` (`https://rzp.io/rzp/OKFWRXkc`, `start_at: 1797096927`); remains `created` awaiting interactive payment/mandate submission |
| **F** | Actual recurring Cycle #1 collection | **NOT VERIFIED** | Depends on D/E; no `subscription.charged` from Razorpay gateway yet |
| **G** | Actual subsequent recurring collection (Cycle #2) | **NOT VERIFIED** | Depends on F and timed Razorpay cycle progression |
| **H** | Razorpay Dashboard webhook delivery | **NOT VERIFIED** | `GET /v1/webhooks` returned `count: 0`; `RAZORPAY_WEBHOOK_SECRET` unset locally; staging on `dd1a7ca2` |
| **I** | Staging deployment SHA verified | **OUTDATED (`dd1a7ca2`)** | `vouch-u3u7.onrender.com` is on `dd1a7ca2` (4 plans, `404` on `/api/v1/billing/subscriptions/create/`); deployment requires explicit authorization |
| **J** | Production deployment verified | **NOT VERIFIED (DO NOT ENABLE)** | Blocked until A–I pass |

---

## 3. Razorpay Test-Mode API & Sandbox Evidence
Executed against Razorpay Test Mode (`rzp_test_...`) with isolated scratch DB (`Apex Belting & Industrial Store (Demo)`, `4e62863a-08f9-4e99-b0bd-64873acfdd33`):
- **Plan Created**: `plan_U8RwZKvrP8WDsq` (`starter_monthly`, ₹81.42 / month)
- **Immediate Subscription Created**: `sub_U8RwaH2DOumt5K` (`status: created`, `short_url: https://rzp.io/rzp/CWEpl2K1`, `invoices: 1`)
- **Future-Start Subscription Created**: `sub_U8RwZeZ1kAMsEE` (`status: created`, `start_at: 1797096927`, `short_url: https://rzp.io/rzp/OKFWRXkc`)
- **Disposable Subscription Create + Immediate Cancel**: `sub_U8RychGUikbWFx` (`created` -> `POST /v1/subscriptions/sub_U8RychGUikbWFx/cancel` -> `status: cancelled`)
- **Browser Checkout Screenshot**: `browser_evidence/7e874497-1560-44e5-b82e-9ff084c4b4f2/final_step_12.png`

---

## 4. Regression Policy & Tests
Per Section 9, no source code was modified in Round 2, so the 46-test `apps.billing` suite, PostgreSQL 8-thread concurrency test (`1/1`), and 12-plan GST arithmetic checks from Round 1 remain valid and were not unnecessarily re-executed.

---

## 5. Final Verdict & Production Readiness
- **Final Verdict**: **CONDITIONAL PASS**
  - **Source Correctness**: **PASS** (all P0/P1 defects remediated; 46/46 unit/integration + 1/1 PostgreSQL concurrency passed).
  - **Test-Mode Gateway API Correctness**: **PARTIAL** (plan creation, subscription creation, fetch, and immediate cancellation verified live; interactive Checkout submission, mandate auth, Cycle #1, Cycle #2, and Dashboard webhooks remain **NOT VERIFIED**).
  - **Staging Correctness**: **NOT VERIFIED / OUTDATED** (`dd1a7ca2` deployed; `billing.0004`–`0005` unapplied).
  - **Production Readiness**: **NOT READY** — Do **not** enable `rzp_live_*` or deploy to production until Round 1 remediations are deployed to staging, `RAZORPAY_WEBHOOK_SECRET` + Dashboard webhooks are configured, and interactive Checkout + Cycle #1/#2 + Dashboard webhook delivery are verified on staging.

---

## Round 3 — Controlled Staging Release & External Lifecycle Verification

- **Baseline SHA**: `81aa9d73380865ac67c47d355b5b11990b56edaa` (`main`, billing remediations uncommitted)
- **Release SHA**: *Pending user approval to commit & push*
- **Deployed Staging SHA**: `dd1a7ca2` (`https://vouch-u3u7.onrender.com`, `neondb_staging`, fingerprint `6f4741bdaaf4`)
- **Production SHA (Untouched)**: `3297ba6f` (`https://api.srilekh.com`, `neondb`, fingerprint `1f2263fa6ab9`)
- **Database Identity Verification**: **PASSED** (Staging `neondb_staging` `6f4741bdaaf4` != Production `neondb` `1f2263fa6ab9`)
- **Migration Status**: **PREFLIGHT PASSED / NOT EXECUTED** (`billing.0004` and `billing.0005` pending on `neondb_staging`; `STAGING_SUBS=1`, `STAGING_INVOICES=0`; awaiting approval)
- **Razorpay Test-Mode References**: Plan `plan_U8RwZKvrP8WDsq`; Immediate `sub_U8RwaH2DOumt5K` (`https://rzp.io/rzp/CWEpl2K1`); Future-start `sub_U8RwZeZ1kAMsEE` (`https://rzp.io/rzp/OKFWRXkc`); Cancelled `sub_U8RychGUikbWFx`
- **Checkout & Mandate Status**: **NOT VERIFIED / BLOCKED** (Requires human payment/mandate authorization in Razorpay Checkout modal)
- **Cycle #1 Status**: **NOT VERIFIED** (Depends on Checkout/mandate completion & staging release)
- **Cycle #2 Status**: **NOT VERIFIED** (Depends on Cycle #1 & timed Razorpay cycle progression)
- **Dashboard Webhook Status**: **NOT VERIFIED** (`GET /v1/webhooks` count = `0`; `RAZORPAY_WEBHOOK_SECRET` unset; awaiting registration approval)
- **Round 3 Verdict**: **NOT VERIFIED / AWAITING HUMAN APPROVAL** (Source correctness remains **PASS**; staging release, migrations, and external recurring lifecycle remain gated on human approval)
- **Production Readiness**: **NOT READY**
