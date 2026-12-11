import json
import uuid
from decimal import Decimal
from datetime import timedelta
from unittest.mock import patch, MagicMock
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework import status

from apps.accounts.models import User
from apps.companies.models import Company, UserCompany
from apps.accounting.models import Voucher, LedgerEntry
from apps.billing.models import (
    SubscriptionPlan,
    Subscription,
    PaymentTransaction,
    BillingInvoice,
    WebhookEvent,
    DailyUsageTracker,
)
from apps.billing.services.entitlement_service import EntitlementService
from apps.billing.services.subscription_service import SubscriptionService
from apps.billing.services.razorpay_service import (
    RazorpayService,
    RazorpayAuthError,
    RazorpayAPIError,
)


@override_settings(
    RAZORPAY_KEY_ID="rzp_test_unit_test_key",
    RAZORPAY_KEY_SECRET="unit_test_secret_key_value",
    RAZORPAY_WEBHOOK_SECRET="unit_test_webhook_secret",
)
class BillingAndSubscriptionTests(TestCase):
    """
    Comprehensive test suite for Razorpay payments, subscriptions,
    entitlement engine, tenant isolation, and accounting non-interference.
    """

    def setUp(self):
        # 1. Sync approved plans
        EntitlementService.sync_default_plans()

        # 2. Setup Primary Test User & Company
        self.user = User.objects.create_user(
            email="owner@teststore.in",
            password="StrongPassword123!",
            first_name="Store",
            last_name="Owner",
            role="OWNER",
            email_verified=True
        )

        self.company = Company.objects.create(
            name="Test Store Private Limited",
            gstin="09AAACT2727Q1ZP",
            state_code="09",
            state_name="Uttar Pradesh",
            email="owner@teststore.in"
        )

        self.membership = UserCompany.objects.create(
            user=self.user,
            company=self.company,
            role="OWNER"
        )

        # 3. Setup Secondary User & Company for Tenant Isolation tests
        self.other_user = User.objects.create_user(
            email="competitor@otherstore.in",
            password="OtherPassword123!",
            first_name="Other",
            last_name="Owner",
            role="OWNER",
            email_verified=True
        )

        self.other_company = Company.objects.create(
            name="Competitor Retailers",
            gstin="27AABCT1234D1ZR",
            state_code="27",
            state_name="Maharashtra",
            email="competitor@otherstore.in"
        )

        self.other_membership = UserCompany.objects.create(
            user=self.other_user,
            company=self.other_company,
            role="OWNER"
        )

        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

    def _mock_razorpay_order_create(self, order_id=None):
        def _fake_create(data):
            return {
                "id": order_id or f"order_{uuid.uuid4().hex[:14]}",
                "entity": "order",
                "amount": data["amount"],
                "amount_paid": 0,
                "amount_due": data["amount"],
                "currency": data["currency"],
                "receipt": data["receipt"],
                "status": "created",
                "notes": data.get("notes", {}),
            }

        mock_client = MagicMock()
        mock_client.order.create.side_effect = _fake_create
        return mock_client

    # ==========================================
    # 1. Plan Retrieval & Catalog Tests
    # ==========================================

    def test_public_plans_list(self):
        """Public visitors can list active subscription plans without authentication."""
        unauthed_client = APIClient()
        response = unauthed_client.get(reverse('billing-plans-list'))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.json()
        self.assertTrue(data.get("success"))
        plans = data.get("plans")
        self.assertEqual(len(plans), 12)
        plan_ids = [p["id"] for p in plans]
        for expected_id in ["starter", "growth", "pro_ai", "enterprise", "starter_monthly", "growth_monthly", "starter_quarterly"]:
            self.assertIn(expected_id, plan_ids)

        # Check starter amounts: 599 + 18% GST = 706.82
        starter = next(p for p in plans if p["id"] == "starter")
        self.assertEqual(starter["base_amount_paise"], 59900)
        self.assertEqual(starter["total_amount_paise"], 70682)

    def test_public_plan_detail(self):
        """Plan detail endpoint returns exact features and limits."""
        unauthed_client = APIClient()
        response = unauthed_client.get(reverse('billing-plan-detail', kwargs={"plan_id": "growth"}))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.json()
        self.assertTrue(data.get("success"))
        plan = data.get("plan")
        self.assertEqual(plan["name"], "Growth")
        self.assertEqual(plan["limits"]["ocr_fast_daily"], 15)
        self.assertEqual(plan["limits"]["ocr_deep_daily"], 3)
        self.assertTrue(plan["features"]["bi_sales_timeline"])
        self.assertFalse(plan["features"]["bi_rfm_segmentation"])

    # ==========================================
    # 2. Checkout Order Creation Tests
    # ==========================================

    def test_create_checkout_order_success(self):
        """Company owner can initiate a checkout order for an active plan."""
        url = reverse('billing-checkout-create-order')
        payload = {
            "plan_id": "growth",
            "company_id": str(self.company.id)
        }
        mock_client = self._mock_razorpay_order_create()
        with patch.object(RazorpayService, 'get_client', return_value=mock_client):
            response = self.client.post(url, payload, format='json')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        data = response.json()
        self.assertTrue(data.get("success"))
        self.assertEqual(data.get("amount"), 176882)
        self.assertEqual(data.get("currency"), "INR")
        self.assertTrue(data.get("order_id", "").startswith("order_"))
        checkout = data.get("checkout")
        self.assertEqual(checkout["amount"], 176882)
        self.assertEqual(checkout["currency"], "INR")
        self.assertTrue(checkout["order_id"].startswith("order_"))

        # Verify Razorpay API received exact paise amount and currency
        mock_client.order.create.assert_called_once()
        sent_data = mock_client.order.create.call_args.kwargs['data']
        self.assertEqual(sent_data['amount'], 176882)
        self.assertEqual(sent_data['currency'], 'INR')

        # Verify PaymentTransaction was persisted
        txn = PaymentTransaction.objects.filter(razorpay_order_id=checkout["order_id"]).first()
        self.assertIsNotNone(txn)
        self.assertEqual(txn.company, self.company)
        self.assertEqual(txn.amount_paise, 176882)
        self.assertEqual(txn.status, "created")

    def test_create_order_rejects_below_minimum_100_paise(self):
        """Orders below Razorpay minimum of 100 paise (INR 1.00) must be rejected."""
        from rest_framework.exceptions import ValidationError as DRFValidationError
        with self.assertRaises(DRFValidationError):
            RazorpayService.create_order(amount_paise=99, currency="INR", receipt="rcpt_small")
        with self.assertRaises(DRFValidationError):
            RazorpayService.create_order(amount_paise=0, currency="INR", receipt="rcpt_zero")

    @override_settings(RAZORPAY_KEY_ID="", RAZORPAY_KEY_SECRET="")
    def test_create_checkout_order_missing_credentials_returns_401(self):
        """Missing Razorpay credentials must return 401 instead of falling back to fake stubs."""
        url = reverse('billing-checkout-create-order')
        response = self.client.post(url, {"plan_id": "growth", "company_id": str(self.company.id)}, format='json')
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertFalse(response.json().get("success", True))

    def test_create_checkout_order_razorpay_auth_failure_returns_401(self):
        """Razorpay authentication failure from API returns 401."""
        import razorpay
        mock_client = MagicMock()
        mock_client.order.create.side_effect = razorpay.errors.BadRequestError("Authentication failed")
        url = reverse('billing-checkout-create-order')
        with patch.object(RazorpayService, 'get_client', return_value=mock_client):
            response = self.client.post(url, {"plan_id": "growth", "company_id": str(self.company.id)}, format='json')
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_create_checkout_order_razorpay_server_error_returns_500(self):
        """Razorpay upstream gateway/server error returns 500 cleanly."""
        import razorpay
        mock_client = MagicMock()
        mock_client.order.create.side_effect = razorpay.errors.ServerError("Gateway unavailable")
        url = reverse('billing-checkout-create-order')
        with patch.object(RazorpayService, 'get_client', return_value=mock_client):
            response = self.client.post(url, {"plan_id": "growth", "company_id": str(self.company.id)}, format='json')
        self.assertEqual(response.status_code, status.HTTP_500_INTERNAL_SERVER_ERROR)

    def test_create_checkout_order_invalid_plan(self):
        """Reject checkout requests with non-existent plan ID."""
        url = reverse('billing-checkout-create-order')
        payload = {
            "plan_id": "non_existent_tier",
            "company_id": str(self.company.id)
        }
        response = self.client.post(url, payload, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_create_checkout_order_cross_tenant_denied(self):
        """User cannot create checkout order for a company they do not belong to."""
        url = reverse('billing-checkout-create-order')
        payload = {
            "plan_id": "growth",
            "company_id": str(self.other_company.id)  # Competitor company
        }
        response = self.client.post(url, payload, format='json')
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    # ==========================================
    # 3. Payment Verification & Activation Tests
    # ==========================================

    def test_verify_payment_success_and_activation(self):
        """Valid payment signature activates subscription, marks transaction captured, and issues invoice."""
        # 1. Create order
        with patch.object(RazorpayService, 'get_client', return_value=self._mock_razorpay_order_create()):
            checkout = SubscriptionService.create_checkout_order(
                company=self.company,
                user=self.user,
                plan_id="pro_ai"
            )
        order_id = checkout["order_id"]
        payment_id = f"pay_{uuid.uuid4().hex[:14]}"
        valid_signature = RazorpayService.compute_signature(order_id, payment_id)

        # 2. Verify payment
        url = reverse('billing-checkout-verify')
        payload = {
            "company_id": str(self.company.id),
            "razorpay_order_id": order_id,
            "razorpay_payment_id": payment_id,
            "razorpay_signature": valid_signature,
        }
        response = self.client.post(url, payload, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.json()
        self.assertTrue(data.get("success"))
        self.assertEqual(data.get("plan_id"), "pro_ai")

        # 3. Verify Database State
        sub = Subscription.objects.get(id=data["subscription_id"])
        self.assertEqual(sub.company, self.company)
        self.assertEqual(sub.status, "active")
        self.assertTrue(sub.is_currently_active)

        txn = PaymentTransaction.objects.get(razorpay_order_id=order_id)
        self.assertEqual(txn.status, "captured")
        self.assertTrue(txn.signature_verified)
        self.assertEqual(txn.subscription, sub)

        inv = BillingInvoice.objects.get(invoice_number=data["invoice_number"])
        self.assertEqual(inv.company, self.company)
        self.assertEqual(inv.transaction, txn)
        self.assertEqual(inv.total_amount_paise, 306682)

    def test_verify_payment_missing_fields_rejected(self):
        """Missing payment verification fields must return 400 Bad Request."""
        url = reverse('billing-checkout-verify')
        response = self.client.post(url, {"company_id": str(self.company.id), "razorpay_order_id": "order_123"}, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_verify_payment_tampered_signature_rejected(self):
        """Tampered signature is rejected and marks transaction as failed."""
        with patch.object(RazorpayService, 'get_client', return_value=self._mock_razorpay_order_create()):
            checkout = SubscriptionService.create_checkout_order(
                company=self.company,
                user=self.user,
                plan_id="growth"
            )
        order_id = checkout["order_id"]
        payment_id = f"pay_{uuid.uuid4().hex[:14]}"
        fake_signature = "invalid_tampered_signature_hash_000000"

        url = reverse('billing-checkout-verify')
        payload = {
            "company_id": str(self.company.id),
            "razorpay_order_id": order_id,
            "razorpay_payment_id": payment_id,
            "razorpay_signature": fake_signature,
        }
        response = self.client.post(url, payload, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

        # Ensure subscription was NOT created
        self.assertFalse(Subscription.objects.filter(company=self.company).exists())
        txn = PaymentTransaction.objects.get(razorpay_order_id=order_id)
        self.assertEqual(txn.status, "failed")

    def test_verify_payment_idempotent_duplicate_callback(self):
        """Repeated verification call with identical credentials does not create duplicate subscriptions."""
        with patch.object(RazorpayService, 'get_client', return_value=self._mock_razorpay_order_create()):
            checkout = SubscriptionService.create_checkout_order(
                company=self.company,
                user=self.user,
                plan_id="starter"
            )
        order_id = checkout["order_id"]
        payment_id = f"pay_{uuid.uuid4().hex[:14]}"
        valid_signature = RazorpayService.compute_signature(order_id, payment_id)

        payload = {
            "company_id": str(self.company.id),
            "razorpay_order_id": order_id,
            "razorpay_payment_id": payment_id,
            "razorpay_signature": valid_signature,
        }

        # First call: succeeds
        res1 = self.client.post(reverse('billing-checkout-verify'), payload, format='json')
        self.assertEqual(res1.status_code, status.HTTP_200_OK)

        # Second call: returns already processed idempotently
        res2 = self.client.post(reverse('billing-checkout-verify'), payload, format='json')
        self.assertEqual(res2.status_code, status.HTTP_200_OK)
        self.assertTrue(res2.json().get("already_processed"))

        # Verify only 1 subscription and 1 invoice exist
        self.assertEqual(Subscription.objects.filter(company=self.company).count(), 1)
        self.assertEqual(BillingInvoice.objects.filter(company=self.company).count(), 1)

    # ==========================================
    # 4. Webhook Processing Tests
    # ==========================================

    def test_webhook_payment_captured(self):
        """Razorpay webhook event payment.captured verifies and updates transaction."""
        with patch.object(RazorpayService, 'get_client', return_value=self._mock_razorpay_order_create()):
            checkout = SubscriptionService.create_checkout_order(
                company=self.company,
                user=self.user,
                plan_id="starter"
            )
        order_id = checkout["order_id"]
        payment_id = f"pay_{uuid.uuid4().hex[:14]}"

        event_body = {
            "entity": "event",
            "event": "payment.captured",
            "event_id": f"evt_{uuid.uuid4().hex[:12]}",
            "payload": {
                "payment": {
                    "entity": {
                        "id": payment_id,
                        "order_id": order_id,
                        "amount": 70682,
                        "currency": "INR",
                        "status": "captured"
                    }
                }
            }
        }
        raw_bytes = json.dumps(event_body).encode('utf-8')
        sig = RazorpayService.compute_webhook_signature(raw_bytes)

        unauthed_client = APIClient()
        response = unauthed_client.post(
            reverse('billing-razorpay-webhook'),
            data=raw_bytes,
            content_type='application/json',
            HTTP_X_RAZORPAY_SIGNATURE=sig
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        txn = PaymentTransaction.objects.get(razorpay_order_id=order_id)
        self.assertEqual(txn.status, "captured")
        self.assertEqual(txn.razorpay_payment_id, payment_id)

    def test_webhook_invalid_signature_rejected(self):
        """Webhook with invalid signature is rejected with 400 Bad Request."""
        raw_bytes = b'{"event": "payment.captured"}'
        unauthed_client = APIClient()
        response = unauthed_client.post(
            reverse('billing-razorpay-webhook'),
            data=raw_bytes,
            content_type='application/json',
            HTTP_X_RAZORPAY_SIGNATURE="tampered_webhook_signature"
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    # ==========================================
    # 5. Subscription Lifecycle & Cancellation Tests
    # ==========================================

    def test_cancel_subscription_success(self):
        """Company owner can cancel subscription, preserving access until period end."""
        # 1. Activate subscription
        plan = SubscriptionPlan.objects.get(id="growth")
        period_end = timezone.now() + timedelta(days=365)
        sub = Subscription.objects.create(
            company=self.company,
            user=self.user,
            plan=plan,
            status="active",
            current_period_start=timezone.now(),
            current_period_end=period_end
        )

        url = reverse('billing-subscription-cancel')
        response = self.client.post(url, {
            "company_id": str(self.company.id),
            "reason": "Moving to another branch"
        }, format='json')

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        sub.refresh_from_db()
        self.assertEqual(sub.status, "cancelled")
        self.assertIsNotNone(sub.cancelled_at)
        self.assertEqual(sub.metadata.get("cancellation_reason"), "Moving to another branch")

    # ==========================================
    # 6. Feature Entitlement & Limit Enforcement Tests
    # ==========================================

    def test_unsubscribed_company_receives_free_baseline(self):
        """Company with no active subscription receives default baseline entitlements (manual accounting only)."""
        entitlements = EntitlementService.get_company_entitlements(self.company.id)
        self.assertFalse(entitlements["has_active_subscription"])
        self.assertEqual(entitlements["limits"]["ocr_fast_daily"], 0)
        self.assertEqual(entitlements["limits"]["ocr_deep_daily"], 0)
        self.assertFalse(entitlements["features"]["gst_compliance"])
        self.assertFalse(entitlements["features"]["banking_reconciliation"])
        self.assertFalse(entitlements["features"]["b2b_edi_network"])
        self.assertFalse(entitlements["features"]["bi_sales_timeline"])

    def test_daily_ocr_quota_enforcement(self):
        """Daily OCR quota blocks free-tier scans (limit 0) and enforces paid-tier limits atomically."""
        metric = "ocr_fast_scans"
        limit_key = "ocr_fast_daily"

        # Free tier baseline: 0 fast scans / day -> Blocked immediately
        ok, count, max_lim = EntitlementService.check_and_increment_usage(self.company.id, metric, limit_key)
        self.assertFalse(ok)
        self.assertEqual(count, 0)
        self.assertEqual(max_lim, 0)

        # Grant subscription with 2 fast scans / day
        EntitlementService.grant_enterprise_subscription(
            company_id=self.company.id,
            user_id=self.user.id,
            days=30,
            custom_limits={"ocr_fast_daily": 2, "ocr_deep_daily": 0},
            notes="OCR quota test"
        )

        # Scan 1: Allowed
        ok, count, max_lim = EntitlementService.check_and_increment_usage(self.company.id, metric, limit_key)
        self.assertTrue(ok)
        self.assertEqual(count, 1)

        # Scan 2: Allowed
        ok, count, max_lim = EntitlementService.check_and_increment_usage(self.company.id, metric, limit_key)
        self.assertTrue(ok)
        self.assertEqual(count, 2)

        # Scan 3: Blocked (Limit reached)
        ok, count, max_lim = EntitlementService.check_and_increment_usage(self.company.id, metric, limit_key)
        self.assertFalse(ok)
        self.assertEqual(count, 2)

    def test_analytics_feature_gating_across_tiers(self):
        """Analytics APIs strictly enforce tier requirements via HTTP 403 Forbidden."""
        rfm_url = reverse('rfm_analysis', kwargs={"company_id": str(self.company.id)})

        # 1. Unsubscribed / Starter tier: Blocked from RFM
        res = self.client.get(rfm_url)
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)
        self.assertTrue(res.json().get("upgrade_required"))

        # 2. Upgrade to Pro AI tier: RFM is unlocked!
        pro_plan = SubscriptionPlan.objects.get(id="pro_ai")
        Subscription.objects.create(
            company=self.company,
            user=self.user,
            plan=pro_plan,
            status="active",
            current_period_start=timezone.now(),
            current_period_end=timezone.now() + timedelta(days=365)
        )

        res = self.client.get(rfm_url)
        # RFM is authorized (returns 200 or engine calculation)
        self.assertNotEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    # ==========================================
    # 7. Double-Entry Accounting Non-Interference
    # ==========================================

    def test_subscription_payments_do_not_create_accounting_vouchers(self):
        """
        Critical Accounting Invariant:
        SaaS subscription purchases must never generate sales/receipt vouchers
        inside the tenant's books.
        """
        initial_vouchers = Voucher.objects.filter(company=self.company).count()
        initial_entries = LedgerEntry.objects.filter(company=self.company).count()

        # Complete checkout and activation
        with patch.object(RazorpayService, 'get_client', return_value=self._mock_razorpay_order_create()):
            checkout = SubscriptionService.create_checkout_order(
                company=self.company,
                user=self.user,
                plan_id="enterprise"
            )
        payment_id = f"pay_{uuid.uuid4().hex[:14]}"
        sig = RazorpayService.compute_signature(checkout["order_id"], payment_id)

        SubscriptionService.verify_and_activate_checkout(
            company=self.company,
            user=self.user,
            razorpay_order_id=checkout["order_id"],
            razorpay_payment_id=payment_id,
            razorpay_signature=sig
        )

        final_vouchers = Voucher.objects.filter(company=self.company).count()
        final_entries = LedgerEntry.objects.filter(company=self.company).count()

        # Must remain exactly zero changes in accounting ledgers
        self.assertEqual(final_vouchers, initial_vouchers, "Subscription payment must NOT create accounting vouchers!")
        self.assertEqual(final_entries, initial_entries, "Subscription payment must NOT create ledger entries!")

    # ==========================================
    # 8. Tenant Isolation & IDOR Protection
    # ==========================================

    def test_cross_tenant_invoice_download_prevented(self):
        """User cannot access or download billing invoices belonging to another company."""
        # Create invoice for other_company
        txn = PaymentTransaction.objects.create(
            transaction_number="TXN-OTHER-001",
            company=self.other_company,
            user=self.other_user,
            amount_paise=70682,
            status="captured"
        )
        other_invoice = BillingInvoice.objects.create(
            invoice_number="SL-INV-202611-0099",
            company=self.other_company,
            user=self.other_user,
            transaction=txn,
            customer_name=self.other_company.name,
            customer_email="competitor@otherstore.in",
            plan_name="Starter",
            billing_period_start=timezone.localdate(),
            billing_period_end=timezone.localdate() + timedelta(days=365),
            taxable_amount_paise=59900,
            total_amount_paise=70682,
            status="paid"
        )

        # User attempts to download other company's invoice
        url = reverse('billing-invoice-download', kwargs={"invoice_id": str(other_invoice.id)})
        # Passing company_id of own company should return 404 (not found in company)
        response = self.client.get(f"{url}?company_id={self.company.id}")
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

        # Attempting with competitor's company_id should return 403 (unauthorized company)
        response = self.client.get(f"{url}?company_id={self.other_company.id}")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    # ==========================================
    # 9. Enterprise Grant & Custom Operational Limit Overrides
    # ==========================================

    def test_grant_enterprise_subscription_and_custom_quotas(self):
        """Administrative grant of Enterprise subscription unlocks all features and custom quotas."""
        # 1. Simulate quota exhaustion on baseline free tier
        DailyUsageTracker.objects.create(
            company=self.company,
            metric="ocr_fast_scans",
            date=timezone.localdate(),
            count=2
        )
        # Verify blocked on baseline (max_limit=0)
        allowed, current, max_lim = EntitlementService.check_and_increment_usage(
            self.company.id, "ocr_fast_scans", "ocr_fast_daily"
        )
        self.assertFalse(allowed)
        self.assertEqual(current, 0)
        self.assertEqual(max_lim, 0)

        # 2. Grant Enterprise subscription with elevated quotas
        sub = EntitlementService.grant_enterprise_subscription(
            company_id=self.company.id,
            user_id=self.user.id,
            days=3650,
            custom_limits={"ocr_fast_daily": 1000, "ocr_deep_daily": 200},
            notes="Administrative test grant"
        )
        self.assertEqual(sub.status, "active")
        self.assertEqual(sub.plan_id, "enterprise")

        # 3. Verify company entitlements reflect all features and custom limits
        entitlements = EntitlementService.get_company_entitlements(self.company.id)
        self.assertTrue(entitlements["has_active_subscription"])
        self.assertEqual(entitlements["plan_id"], "enterprise")
        self.assertEqual(entitlements["limits"]["ocr_fast_daily"], 1000)
        self.assertEqual(entitlements["limits"]["ocr_deep_daily"], 200)

        # All BI & Enterprise features must be True
        for feat_key in [
            "b2b_edi_network", "sales_invoicing", "double_entry_accounting",
            "gst_compliance", "inventory_management", "banking_reconciliation",
            "offline_pwa", "audit_trail", "bi_sales_timeline", "bi_monthly_trajectory",
            "bi_brand_mix", "bi_sales_forecast", "bi_rfm_segmentation",
            "bi_inventory_turnover", "bi_pareto_matrix", "bi_churn_radar", "bi_cash_cycle"
        ]:
            self.assertTrue(
                EntitlementService.check_feature_access(self.company.id, feat_key),
                f"Feature {feat_key} must be enabled on Enterprise tier!"
            )

        # 4. Verify usage tracker was reset and subsequent OCR request succeeds
        allowed, new_count, max_lim = EntitlementService.check_and_increment_usage(
            self.company.id, "ocr_fast_scans", "ocr_fast_daily"
        )
        self.assertTrue(allowed)
        self.assertEqual(new_count, 1)
        self.assertEqual(max_lim, 1000)

    def test_revoke_subscription_restores_non_subscriber_baseline(self):
        """Revoking subscription access reverts company cleanly to non-subscriber Free Starter baseline."""
        from django.core.management import call_command
        from io import StringIO

        # 1. Grant Enterprise first
        EntitlementService.grant_enterprise_subscription(
            company_id=self.company.id,
            user_id=self.user.id,
            days=3650,
            custom_limits={"ocr_fast_daily": 1000, "ocr_deep_daily": 200},
        )
        self.assertTrue(EntitlementService.get_company_entitlements(self.company.id)["has_active_subscription"])
        self.assertTrue(EntitlementService.check_feature_access(self.company.id, "bi_cash_cycle"))

        # 2. Revoke via management command (same path used for production company downgrade)
        out = StringIO()
        call_command("revoke_enterprise_access", company_id=str(self.company.id), stdout=out)
        self.assertIn("Removed Subscriptions: 1", out.getvalue())

        # 3. Verify non-subscriber state across service & API
        self.assertIsNone(EntitlementService.get_company_subscription(self.company.id))
        self.assertIsNone(EntitlementService.get_latest_company_subscription(self.company.id))

        entitlements = EntitlementService.get_company_entitlements(self.company.id)
        self.assertFalse(entitlements["has_active_subscription"])
        self.assertFalse(entitlements["has_paid_access"])
        self.assertEqual(entitlements["access_state"], "free")
        self.assertEqual(entitlements["plan_id"], "free_tier")
        self.assertEqual(entitlements["limits"]["ocr_fast_daily"], 0)
        self.assertEqual(entitlements["limits"]["ocr_deep_daily"], 0)
        self.assertFalse(EntitlementService.check_feature_access(self.company.id, "bi_sales_forecast"))
        self.assertFalse(EntitlementService.check_feature_access(self.company.id, "bi_cash_cycle"))

        sub_res = self.client.get(reverse('billing-subscription') + f"?company_id={self.company.id}")
        self.assertEqual(sub_res.status_code, status.HTTP_200_OK)
        self.assertIsNone(sub_res.data["subscription"])
        self.assertIsNone(sub_res.data["latest_subscription"])
        self.assertEqual(sub_res.data["entitlements"]["plan_id"], "free_tier")
        self.assertFalse(sub_res.data["entitlements"]["has_active_subscription"])

    # ==========================================
    # 10. Audit Regression & Security Integrity Suite
    # ==========================================

    def test_multiple_pending_orders_do_not_collide_on_null_payment_id(self):
        """Regression (DEFECT-01): Creating multiple pending checkout orders must store NULL razorpay_payment_id cleanly."""
        with patch.object(RazorpayService, 'get_client', return_value=self._mock_razorpay_order_create()):
            c1 = SubscriptionService.create_checkout_order(self.company, self.user, "starter")
            c2 = SubscriptionService.create_checkout_order(self.company, self.user, "growth")
            c3 = SubscriptionService.create_checkout_order(self.other_company, self.other_user, "pro_ai")

        self.assertNotEqual(c1["order_id"], c2["order_id"])
        self.assertEqual(PaymentTransaction.objects.filter(razorpay_payment_id__isnull=True).count(), 3)

    def test_webhook_payment_captured_activates_subscription_and_invoice_when_callback_missed(self):
        """Regression (DEFECT-02): If client disconnects before /verify/, payment.captured webhook activates subscription + GST invoice."""
        with patch.object(RazorpayService, 'get_client', return_value=self._mock_razorpay_order_create()):
            checkout = SubscriptionService.create_checkout_order(self.company, self.user, "growth")

        order_id = checkout["order_id"]
        payment_id = f"pay_{uuid.uuid4().hex[:14]}"
        event_body = {
            "entity": "event",
            "event": "payment.captured",
            "payload": {
                "payment": {
                    "entity": {
                        "id": payment_id,
                        "order_id": order_id,
                        "amount": 176882,
                        "currency": "INR",
                        "method": "upi",
                        "status": "captured",
                    }
                }
            }
        }
        raw_bytes = json.dumps(event_body).encode('utf-8')
        sig = RazorpayService.compute_webhook_signature(raw_bytes)

        unauthed = APIClient()
        res = unauthed.post(
            reverse('billing-razorpay-webhook'),
            data=raw_bytes,
            content_type='application/json',
            HTTP_X_RAZORPAY_SIGNATURE=sig,
            HTTP_X_RAZORPAY_EVENT_ID="evt_hdr_capture_001",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)

        txn = PaymentTransaction.objects.get(razorpay_order_id=order_id)
        self.assertEqual(txn.status, "captured")
        self.assertEqual(txn.payment_method, "upi")
        self.assertIsNotNone(txn.subscription)
        self.assertEqual(txn.subscription.plan_id, "growth")
        self.assertEqual(txn.subscription.status, "active")
        self.assertTrue(BillingInvoice.objects.filter(transaction=txn, company=self.company).exists())

        entitlements = EntitlementService.get_company_entitlements(self.company.id)
        self.assertTrue(entitlements["has_active_subscription"])
        self.assertEqual(entitlements["plan_id"], "growth")
        self.assertTrue(entitlements["features"]["bi_sales_timeline"])

    def test_webhook_uses_x_razorpay_event_id_header_for_idempotency(self):
        """Regression (DEFECT-03): Live Razorpay v2 webhooks carry event ID in X-Razorpay-Event-Id header and deduplicate retries."""
        with patch.object(RazorpayService, 'get_client', return_value=self._mock_razorpay_order_create()):
            checkout = SubscriptionService.create_checkout_order(self.company, self.user, "starter")

        order_id = checkout["order_id"]
        payment_id = f"pay_{uuid.uuid4().hex[:14]}"
        raw_bytes = json.dumps({
            "entity": "event",
            "event": "payment.captured",
            "payload": {
                "payment": {
                    "entity": {
                        "id": payment_id,
                        "order_id": order_id,
                        "amount": 70682,
                        "currency": "INR",
                        "status": "captured",
                    }
                }
            }
        }).encode('utf-8')
        sig = RazorpayService.compute_webhook_signature(raw_bytes)
        unauthed = APIClient()

        res1 = unauthed.post(
            reverse('billing-razorpay-webhook'),
            data=raw_bytes,
            content_type='application/json',
            HTTP_X_RAZORPAY_SIGNATURE=sig,
            HTTP_X_RAZORPAY_EVENT_ID="evt_live_hdr_999",
        )
        self.assertEqual(res1.status_code, status.HTTP_200_OK)
        self.assertEqual(res1.json()["status"], "success")

        res2 = unauthed.post(
            reverse('billing-razorpay-webhook'),
            data=raw_bytes,
            content_type='application/json',
            HTTP_X_RAZORPAY_SIGNATURE=sig,
            HTTP_X_RAZORPAY_EVENT_ID="evt_live_hdr_999",
        )
        self.assertEqual(res2.status_code, status.HTTP_200_OK)
        self.assertEqual(res2.json()["status"], "ignored")
        self.assertEqual(res2.json()["reason"], "duplicate_event")
        self.assertEqual(WebhookEvent.objects.filter(event_id="evt_live_hdr_999").count(), 1)
        self.assertEqual(Subscription.objects.filter(company=self.company).count(), 1)

    def test_webhook_delayed_payment_failed_does_not_overwrite_captured_payment(self):
        """Regression (DEFECT-04): Delayed payment.failed event must not overwrite an already-captured transaction."""
        with patch.object(RazorpayService, 'get_client', return_value=self._mock_razorpay_order_create()):
            checkout = SubscriptionService.create_checkout_order(self.company, self.user, "starter")
        order_id = checkout["order_id"]
        payment_id = f"pay_{uuid.uuid4().hex[:14]}"
        sig = RazorpayService.compute_signature(order_id, payment_id)
        SubscriptionService.verify_and_activate_checkout(self.company, self.user, order_id, payment_id, sig)

        failed_bytes = json.dumps({
            "entity": "event",
            "event": "payment.failed",
            "payload": {
                "payment": {
                    "entity": {
                        "id": f"pay_{uuid.uuid4().hex[:14]}",
                        "order_id": order_id,
                        "error_description": "Delayed bank failure from earlier attempt",
                    }
                }
            }
        }).encode('utf-8')
        wsig = RazorpayService.compute_webhook_signature(failed_bytes)
        res = APIClient().post(
            reverse('billing-razorpay-webhook'),
            data=failed_bytes,
            content_type='application/json',
            HTTP_X_RAZORPAY_SIGNATURE=wsig,
            HTTP_X_RAZORPAY_EVENT_ID="evt_delayed_fail_001",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)

        txn = PaymentTransaction.objects.get(razorpay_order_id=order_id)
        self.assertEqual(txn.status, "captured")
        self.assertTrue(EntitlementService.get_company_entitlements(self.company.id)["has_active_subscription"])

    def test_webhook_payment_captured_rejects_amount_and_currency_mismatch(self):
        """Webhook with tampered amount or currency must reject and never activate subscription."""
        with patch.object(RazorpayService, 'get_client', return_value=self._mock_razorpay_order_create()):
            checkout = SubscriptionService.create_checkout_order(self.company, self.user, "enterprise")
        order_id = checkout["order_id"]

        bad_bytes = json.dumps({
            "entity": "event",
            "event": "payment.captured",
            "payload": {
                "payment": {
                    "entity": {
                        "id": f"pay_{uuid.uuid4().hex[:14]}",
                        "order_id": order_id,
                        "amount": 100,  # tampered 1 rupee instead of 471882 paise
                        "currency": "INR",
                    }
                }
            }
        }).encode('utf-8')
        wsig = RazorpayService.compute_webhook_signature(bad_bytes)
        res = APIClient().post(
            reverse('billing-razorpay-webhook'),
            data=bad_bytes,
            content_type='application/json',
            HTTP_X_RAZORPAY_SIGNATURE=wsig,
            HTTP_X_RAZORPAY_EVENT_ID="evt_bad_amt_001",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(Subscription.objects.filter(company=self.company).exists())

    def test_cancelled_subscription_retains_entitlements_until_period_end(self):
        """Regression (DEFECT-05): Cancelled prepaid subscription keeps entitlements active until current_period_end."""
        with patch.object(RazorpayService, 'get_client', return_value=self._mock_razorpay_order_create()):
            checkout = SubscriptionService.create_checkout_order(self.company, self.user, "growth")
        order_id = checkout["order_id"]
        payment_id = f"pay_{uuid.uuid4().hex[:14]}"
        sig = RazorpayService.compute_signature(order_id, payment_id)
        SubscriptionService.verify_and_activate_checkout(self.company, self.user, order_id, payment_id, sig)

        res = self.client.post(
            reverse('billing-subscription-cancel'),
            {"company_id": str(self.company.id), "reason": "Switching next year"},
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)

        ent = EntitlementService.get_company_entitlements(self.company.id)
        self.assertTrue(ent["has_active_subscription"])
        self.assertEqual(ent["plan_id"], "growth")
        self.assertTrue(ent["features"]["bi_sales_timeline"])

    def test_replay_captured_order_with_tampered_payment_id_or_signature_rejected(self):
        """Regression (DEFECT-06): Replaying captured order with forged signature or mismatched payment ID returns 400."""
        with patch.object(RazorpayService, 'get_client', return_value=self._mock_razorpay_order_create()):
            checkout = SubscriptionService.create_checkout_order(self.company, self.user, "starter")
        order_id = checkout["order_id"]
        payment_id = f"pay_{uuid.uuid4().hex[:14]}"
        sig = RazorpayService.compute_signature(order_id, payment_id)
        SubscriptionService.verify_and_activate_checkout(self.company, self.user, order_id, payment_id, sig)

        # 1. Tampered signature on captured order
        res_bad_sig = self.client.post(reverse('billing-checkout-verify'), {
            "company_id": str(self.company.id),
            "razorpay_order_id": order_id,
            "razorpay_payment_id": payment_id,
            "razorpay_signature": "forged_signature",
        }, format='json')
        self.assertEqual(res_bad_sig.status_code, status.HTTP_400_BAD_REQUEST)

        # 2. Mismatched payment ID even with matching signature under that mismatched ID
        other_pid = f"pay_{uuid.uuid4().hex[:14]}"
        other_sig = RazorpayService.compute_signature(order_id, other_pid)
        res_mismatch = self.client.post(reverse('billing-checkout-verify'), {
            "company_id": str(self.company.id),
            "razorpay_order_id": order_id,
            "razorpay_payment_id": other_pid,
            "razorpay_signature": other_sig,
        }, format='json')
        self.assertEqual(res_mismatch.status_code, status.HTTP_400_BAD_REQUEST)

        # Original captured status must remain intact
        self.assertEqual(PaymentTransaction.objects.get(razorpay_order_id=order_id).status, "captured")

    def test_cross_tenant_verification_and_non_owner_role_blocked(self):
        """Employee/Viewer cannot create checkout or cancel subscription; Competitor cannot verify another company's order."""
        emp = User.objects.create_user(email="emp@teststore.in", password="Password123!", role="EMPLOYEE", email_verified=True)
        UserCompany.objects.create(user=emp, company=self.company, role="EMPLOYEE")
        emp_client = APIClient()
        emp_client.force_authenticate(user=emp)

        r_create = emp_client.post(reverse('billing-checkout-create-order'), {"plan_id": "starter", "company_id": str(self.company.id)}, format='json')
        self.assertEqual(r_create.status_code, status.HTTP_403_FORBIDDEN)

        with patch.object(RazorpayService, 'get_client', return_value=self._mock_razorpay_order_create()):
            checkout = SubscriptionService.create_checkout_order(self.company, self.user, "starter")
        order_id = checkout["order_id"]
        pid = f"pay_{uuid.uuid4().hex[:14]}"
        sig = RazorpayService.compute_signature(order_id, pid)

        # Other company owner attempts to claim self.company's paid order
        other_client = APIClient()
        other_client.force_authenticate(user=self.other_user)
        r_cross = other_client.post(reverse('billing-checkout-verify'), {
            "company_id": str(self.other_company.id),
            "razorpay_order_id": order_id,
            "razorpay_payment_id": pid,
            "razorpay_signature": sig,
        }, format='json')
        self.assertEqual(r_cross.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(Subscription.objects.filter(company=self.other_company).exists())

    def test_upgrade_supersedes_previous_active_subscription_and_preserves_invoices(self):
        """Upgrading supersedes previous active subscription (no duplicate active rows) and checks intra/inter-state GST + PDF."""
        # Company 1 (UP '09' -> CGST 9% + SGST 9%) buys Starter then upgrades to Pro AI
        with patch.object(RazorpayService, 'get_client', return_value=self._mock_razorpay_order_create()):
            c1 = SubscriptionService.create_checkout_order(self.company, self.user, "starter")
            p1 = f"pay_{uuid.uuid4().hex[:14]}"
            r1 = SubscriptionService.verify_and_activate_checkout(self.company, self.user, c1["order_id"], p1, RazorpayService.compute_signature(c1["order_id"], p1))

            c2 = SubscriptionService.create_checkout_order(self.company, self.user, "pro_ai")
            p2 = f"pay_{uuid.uuid4().hex[:14]}"
            r2 = SubscriptionService.verify_and_activate_checkout(self.company, self.user, c2["order_id"], p2, RazorpayService.compute_signature(c2["order_id"], p2))

        self.assertEqual(Subscription.objects.filter(company=self.company, status="active").count(), 1)
        self.assertEqual(Subscription.objects.get(company=self.company, status="active").plan_id, "pro_ai")
        self.assertEqual(Subscription.objects.filter(company=self.company, status="completed").count(), 1)

        inv1 = BillingInvoice.objects.get(invoice_number=r1["invoice_number"])
        self.assertEqual(inv1.cgst_amount_paise, 5391)
        self.assertEqual(inv1.sgst_amount_paise, 5391)
        self.assertEqual(inv1.igst_amount_paise, 0)

        # Download invoice PDF over API
        dl_res = self.client.get(reverse('billing-invoice-download', kwargs={"invoice_id": str(inv1.id)}) + f"?company_id={self.company.id}")
        self.assertEqual(dl_res.status_code, status.HTTP_200_OK)
        self.assertEqual(dl_res["Content-Type"], "application/pdf")
        pdf_bytes = b"".join(dl_res.streaming_content) if getattr(dl_res, 'streaming', False) else dl_res.content
        if hasattr(dl_res, 'close'):
            dl_res.close()
        self.assertTrue(pdf_bytes.startswith(b"%PDF-"))

        # Company 2 (MH '27' -> IGST 18%) buys Starter
        with patch.object(RazorpayService, 'get_client', return_value=self._mock_razorpay_order_create()):
            c3 = SubscriptionService.create_checkout_order(self.other_company, self.other_user, "starter")
        p3 = f"pay_{uuid.uuid4().hex[:14]}"
        r3 = SubscriptionService.verify_and_activate_checkout(self.other_company, self.other_user, c3["order_id"], p3, RazorpayService.compute_signature(c3["order_id"], p3))
        inv3 = BillingInvoice.objects.get(invoice_number=r3["invoice_number"])
        self.assertEqual(inv3.cgst_amount_paise, 0)
        self.assertEqual(inv3.sgst_amount_paise, 0)
        self.assertEqual(inv3.igst_amount_paise, 10782)

        # Refund webhook marks captured transaction refunded
        refund_bytes = json.dumps({
            "entity": "event",
            "event": "refund.processed",
            "payload": {"refund": {"entity": {"id": f"rfnd_{uuid.uuid4().hex[:12]}", "payment_id": p3}}}
        }).encode('utf-8')
        wsig = RazorpayService.compute_webhook_signature(refund_bytes)
        wres = APIClient().post(
            reverse('billing-razorpay-webhook'),
            data=refund_bytes,
            content_type='application/json',
            HTTP_X_RAZORPAY_SIGNATURE=wsig,
            HTTP_X_RAZORPAY_EVENT_ID="evt_refund_001",
        )
        self.assertEqual(wres.status_code, status.HTTP_200_OK)
        self.assertEqual(PaymentTransaction.objects.get(razorpay_payment_id=p3).status, "refunded")

    def test_opt_in_record_subscription_invoice_as_purchase_expense(self):
        """Opt-in endpoint posts a balanced PURCHASE voucher (SaaS expense + Input GST) idempotently."""
        with patch.object(RazorpayService, 'get_client', return_value=self._mock_razorpay_order_create()):
            checkout = SubscriptionService.create_checkout_order(self.company, self.user, "starter")
        pay_id = f"pay_{uuid.uuid4().hex[:14]}"
        sig = RazorpayService.compute_signature(checkout["order_id"], pay_id)
        res = SubscriptionService.verify_and_activate_checkout(
            self.company, self.user, checkout["order_id"], pay_id, sig
        )
        inv = BillingInvoice.objects.get(invoice_number=res["invoice_number"])

        # Before opt-in: no PURCHASE voucher created
        self.assertEqual(
            Voucher.objects.filter(company=self.company, voucher_type='PURCHASE', reference_number=inv.invoice_number).count(),
            0,
        )

        url = reverse('billing-invoice-record-purchase', kwargs={"invoice_id": str(inv.id)})
        resp1 = self.client.post(url, {"company_id": str(self.company.id)}, format="json")
        self.assertEqual(resp1.status_code, status.HTTP_201_CREATED)
        self.assertTrue(resp1.data["success"])
        self.assertFalse(resp1.data["already_recorded"])

        vch = Voucher.objects.get(id=resp1.data["voucher_id"])
        self.assertEqual(vch.voucher_type, "PURCHASE")
        self.assertEqual(vch.reference_number, inv.invoice_number)
        self.assertEqual(vch.status, "POSTED")
        self.assertEqual(vch.party_ledger.name, "SriLekh Accounting Cloud")

        entries = LedgerEntry.objects.filter(voucher=vch)
        dr_sum = sum(e.debit_amount for e in entries)
        cr_sum = sum(e.credit_amount for e in entries)
        self.assertEqual(dr_sum, cr_sum)
        self.assertEqual(dr_sum, inv.total_amount_rupees)

        # Second call is idempotent
        resp2 = self.client.post(url, {"company_id": str(self.company.id)}, format="json")
        self.assertEqual(resp2.status_code, status.HTTP_200_OK)
        self.assertTrue(resp2.data["already_recorded"])
        self.assertEqual(resp2.data["voucher_id"], str(vch.id))

        # Invoice list reflects recorded_voucher_id
        list_res = self.client.get(reverse('billing-invoices-list') + f"?company_id={self.company.id}")
        self.assertEqual(list_res.status_code, status.HTTP_200_OK)
        matched = [row for row in list_res.data["invoices"] if row["id"] == str(inv.id)][0]
        self.assertEqual(matched["recorded_voucher_id"], str(vch.id))
        self.assertEqual(matched["recorded_voucher_number"], vch.voucher_number)

        # Tenant isolation: other company cannot record this invoice
        other_client = APIClient()
        other_client.force_authenticate(user=self.other_user)
        other_res = other_client.post(url, {"company_id": str(self.other_company.id)}, format="json")
        self.assertEqual(other_res.status_code, status.HTTP_404_NOT_FOUND)


