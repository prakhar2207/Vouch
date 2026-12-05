# SriLekh — Razorpay Subscriptions Remediation Report (Updated Round 2)

## 1. Summary
No new source-code defects were discovered in Round 2 (source code was not modified during Round 2). All Round 1 P0 and P1 fixes remain intact in the local working tree on `main` (above `81aa9d73380865ac67c47d355b5b11990b56edaa`), awaiting commit, push, staging deployment, and database migration (`billing.0004` and `billing.0005`).

## 2. Remediated Files (Round 1)
- `apps/billing/models.py` (`InvoiceSequence`)
- `apps/billing/migrations/0005_invoicesequence.py`
- `apps/billing/services/invoice_service.py` (concurrency-safe `InvoiceSequence` locking, auth-invoice guard, quantity-exact GST split)
- `apps/billing/services/subscription_service.py` (fail-closed `verify_subscription_checkout()`, `_mark_checkout_verification_pending()`, `_record_subscription_auth_locked()`, `_add_calendar_months()` / `_compute_period_end()`, gateway `id`/`status` lifecycle checks, webhook out-of-order & `ended_at` fixes)
- `apps/billing/views.py` (`RazorpayAuthError` / `RazorpayAPIError` handling across subscription endpoints)
- `apps/billing/tests_subscriptions.py` (P0/P1 certification tests + `PostgresInvoiceConcurrencyTransactionTests`)

## 3. Remaining Operational Actions Before Production
1. Commit and push the Round 1 remediations + Round 2 reports to `main` (with user authorization).
2. Deploy to Render staging (`vouch-u3u7.onrender.com`) and run `manage.py migrate` on `neondb_staging` (`billing.0004` & `billing.0005`).
3. Configure `RAZORPAY_WEBHOOK_SECRET` in staging environment and register the staging webhook URL (`https://vouch-u3u7.onrender.com/api/v1/billing/webhooks/razorpay/`) in Razorpay Test Mode Dashboard.
4. Complete interactive test-mode Checkout & mandate authentication, Cycle #1, Cycle #2, and Dashboard webhook delivery on staging.

---

## Round 3 — Controlled Staging Release & External Lifecycle Verification (Preflight)

- **Proposed Release Scope**: Strictly limited to the 6 `apps/billing/` files and 3 `docs/RAZORPAY_SUBSCRIPTION_*.md` reports; all unrelated working-tree modifications in `apps/accounting/`, `apps/gst/`, `apps/notifications/`, `apps/payments/`, `apps/protocol/`, `config/`, and `frontend/` are excluded and preserved.
- **Diff Hygiene (`git diff --check apps/billing/`)**: Clean except 1 trailing blank line warning in `apps/billing/tests_subscriptions.py:823`.
- **Proposed Commands (Pending User Approval)**:
  1. `git add apps/billing/models.py apps/billing/migrations/0005_invoicesequence.py apps/billing/services/invoice_service.py apps/billing/services/subscription_service.py apps/billing/views.py apps/billing/tests_subscriptions.py docs/RAZORPAY_SUBSCRIPTION_*.md`
  2. `git commit -m "fix(billing): fail-closed checkout verification, calendar periods, and concurrency-safe invoicing"`
  3. `git push origin main`
  4. Deploy to Render staging (`vouch-u3u7.onrender.com`) and run `.\venv\Scripts\python.exe manage.py migrate billing` against `neondb_staging` (`6f4741bdaaf4`).
