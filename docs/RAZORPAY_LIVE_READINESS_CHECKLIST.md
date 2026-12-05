# SriLekh — Razorpay Live Readiness Checklist

**Target Verdict Before Completion:** **TEST MODE ONLY** -> **READY FOR LIVE PAYMENTS** once every `[BLOCKED]` / `[REQUIRED]` dashboard and E2E human item below is completed.

---

## 1. Code, Migrations & Security Baseline (Complete in Repo)

- [x] Official `razorpay>=2.0.1` SDK listed in `requirements.txt` and verified installed.
- [x] Zero hardcoded Razorpay keys/secrets or fake order stubs anywhere in Python or Next.js source files.
- [x] Minimum order amount validation (`>= 100` paise), `401` auth error handling, and `500` upstream error handling active in `RazorpayService`.
- [x] `PaymentTransaction.razorpay_payment_id` nullable unique constraint (`0003_fix_paymenttransaction_payment_id_null`) ready and applied cleanly to staging.
- [x] Replay, signature mismatch, cross-tenant IDOR, non-Owner RBAC, webhook signature, `X-Razorpay-Event-Id` idempotency, missed-callback webhook recovery, and delayed `payment.failed` protection verified (`31/31` backend tests pass).
- [x] Frontend `next.config.ts` CSP (`frame-src`, `connect-src`, `form-action`) and `Permissions-Policy` allow Razorpay Checkout modal cleanly (`65/65` frontend tests pass).
- [x] Client-side post-login workspace hydration verified on `/pricing`.

---

## 2. Manual Owner Actions Required Before Going Live

### A. Backend Hosting Environment (Render / Staging & Production)
- [ ] Run Django database migrations against production PostgreSQL (`python manage.py migrate --noinput`) so `billing.0003_fix_paymenttransaction_payment_id_null` is applied on `neondb` (CRITICAL: without `0003`, production checkout fails after the first transaction).
- [ ] Configure environment variables in Render Dashboard (Production API `api.srilekh.com` & Staging API):
  - `RAZORPAY_KEY_ID` (live `rzp_live_*` for production; `rzp_test_*` for staging)
  - `RAZORPAY_KEY_SECRET` (matching live secret for production; test secret for staging)
  - `RAZORPAY_WEBHOOK_SECRET` (strong secret matching Razorpay Dashboard Webhooks configuration)
  - `RAZORPAY_ENVIRONMENT=live` (on production only; keep `test` on staging)

### B. Frontend Hosting Environment (Vercel)
- [ ] Set `NEXT_PUBLIC_RAZORPAY_KEY_ID` in Vercel Project Settings matching the backend's `RAZORPAY_KEY_ID` for each environment (Production = `rzp_live_*`, Preview/Staging = `rzp_test_*`).
- [ ] Verify **`RAZORPAY_KEY_SECRET` is NEVER added** to Vercel or any `NEXT_PUBLIC_*` variable.
- [ ] Redeploy frontend on Vercel after setting `NEXT_PUBLIC_RAZORPAY_KEY_ID` (build-time inline variable) and ensure latest `main` (`09119f8`+) is deployed.

### C. Razorpay Dashboard Configuration
- [ ] Confirm Live Mode **Payment Methods** (UPI, Cards, NetBanking) and **Settlement Bank Account** are active and KYC-approved in the Razorpay Dashboard.
- [ ] Create/enable Webhook in **Developers -> Webhooks**:
  - **Webhook URL:** `https://api.srilekh.com/api/v1/billing/webhooks/razorpay/` (and separate staging webhook if testing staging)
  - **Secret:** Exact value stored in backend `RAZORPAY_WEBHOOK_SECRET`
  - **Subscribed Events:**
    - `payment.captured` (mandatory — activates subscription if customer loses network before callback)
    - `payment.failed` (records failed attempts safely)
    - `refund.processed` (updates transaction status to `refunded`)

### D. Legal & GST Tax Invoice Polish (Recommended Before Scaling Live Sales)
- [ ] Update `apps/billing/services/invoice_service.py` to print SriLekh's official legal business name, registered address, supplier GSTIN, SAC code (`998314` / appropriate SaaS SAC), and standardized contact email (`admin@srilekh.com`).
- [ ] Confirm whether UP state code `'09'` matches the invoicing entity's GST registration state before issuing live GST tax invoices.

### E. Final End-to-End Sign-Off Tests (Human Execution Required)
- [ ] **Staging Live-Modal Test:** Complete one manual test payment inside the Razorpay modal (`test@razorpay` or test card `4100 2800 0000 1007`) against staging sandbox (`Apex Belting & Industrial Store (Demo)`) and confirm redirect to `/settings/billing?activated=true`, `CAPTURED` status, active entitlements, downloaded GST PDF, and Razorpay Dashboard webhook `200 OK` delivery log.
- [ ] **Controlled Live Smoke Test (Authorized ₹1 / Starter check):** Once live credentials and webhooks are active, execute one real controlled transaction and optionally test a refund to confirm end-to-end settlement + `refund.processed` webhook transition.
- [ ] **Future Roadmap (`NOT IMPLEMENTED` today):** If automatic annual/monthly renewals are desired instead of manual annual re-purchase via one-time Orders, implement Razorpay Plans + Subscriptions API (`POST /v1/subscriptions`), `subscription.charged` / `subscription.pending` / `subscription.halted` webhook handlers, and a scheduled expiry/renewal Celery task.
