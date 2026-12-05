# SriLekh — Razorpay Subscription Test & Verification Report

## 1. Test Environment
- **Backend Test Runner**: Django `TestCase` with isolated SQLite test database (`manage.py test apps.billing`), overriding `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, and `RAZORPAY_WEBHOOK_SECRET` for unit/integration suites.
- **Frontend Test Runner**: Node.js `--test` (`npm test` in `frontend/`) + TypeScript compiler (`npx tsc --noEmit`) + Next.js production build (`npm run build`).
- **Razorpay Test-Mode API**: Direct SDK call against `https://api.razorpay.com` using `rzp_test_...` credentials from `.env`.
- **Tenant Isolation**: Zero production accounts (`Maa Annapurna Belting Store`) or staging databases were modified.

---

## 2. Automated Tests Executed

| Suite | Scope | Result | Notes |
|---|---|---|---|
| `.\venv\Scripts\python.exe manage.py test apps.billing` | 40 tests (`tests.py` + `tests_subscriptions.py`) | **40 / 40 PASSED** | Covers Plans, Subscriptions create/verify, future `start_at`, bad signatures, `subscription.charged`, duplicate/out-of-order webhooks, `pending` grace, `halted`, recovery, plan changes, UPI AutoPay guard, pause/resume, cancel at cycle end, reconciliation, refund credit notes, tenant isolation |
| `cd frontend ; npm test` | 66 tests across 9 suites | **66 / 66 PASSED** | Includes `Razorpay Standard Checkout Wrapper` (3/3 passed, covering `subscription_id` & `order_id`) |
| `cd frontend ; npx tsc --noEmit` | Full frontend TypeScript check | **PASSED (0 errors)** | Verified after final frontend edit |

*Delta-based testing*: Only `apps.billing` (affected by the new recurring subscription models/services/APIs) and frontend tests were executed; unrelated accounting/GST test suites were not rerun as no accounting/GST code was modified.

---

## 3. Razorpay Test-Mode API Evidence
Executed against live Razorpay Test Mode (`rzp_test_...`) without charging any customer:
- **Create Plan (`POST /v1/plans`)**: `plan_U8PbxJotuAzp67` (₹81.42 / monthly INR)
- **Create Subscription (`POST /v1/subscriptions`)**: `sub_U8Pby76CHqj3PE` (`status: created`)
- **Cancel Subscription (`POST /v1/subscriptions/sub_U8Pby76CHqj3PE/cancel`)**: `status: cancelled`

---

## 4. Not Executed / External Dependencies
- Live `rzp_live_*` charges and interactive Razorpay Dashboard webhook delivery (requires `RAZORPAY_WEBHOOK_SECRET` and live credentials on Render/Vercel).
