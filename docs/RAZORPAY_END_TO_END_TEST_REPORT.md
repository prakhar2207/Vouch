# SriLekh — Razorpay End-to-End Test Report

**Test Date:** 2026-12-05  
**Git Branch / Revisions Tested:** `main` (`1f5f3b9`, `09119f8`)  
**Sandbox Tenant Used:** `Apex Belting & Industrial Store (Demo)` (`4e62863a-08f9-4e99-b0bd-64873acfdd33`, DB: `neondb_staging`)  
**Protected Production Tenant:** `Maa Annapurna Belting Store` (`5d2e5dea-ff86-4871-b2af-fe1c5a05c03c`) — zero test writes performed.

---

## 1. Stage B — Automated Verification Results

### Backend (`apps.billing`)
- **Command:** `.\venv\Scripts\python.exe manage.py makemigrations --check --dry-run ; .\venv\Scripts\python.exe manage.py test apps.billing --verbosity=2`
- **Result:** **31 / 31 PASSED** (`Ran 31 tests in 66.127s — OK`)
- **Migration Check:** `No changes detected`; `billing.0003_fix_paymenttransaction_payment_id_null` applied cleanly on `neondb_staging`.

| Test Category | Cases Covered | Outcome |
|---|---|---|
| **Catalog & Entitlements** | Public `/plans/` list (4 tiers), plan detail, free baseline, OCR daily atomic limits, BI analytics gating (`403` -> unlocked), enterprise administrative grant. | PASS |
| **Order Creation & Errors** | Valid order creation (`201`, top-level + nested `checkout` payload, integer paise sent to SDK), multi-order NULL `razorpay_payment_id` uniqueness (`DEF-01`), `<100` paise rejection (`400`), missing credentials (`401`), Razorpay API `BadRequestError("Authentication failed")` (`401`), upstream `ServerError` (`500`). | PASS |
| **Signature Verification & Replay Safety** | Missing fields (`400`), valid HMAC-SHA256 activation (`200`), tampered signature (`400` + `failed`), idempotent same-payment callback (`already_processed: True`, single sub/invoice), replay with forged signature (`400`), replay with mismatched `payment_id` (`400`). | PASS |
| **Webhook Lifecycle & Ordering** | Invalid/missing `X-Razorpay-Signature` (`400`), live `X-Razorpay-Event-Id` header deduplication (`DEF-03`), missed frontend callback recovery via `payment.captured` activating sub + invoice (`DEF-02`), amount/currency mismatch rejection (`400`), delayed `payment.failed` protection (`DEF-04`), `refund.processed` transition to `refunded`. | PASS |
| **Cancellation & Upgrades** | Owner cancel preserves access until `current_period_end` (`DEF-05`), upgrade from Starter -> Pro AI supersedes prior active subscription (`completed`) preventing duplicate active rows. | PASS |
| **GST Invoices & Isolation** | UP intra-state CGST 9% + SGST 9% (`5391 + 5391` paise on Starter), MH inter-state IGST 18% (`10782` paise), PDF download (`200 application/pdf`, `%PDF-`), zero accounting `Voucher`/`LedgerEntry` interference, cross-company `create-order` (`403`), cross-company `verify` (`400`), `EMPLOYEE` RBAC block (`403`), cross-company invoice IDOR (`404`/`403`). | PASS |

### Frontend (`frontend`)
- **ESLint:** `npx eslint src/app/pricing/page.tsx src/components/public/PricingView.tsx src/components/billing/BillingSettingsView.tsx src/lib/billing/razorpay-checkout.ts src/lib/billing/razorpay-checkout.test.ts src/context/CompanyContext.tsx src/utils/auth.ts next.config.ts` — **0 errors, 0 warnings**
- **TypeScript:** `npx tsc --noEmit` — **0 errors**
- **Node Unit Tests:** `npm test` — **65 / 65 PASSED** across 9 suites, including:
  - `Razorpay Standard Checkout Wrapper`: missing publishable key rejection, `<100` paise amount rejection, modal opening contract, success forwarding, and `payment.failed` isolation from `modal.ondismiss`.

---

## 2. Stage C — Live Razorpay Test-Mode Execution (Sandbox)

### Run 1 (Pre-Remediation Baseline Check on Commit `1f5f3b9`)
1. Logged in via `http://localhost:3000/login?next=/pricing` as `razorpay_sandbox@apexbelting.demo` (`POST /api/v1/auth/login/` -> `200`).
2. Observed post-login friction (`DEF-08`): `Active Workspace` badge required manual reload before `/api/v1/companies/` ran.
3. Clicked **Starter (`₹599/yr` + 18% GST = `₹706.82`) -> `Subscribe with Razorpay`**:
   - Backend `POST http://localhost:8000/api/v1/billing/checkout/create-order/` returned **`201 Created`**:
     - `order_id`: `order_U8LBpx1IHtbHCb`
     - `transaction_number`: `TXN-73EF68B19781`
     - `amount`: `70682` paise (`INR`)
   - Verified `https://checkout.razorpay.com/v1/checkout.js` (`200`) and `https://api.razorpay.com/v1/checkout/public` (`200`) opened the Test Mode modal iframe with zero CSP blocks.
   - Reached **`BLOCKED / PAYMENT_REQUIRED`** inside cross-origin `https://api.razorpay.com` iframe.

### Run 2 (Post-Remediation Check on Commit `09119f8`)
1. Logged in cleanly at `http://localhost:3000/login?next=/pricing` without reloading `/pricing` manually:
   - Verified `GET /api/v1/companies/` (`200`), `GET /api/v1/billing/plans/` (`200`), and `GET /api/v1/billing/subscription/?company_id=4e62863a-08f9-4e99-b0bd-64873acfdd33` (`200`) executed automatically after client-side redirect and rendered `Active Workspace: Apex Belting & Industrial Store (Demo)` + **`Subscribe with Razorpay`** buttons.
2. Clicked **Growth (`₹1,499/yr` + 18% GST = `₹1,768.82`) -> `Subscribe with Razorpay`**:
   - Proved **DEFECT-01** (`0003` migration) works against live PostgreSQL (`neondb_staging`): a **second** pending transaction for the same company succeeded without unique constraint collision!
   - Backend `POST http://localhost:8000/api/v1/billing/checkout/create-order/` returned **`201 Created`**:
     - `order_id`: `order_U8LjBpkkOQESOh`
     - `transaction_number`: `TXN-276B237F0A10`
     - `amount`: `176882` paise (`INR`)
   - Razorpay assets loaded cleanly:
     - `GET https://checkout.razorpay.com/v1/checkout.js` -> `200`
     - `POST https://lumberjack.razorpay.com/v1/track?...` -> `200`
     - `GET https://api.razorpay.com/v1/checkout/public?...` -> `200`
   - Modal opened cleanly in **Test Mode** with **zero CSP errors**.
   - Focused inside cross-origin `https://api.razorpay.com` iframe (`PAYMENT_REQUIRED`), where host-level `Escape` delivery could not pierce cross-origin focus (`UNSUPPORTED_IN_CROSS_ORIGIN_FRAME`).

### Corroborated Database & Razorpay Server State
Queried `neondb_staging` and Razorpay Orders API (`client.order.fetch`) after Run 2:
- `TXN-276B237F0A10` -> DB status `created`, `razorpay_payment_id: None`, `176882 INR` | Razorpay API: `order_U8LjBpkkOQESOh` (`176882`, `INR`, `created`).
- `TXN-73EF68B19781` -> DB status `created`, `razorpay_payment_id: None`, `70682 INR` | Razorpay API: `order_U8LBpx1IHtbHCb` (`70682`, `INR`, `created`).

### Deployed Production / Staging Observation (Non-Destructive Read-Only)
- `GET https://api.srilekh.com/api/v1/health/environment/` -> `200` (commit `1f5f3b92`, `environment: "production"`, DB `neondb`).
- `GET https://api.srilekh.com/api/v1/billing/plans/` -> `200` (4 plans returned).
- `GET https://srilekh.com/pricing` -> `200` (CSP `frame-src`, `connect-src`, `form-action`, `Permissions-Policy`, and live `PricingView` confirmed deployed).
- `GET https://vouch-u3u7.onrender.com/api/v1/health/environment/` -> timed out at 12s (Render cold-start behavior).

---

## 3. Items Not Executed Live (Paused / Blocked Scope)

1. **Interactive Browser UPI / Test Card Submission inside `https://api.razorpay.com` frame**: Blocked under agent browser `PAYMENT_REQUIRED` safety policy; requires direct manual completion in the browser pane (`test@razorpay` or test card `4100 2800 0000 1007`).
2. **External Webhook Delivery from Razorpay Servers**: Blocked without access to Razorpay Dashboard to configure webhook endpoint + secret on staging/production URLs and inspect delivery logs.
3. **Live Money Payment**: Not executed (`Stage D` forbidden without explicit live authorization & live credentials).
