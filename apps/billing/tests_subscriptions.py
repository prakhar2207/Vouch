import json
import uuid
from datetime import timedelta
from unittest.mock import patch, MagicMock
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework import status

from apps.accounts.models import User
from apps.companies.models import Company, UserCompany
from apps.billing.models import (
    SubscriptionPlan,
    Subscription,
    SubscriptionPeriod,
    PlanChangeHistory,
    PaymentTransaction,
    BillingInvoice,
    WebhookEvent,
)
from apps.billing.services.entitlement_service import EntitlementService
from apps.billing.services.subscription_service import SubscriptionService
from apps.billing.services.razorpay_service import RazorpayService


@override_settings(
    RAZORPAY_KEY_ID="rzp_test_unit_test_key",
    RAZORPAY_KEY_SECRET="unit_test_secret_key_value",
    RAZORPAY_WEBHOOK_SECRET="unit_test_webhook_secret",
)
class RazorpayRecurringSubscriptionTests(TestCase):
    """
    Comprehensive test suite for Razorpay Plans, Subscriptions, Authentication,
    Webhooks, Dunning/Grace, Plan Changes, Pause/Resume/Cancel, Reconciliation,
    Invoicing, and Tenant Isolation.
    """

    def setUp(self):
        EntitlementService.sync_default_plans()

        self.user = User.objects.create_user(
            email="subowner@teststore.in",
            password="StrongPassword123!",
            first_name="Sub",
            last_name="Owner",
            role="OWNER",
            email_verified=True,
        )
        self.company = Company.objects.create(
            name="Test Recurring Store Pvt Ltd",
            gstin="09AAACT2727Q1ZP",
            state_code="09",
            state_name="Uttar Pradesh",
            email="subowner@teststore.in",
        )
        UserCompany.objects.create(user=self.user, company=self.company, role="OWNER")

        self.other_user = User.objects.create_user(
            email="other@competitor.in",
            password="StrongPassword123!",
            first_name="Other",
            last_name="Owner",
            role="OWNER",
            email_verified=True,
        )
        self.other_company = Company.objects.create(
            name="Other Store Pvt Ltd",
            gstin="27AABCT1234D1ZR",
            state_code="27",
            state_name="Maharashtra",
            email="other@competitor.in",
        )
        UserCompany.objects.create(user=self.other_user, company=self.other_company, role="OWNER")

        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

    def _mock_rzp_client(self, *, plan_id="plan_rzp_test_001", sub_id="sub_rzp_test_001", payment_method="card", amount=19942):
        mock_client = MagicMock()
        mock_client.plan.create.side_effect = lambda data: {
            "id": plan_id,
            "entity": "plan",
            "period": data["period"],
            "interval": data["interval"],
            "item": data["item"],
        }
        mock_client.subscription.create.side_effect = lambda data: {
            "id": sub_id,
            "entity": "subscription",
            "plan_id": data["plan_id"],
            "status": "created",
            "total_count": data["total_count"],
            "paid_count": 0,
            "remaining_count": data["total_count"],
            "quantity": data.get("quantity", 1),
            "short_url": f"https://rzp.io/i/{sub_id}",
        }
        mock_client.subscription.fetch.side_effect = lambda sid: {
            "id": sid,
            "status": "active",
            "paid_count": 1,
            "remaining_count": 119,
            "charge_at": int((timezone.now() + timedelta(days=30)).timestamp()),
            "current_start": int(timezone.now().timestamp()),
            "current_end": int((timezone.now() + timedelta(days=30)).timestamp()),
            "payment_method": payment_method,
        }
        mock_client.payment.fetch.side_effect = lambda pid: {
            "id": pid,
            "status": "captured",
            "amount": amount,
            "currency": "INR",
            "method": payment_method,
            "subscription_id": sub_id,
            "invoice_id": f"inv_{pid}",
        }
        mock_client.invoice.fetch.side_effect = lambda iid: {
            "id": iid,
            "subscription_id": sub_id,
            "status": "paid",
        }
        mock_client.subscription.edit.side_effect = lambda sid, data: {
            "id": sid,
            "plan_id": data.get("plan_id"),
            "status": "active",
        }
        mock_client.subscription.cancel.side_effect = lambda sid, data: {
            "id": sid,
            "status": "cancelled",
        }
        mock_client.subscription.pause.side_effect = lambda sid, data: {"id": sid, "status": "paused"}
        mock_client.subscription.resume.side_effect = lambda sid, data: {
            "id": sid,
            "status": "active",
            "charge_at": int((timezone.now() + timedelta(days=30)).timestamp()),
        }
        mock_client.subscription.cancel_scheduled_changes.side_effect = lambda sid: {"id": sid}
        mock_client.invoice.all.side_effect = lambda params: {"items": []}
        return mock_client

    # A & B. Plan Sync + Subscription Creation
    def test_plan_sync_and_subscription_creation_reuses_plan(self):
        mock_client = self._mock_rzp_client(plan_id="plan_rzp_growth_mo", sub_id="sub_001")
        with patch.object(RazorpayService, "get_client", return_value=mock_client):
            res = self.client.post(
                reverse("billing-subscriptions-create"),
                {"plan_id": "growth_monthly", "company_id": str(self.company.id)},
                format="json",
            )
            self.assertEqual(res.status_code, status.HTTP_201_CREATED)
            self.assertEqual(res.json()["subscription_id"], "sub_001")
            self.assertEqual(mock_client.plan.create.call_count, 1)

            # Second checkout on same plan must reuse persisted Razorpay plan_id
            mock_client.subscription.create.side_effect = lambda data: {
                "id": "sub_002",
                "plan_id": data["plan_id"],
                "status": "created",
                "total_count": data["total_count"],
                "remaining_count": data["total_count"],
            }
            res2 = self.client.post(
                reverse("billing-subscriptions-create"),
                {"plan_id": "growth_monthly", "company_id": str(self.company.id)},
                format="json",
            )
            self.assertEqual(res2.status_code, status.HTTP_201_CREATED)
            self.assertEqual(mock_client.plan.create.call_count, 1)

    def test_subscription_creation_rejects_invalid_plan_and_wrong_company(self):
        res_bad = self.client.post(
            reverse("billing-subscriptions-create"),
            {"plan_id": "nonexistent_tier", "company_id": str(self.company.id)},
            format="json",
        )
        self.assertEqual(res_bad.status_code, status.HTTP_400_BAD_REQUEST)

        res_other = self.client.post(
            reverse("billing-subscriptions-create"),
            {"plan_id": "growth_monthly", "company_id": str(self.other_company.id)},
            format="json",
        )
        self.assertIn(res_other.status_code, (status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND))

    # C. Authentication Verification (Immediate, Future start_at, Invalid Signature, Replay)
    def test_verify_subscription_checkout_immediate_and_idempotent(self):
        mock_client = self._mock_rzp_client(plan_id="plan_rzp_gm", sub_id="sub_auth_1", amount=19942)
        with patch.object(RazorpayService, "get_client", return_value=mock_client):
            self.client.post(
                reverse("billing-subscriptions-create"),
                {"plan_id": "growth_monthly", "company_id": str(self.company.id)},
                format="json",
            )
            sig = RazorpayService.compute_subscription_signature("sub_auth_1", "pay_auth_1")
            v_res = self.client.post(
                reverse("billing-subscriptions-verify"),
                {
                    "company_id": str(self.company.id),
                    "razorpay_subscription_id": "sub_auth_1",
                    "razorpay_payment_id": "pay_auth_1",
                    "razorpay_signature": sig,
                },
                format="json",
            )
            self.assertEqual(v_res.status_code, status.HTTP_200_OK)
            self.assertEqual(v_res.json()["status"], "active")
            self.assertTrue(EntitlementService.check_feature_access(self.company.id, "bi_sales_timeline"))

            # Idempotent replay
            v_res2 = self.client.post(
                reverse("billing-subscriptions-verify"),
                {
                    "company_id": str(self.company.id),
                    "razorpay_subscription_id": "sub_auth_1",
                    "razorpay_payment_id": "pay_auth_1",
                    "razorpay_signature": sig,
                },
                format="json",
            )
            self.assertEqual(v_res2.status_code, status.HTTP_200_OK)
            self.assertTrue(v_res2.json().get("already_processed"))
            self.assertEqual(BillingInvoice.objects.filter(company=self.company).count(), 1)

    def test_verify_subscription_future_start_stays_authenticated_not_active(self):
        mock_client = self._mock_rzp_client(plan_id="plan_rzp_gm2", sub_id="sub_fut_1", amount=500)
        mock_client.subscription.fetch.side_effect = lambda sid: {
            "id": sid,
            "status": "authenticated",
            "paid_count": 0,
            "remaining_count": 120,
            "payment_method": "card",
        }
        future_start = (timezone.now() + timedelta(days=7)).isoformat()
        with patch.object(RazorpayService, "get_client", return_value=mock_client):
            self.client.post(
                reverse("billing-subscriptions-create"),
                {"plan_id": "growth_monthly", "company_id": str(self.company.id), "start_at": future_start},
                format="json",
            )
            sig = RazorpayService.compute_subscription_signature("sub_fut_1", "pay_fut_1")
            v_res = self.client.post(
                reverse("billing-subscriptions-verify"),
                {
                    "company_id": str(self.company.id),
                    "razorpay_subscription_id": "sub_fut_1",
                    "razorpay_payment_id": "pay_fut_1",
                    "razorpay_signature": sig,
                },
                format="json",
            )
            self.assertEqual(v_res.status_code, status.HTTP_200_OK)
            self.assertEqual(v_res.json()["status"], "authenticated")
            ent = EntitlementService.get_company_entitlements(self.company.id)
            self.assertFalse(ent["has_paid_access"])
            self.assertEqual(ent["access_state"], "scheduled_future_start")

    def test_verify_rejects_bad_signature(self):
        mock_client = self._mock_rzp_client(sub_id="sub_bad_sig")
        with patch.object(RazorpayService, "get_client", return_value=mock_client):
            self.client.post(
                reverse("billing-subscriptions-create"),
                {"plan_id": "growth_monthly", "company_id": str(self.company.id)},
                format="json",
            )
            res = self.client.post(
                reverse("billing-subscriptions-verify"),
                {
                    "company_id": str(self.company.id),
                    "razorpay_subscription_id": "sub_bad_sig",
                    "razorpay_payment_id": "pay_bad_sig",
                    "razorpay_signature": "tampered_sig",
                },
                format="json",
            )
            self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    # D & E. Webhooks: Recurring Charge, Duplicate, Pending Grace, Halted, Out-of-Order
    def _post_webhook(self, payload: dict, event_id: str):
        raw = json.dumps(payload).encode("utf-8")
        sig = RazorpayService.compute_webhook_signature(raw)
        return self.client.post(
            reverse("billing-razorpay-webhook"),
            data=raw,
            content_type="application/json",
            HTTP_X_RAZORPAY_SIGNATURE=sig,
            HTTP_X_RAZORPAY_EVENT_ID=event_id,
        )

    def test_recurring_charge_pending_grace_halted_and_recovery_webhooks(self):
        plan = SubscriptionPlan.objects.get(id="growth_monthly")
        sub = Subscription.objects.create(
            company=self.company,
            user=self.user,
            plan=plan,
            billing_interval="monthly",
            subscription_mode="recurring",
            razorpay_subscription_id="sub_wh_1",
            razorpay_plan_id="plan_gm",
            status="created",
            total_count=120,
            remaining_count=120,
            current_period_end=timezone.now() + timedelta(days=30),
        )

        # 1. subscription.charged (Cycle 1)
        now_ts = int(timezone.now().timestamp())
        end_ts = int((timezone.now() + timedelta(days=30)).timestamp())
        res1 = self._post_webhook(
            {
                "event": "subscription.charged",
                "payload": {
                    "subscription": {"entity": {"id": "sub_wh_1", "status": "active", "paid_count": 1, "remaining_count": 119, "current_start": now_ts, "current_end": end_ts, "charge_at": end_ts}},
                    "payment": {"entity": {"id": "pay_cyc_1", "amount": 19942, "currency": "INR", "method": "card", "invoice_id": "inv_cyc_1"}},
                },
            },
            "evt_chg_1",
        )
        self.assertEqual(res1.status_code, status.HTTP_200_OK)
        sub.refresh_from_db()
        self.assertEqual(sub.status, "active")
        self.assertEqual(sub.paid_count, 1)
        self.assertEqual(SubscriptionPeriod.objects.filter(subscription=sub).count(), 1)
        self.assertEqual(BillingInvoice.objects.filter(subscription=sub).count(), 1)

        # Duplicate webhook event must not extend or create second invoice
        res_dup = self._post_webhook(
            {
                "event": "subscription.charged",
                "payload": {
                    "subscription": {"entity": {"id": "sub_wh_1", "status": "active", "paid_count": 1, "current_start": now_ts, "current_end": end_ts}},
                    "payment": {"entity": {"id": "pay_cyc_1", "amount": 19942, "currency": "INR"}},
                },
            },
            "evt_chg_1",
        )
        self.assertEqual(res_dup.json()["status"], "ignored")
        self.assertEqual(BillingInvoice.objects.filter(subscription=sub).count(), 1)

        # 2. subscription.pending -> grace period active
        res_pend = self._post_webhook(
            {"event": "subscription.pending", "payload": {"subscription": {"entity": {"id": "sub_wh_1", "status": "pending"}}}},
            "evt_pend_1",
        )
        self.assertEqual(res_pend.status_code, status.HTTP_200_OK)
        ent_pend = EntitlementService.get_company_entitlements(self.company.id)
        self.assertTrue(ent_pend["has_paid_access"])
        self.assertTrue(ent_pend["in_grace_period"])
        self.assertTrue(ent_pend["payment_recovery_required"])

        # 3. subscription.halted -> access suspended
        self._post_webhook(
            {"event": "subscription.halted", "payload": {"subscription": {"entity": {"id": "sub_wh_1", "status": "halted"}}}},
            "evt_halt_1",
        )
        ent_halt = EntitlementService.get_company_entitlements(self.company.id)
        self.assertFalse(ent_halt["has_paid_access"])
        self.assertTrue(ent_halt["is_suspended"])
        self.assertEqual(ent_halt["access_state"], "halted")

        # 4. Recovery charge -> restores active & creates cycle 2
        end2_ts = int((timezone.now() + timedelta(days=60)).timestamp())
        self._post_webhook(
            {
                "event": "subscription.charged",
                "payload": {
                    "subscription": {"entity": {"id": "sub_wh_1", "status": "active", "paid_count": 2, "remaining_count": 118, "current_start": end_ts, "current_end": end2_ts, "charge_at": end2_ts}},
                    "payment": {"entity": {"id": "pay_cyc_2", "amount": 19942, "currency": "INR", "method": "card", "invoice_id": "inv_cyc_2"}},
                },
            },
            "evt_chg_2",
        )
        sub.refresh_from_db()
        self.assertEqual(sub.status, "active")
        self.assertEqual(SubscriptionPeriod.objects.filter(subscription=sub).count(), 2)
        self.assertTrue(EntitlementService.get_company_entitlements(self.company.id)["has_paid_access"])

    # F. Plan Change, UPI Restriction, Pause/Resume, Cancel at Cycle End vs Immediate
    def test_plan_change_pause_resume_and_cancel_lifecycle(self):
        mock_client = self._mock_rzp_client(plan_id="plan_rzp_pro_mo", sub_id="sub_life_1", payment_method="card", amount=19942)
        growth_mo = SubscriptionPlan.objects.get(id="growth_monthly")
        sub = Subscription.objects.create(
            company=self.company,
            user=self.user,
            plan=growth_mo,
            billing_interval="monthly",
            subscription_mode="recurring",
            razorpay_subscription_id="sub_life_1",
            razorpay_plan_id="plan_gm",
            status="active",
            payment_method_type="card",
            total_count=120,
            paid_count=1,
            remaining_count=119,
            current_period_end=timezone.now() + timedelta(days=25),
        )

        with patch.object(RazorpayService, "get_client", return_value=mock_client):
            # Upgrade scheduled at cycle_end
            chg_res = self.client.post(
                reverse("billing-subscriptions-change-plan"),
                {"company_id": str(self.company.id), "new_plan_id": "pro_ai_monthly", "schedule_mode": "cycle_end"},
                format="json",
            )
            self.assertEqual(chg_res.status_code, status.HTTP_200_OK)
            self.assertEqual(chg_res.json()["change_type"], "upgrade")
            sub.refresh_from_db()
            self.assertEqual(sub.pending_plan_id, "pro_ai_monthly")
            self.assertEqual(PlanChangeHistory.objects.filter(subscription=sub, status="pending").count(), 1)

            # Cancel pending change
            c_pend = self.client.post(
                reverse("billing-subscriptions-cancel-pending"),
                {"company_id": str(self.company.id)},
                format="json",
            )
            self.assertEqual(c_pend.status_code, status.HTTP_200_OK)
            sub.refresh_from_db()
            self.assertIsNone(sub.pending_plan_id)

            # Pause & Resume
            p_res = self.client.post(reverse("billing-subscriptions-pause"), {"company_id": str(self.company.id)}, format="json")
            self.assertEqual(p_res.status_code, status.HTTP_200_OK)
            self.assertFalse(EntitlementService.get_company_entitlements(self.company.id)["has_paid_access"])

            r_res = self.client.post(reverse("billing-subscriptions-resume"), {"company_id": str(self.company.id)}, format="json")
            self.assertEqual(r_res.status_code, status.HTTP_200_OK)
            self.assertTrue(EntitlementService.get_company_entitlements(self.company.id)["has_paid_access"])

            # Cancel at cycle end -> retains prepaid access
            can_res = self.client.post(
                reverse("billing-subscription-cancel"),
                {"company_id": str(self.company.id), "cancel_at_cycle_end": True},
                format="json",
            )
            self.assertEqual(can_res.status_code, status.HTTP_200_OK)
            ent = EntitlementService.get_company_entitlements(self.company.id)
            self.assertTrue(ent["has_paid_access"])
            self.assertEqual(ent["access_state"], "cancelled_prepaid")

            # Stale activated webhook must NOT reactivate cancelled subscription
            self._post_webhook(
                {"event": "subscription.activated", "payload": {"subscription": {"entity": {"id": "sub_life_1", "status": "active"}}}},
                "evt_stale_act_1",
            )
            sub.refresh_from_db()
            self.assertEqual(sub.status, "cancelled")

    def test_upi_autopay_blocks_in_place_plan_change(self):
        growth_mo = SubscriptionPlan.objects.get(id="growth_monthly")
        Subscription.objects.create(
            company=self.company,
            user=self.user,
            plan=growth_mo,
            billing_interval="monthly",
            subscription_mode="recurring",
            razorpay_subscription_id="sub_upi_1",
            status="active",
            payment_method_type="upi",
            current_period_end=timezone.now() + timedelta(days=20),
        )
        res = self.client.post(
            reverse("billing-subscriptions-change-plan"),
            {"company_id": str(self.company.id), "new_plan_id": "pro_ai_monthly"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("UPI AutoPay", res.json()["error"])

    # Reconciliation & Refund Credit Note
    def test_reconciliation_repairs_missed_webhook_invoice_and_refund_marks_credit_note(self):
        growth_mo = SubscriptionPlan.objects.get(id="growth_monthly")
        sub = Subscription.objects.create(
            company=self.company,
            user=self.user,
            plan=growth_mo,
            billing_interval="monthly",
            subscription_mode="recurring",
            razorpay_subscription_id="sub_rec_1",
            razorpay_plan_id="plan_gm",
            status="created",
            current_period_end=timezone.now() + timedelta(days=30),
        )
        mock_client = self._mock_rzp_client(sub_id="sub_rec_1")
        now_ts = int(timezone.now().timestamp())
        end_ts = int((timezone.now() + timedelta(days=30)).timestamp())
        mock_client.invoice.all.side_effect = lambda params: {
            "items": [{
                "id": "inv_missed_1",
                "status": "paid",
                "payment_id": "pay_missed_1",
                "amount_paid": 19942,
                "currency": "INR",
                "billing_start": now_ts,
                "billing_end": end_ts,
            }]
        }

        with patch.object(RazorpayService, "get_client", return_value=mock_client):
            rec_res = self.client.post(
                reverse("billing-subscriptions-reconcile"),
                {"company_id": str(self.company.id)},
                format="json",
            )
            self.assertEqual(rec_res.status_code, status.HTTP_200_OK)
            self.assertEqual(rec_res.json()["repaired_invoices"], 1)
            sub.refresh_from_db()
            self.assertEqual(sub.status, "active")

        # Refund webhook marks invoice refunded and generates credit note number
        self._post_webhook(
            {"event": "refund.processed", "payload": {"refund": {"entity": {"id": "rfnd_1", "payment_id": "pay_missed_1", "amount": 19942}}}},
            "evt_rfnd_1",
        )
        inv = BillingInvoice.objects.get(razorpay_invoice_id="inv_missed_1")
        self.assertEqual(inv.status, "refunded")
        self.assertTrue(inv.credit_note_number.startswith("SL-CN-"))


@override_settings(
    RAZORPAY_KEY_ID="rzp_test_unit_test_key",
    RAZORPAY_KEY_SECRET="unit_test_secret_key_value",
    RAZORPAY_WEBHOOK_SECRET="unit_test_webhook_secret",
)
class RazorpayCertificationRemediationTests(TestCase):
    """
    Targeted certification suite verifying P0/P1 remediations:
    - Fail-closed verify_subscription_checkout (gateway timeouts, failed/refunded/authorized, mismatch, unrelated, retry)
    - Calendar-aware _compute_period_end (Jan 31, leap/non-leap Feb, quarterly, annual, UTC/local)
    - Auth-only vs recurring charge separation
    - Lifecycle & webhook out-of-order / recovery durability
    """

    def setUp(self):
        EntitlementService.sync_default_plans()
        self.user = User.objects.create_user(
            email="certowner@teststore.in",
            password="StrongPassword123!",
            first_name="Cert",
            last_name="Owner",
            role="OWNER",
            email_verified=True,
        )
        self.company = Company.objects.create(
            name="Cert Test Store Pvt Ltd",
            gstin="09AAACT2727Q1ZP",
            state_code="09",
            state_name="Uttar Pradesh",
            email="certowner@teststore.in",
        )
        UserCompany.objects.create(user=self.user, company=self.company, role="OWNER")
        self.other_company = Company.objects.create(
            name="Unrelated Store Pvt Ltd",
            gstin="27AABCT1234D1ZR",
            state_code="27",
            state_name="Maharashtra",
            email="othercert@teststore.in",
        )
        self.plan = SubscriptionPlan.objects.get(id="growth_monthly")
        self.sub = Subscription.objects.create(
            company=self.company,
            user=self.user,
            plan=self.plan,
            billing_interval="monthly",
            subscription_mode="recurring",
            razorpay_subscription_id="sub_cert_001",
            razorpay_plan_id="plan_cert_gm",
            status="created",
            total_count=120,
            remaining_count=120,
            current_period_end=timezone.now() + timedelta(days=30),
        )

    def _assert_no_paid_artifacts(self):
        self.assertEqual(PaymentTransaction.objects.filter(company=self.company, status="captured").count(), 0)
        self.assertEqual(SubscriptionPeriod.objects.filter(company=self.company, status="paid").count(), 0)
        self.assertEqual(BillingInvoice.objects.filter(company=self.company).count(), 0)
        ent = EntitlementService.get_company_entitlements(self.company.id)
        self.assertFalse(ent["has_paid_access"])

    def _mock_gateway(self, payment_payload, sub_payload, invoice_payload=None):
        mock_client = MagicMock()
        if isinstance(payment_payload, Exception):
            mock_client.payment.fetch.side_effect = payment_payload
        else:
            mock_client.payment.fetch.side_effect = lambda pid: payment_payload
        if isinstance(sub_payload, Exception):
            mock_client.subscription.fetch.side_effect = sub_payload
        else:
            mock_client.subscription.fetch.side_effect = lambda sid: sub_payload
        if invoice_payload is not None:
            mock_client.invoice.fetch.side_effect = lambda iid: invoice_payload
        return mock_client

    # --- P0: Fail-Closed Verify Tests ---
    def test_verify_fails_closed_on_payment_fetch_timeout_and_allows_retry(self):
        import requests
        sig = RazorpayService.compute_subscription_signature("sub_cert_001", "pay_timeout_1")
        failing_client = self._mock_gateway(
            requests.exceptions.ReadTimeout("timeout"),
            {"id": "sub_cert_001", "status": "active"},
        )
        from apps.billing.services.razorpay_service import RazorpayAPIError
        with patch.object(RazorpayService, "get_client", return_value=failing_client):
            with self.assertRaises(RazorpayAPIError):
                SubscriptionService.verify_subscription_checkout(
                    self.company, self.user, "sub_cert_001", "pay_timeout_1", sig
                )

        self.sub.refresh_from_db()
        self.assertEqual(self.sub.status, "created")
        self.assertEqual(self.sub.mandate_status, "verification_pending")
        self.assertIn("pending_checkout_verification", self.sub.metadata)
        self._assert_no_paid_artifacts()

        # Retry after gateway recovers
        now_ts = int(timezone.now().timestamp())
        end_ts = int((timezone.now() + timedelta(days=30)).timestamp())
        recover_client = self._mock_gateway(
            {"id": "pay_timeout_1", "status": "captured", "amount": 19942, "currency": "INR", "method": "card", "subscription_id": "sub_cert_001", "invoice_id": "inv_retry_1"},
            {"id": "sub_cert_001", "status": "active", "paid_count": 1, "remaining_count": 119, "current_start": now_ts, "current_end": end_ts, "charge_at": end_ts},
        )
        with patch.object(RazorpayService, "get_client", return_value=recover_client):
            res = SubscriptionService.verify_subscription_checkout(
                self.company, self.user, "sub_cert_001", "pay_timeout_1", sig
            )
        self.assertTrue(res["success"])
        self.sub.refresh_from_db()
        self.assertEqual(self.sub.status, "active")
        self.assertNotIn("pending_checkout_verification", self.sub.metadata)
        self.assertEqual(PaymentTransaction.objects.filter(company=self.company, status="captured").count(), 1)
        self.assertEqual(SubscriptionPeriod.objects.filter(company=self.company, status="paid").count(), 1)
        self.assertEqual(BillingInvoice.objects.filter(company=self.company).count(), 1)

    def test_verify_fails_closed_on_subscription_fetch_timeout(self):
        import requests
        from apps.billing.services.razorpay_service import RazorpayAPIError
        sig = RazorpayService.compute_subscription_signature("sub_cert_001", "pay_sub_timeout")
        failing_client = self._mock_gateway(
            {"id": "pay_sub_timeout", "status": "captured", "amount": 19942, "currency": "INR", "subscription_id": "sub_cert_001"},
            requests.exceptions.ConnectTimeout("sub fetch timeout"),
        )
        with patch.object(RazorpayService, "get_client", return_value=failing_client):
            with self.assertRaises(RazorpayAPIError):
                SubscriptionService.verify_subscription_checkout(
                    self.company, self.user, "sub_cert_001", "pay_sub_timeout", sig
                )
        self._assert_no_paid_artifacts()

    def test_verify_rejects_failed_refunded_uncaptured_unrelated_mismatch_and_wrong_company(self):
        from rest_framework.exceptions import ValidationError
        now_ts = int(timezone.now().timestamp())
        end_ts = int((timezone.now() + timedelta(days=30)).timestamp())
        sub_ok = {"id": "sub_cert_001", "status": "active", "paid_count": 1, "current_start": now_ts, "current_end": end_ts}

        bad_payments = [
            ("pay_fail", {"id": "pay_fail", "status": "failed", "amount": 19942, "currency": "INR", "subscription_id": "sub_cert_001"}),
            ("pay_ref", {"id": "pay_ref", "status": "refunded", "amount": 19942, "currency": "INR", "subscription_id": "sub_cert_001"}),
            ("pay_auth_only", {"id": "pay_auth_only", "status": "authorized", "amount": 19942, "currency": "INR", "subscription_id": "sub_cert_001"}),
            ("pay_unrel_sub", {"id": "pay_unrel_sub", "status": "captured", "amount": 19942, "currency": "INR", "subscription_id": "sub_OTHER"}),
            ("pay_no_link", {"id": "pay_no_link", "status": "captured", "amount": 19942, "currency": "INR", "order_id": "order_123"}),
            ("pay_amt_bad", {"id": "pay_amt_bad", "status": "captured", "amount": 100, "currency": "INR", "subscription_id": "sub_cert_001"}),
            ("pay_curr_bad", {"id": "pay_curr_bad", "status": "captured", "amount": 19942, "currency": "USD", "subscription_id": "sub_cert_001"}),
        ]
        for pid, pay_data in bad_payments:
            sig = RazorpayService.compute_subscription_signature("sub_cert_001", pid)
            mc = self._mock_gateway(pay_data, sub_ok)
            with patch.object(RazorpayService, "get_client", return_value=mc):
                with self.assertRaises(ValidationError, msg=f"Should reject {pid}"):
                    SubscriptionService.verify_subscription_checkout(
                        self.company, self.user, "sub_cert_001", pid, sig
                    )
            self._assert_no_paid_artifacts()

        # Wrong company
        sig_wc = RazorpayService.compute_subscription_signature("sub_cert_001", "pay_wc")
        with self.assertRaises(ValidationError):
            SubscriptionService.verify_subscription_checkout(
                self.other_company, self.user, "sub_cert_001", "pay_wc", sig_wc
            )

    # --- P1: Calendar-Aware Period Calculation Tests ---
    def test_calendar_aware_compute_period_end_boundaries(self):
        from datetime import datetime, timezone as dt_tz
        from apps.billing.services.subscription_service import _compute_period_end

        monthly_plan = SubscriptionPlan.objects.get(id="growth_monthly")
        quarterly_plan = SubscriptionPlan.objects.get(id="growth_quarterly")
        annual_plan = SubscriptionPlan.objects.get(id="growth")

        # Jan -> Feb (normal)
        d1 = datetime(2025, 1, 15, 10, 30, tzinfo=dt_tz.utc)
        self.assertEqual(_compute_period_end(d1, monthly_plan), datetime(2025, 2, 15, 10, 30, tzinfo=dt_tz.utc))
        # Jan 31 -> Feb 28 (non-leap) and Feb 29 (leap)
        d_jan31_nonleap = datetime(2025, 1, 31, 12, 0, tzinfo=dt_tz.utc)
        self.assertEqual(_compute_period_end(d_jan31_nonleap, monthly_plan), datetime(2025, 2, 28, 12, 0, tzinfo=dt_tz.utc))
        d_jan31_leap = datetime(2024, 1, 31, 12, 0, tzinfo=dt_tz.utc)
        self.assertEqual(_compute_period_end(d_jan31_leap, monthly_plan), datetime(2024, 2, 29, 12, 0, tzinfo=dt_tz.utc))
        # Quarterly boundaries
        self.assertEqual(_compute_period_end(d_jan31_nonleap, quarterly_plan), datetime(2025, 4, 30, 12, 0, tzinfo=dt_tz.utc))
        # Annual leap year boundaries
        d_feb29 = datetime(2024, 2, 29, 18, 45, tzinfo=dt_tz.utc)
        end_ann = _compute_period_end(d_feb29, annual_plan)
        self.assertEqual(end_ann, datetime(2025, 2, 28, 18, 45, tzinfo=dt_tz.utc))
        self.assertTrue(timezone.is_aware(end_ann))
        # UTC -> Asia/Kolkata local date conversion (18:45 UTC + 05:30 = next day 00:15 IST)
        from zoneinfo import ZoneInfo
        self.assertEqual(timezone.localdate(end_ann, timezone=ZoneInfo("Asia/Kolkata")).isoformat(), "2025-03-01")

    # --- P1: Authentication vs Recurring Charge Separation ---
    def test_auth_only_payment_does_not_create_paid_period_or_invoice(self):
        self.sub.start_at = timezone.now() + timedelta(days=7)
        self.sub.save(update_fields=["start_at"])
        sig = RazorpayService.compute_subscription_signature("sub_cert_001", "pay_auth_500")
        mc = self._mock_gateway(
            {"id": "pay_auth_500", "status": "captured", "amount": 500, "currency": "INR", "method": "upi", "subscription_id": "sub_cert_001"},
            {"id": "sub_cert_001", "status": "authenticated", "paid_count": 0, "remaining_count": 120},
        )
        with patch.object(RazorpayService, "get_client", return_value=mc):
            res = SubscriptionService.verify_subscription_checkout(
                self.company, self.user, "sub_cert_001", "pay_auth_500", sig
            )
        self.assertTrue(res["auth_only"])
        self.assertIsNone(res["invoice_number"])
        self.assertEqual(PaymentTransaction.objects.filter(company=self.company, transaction_type="subscription_auth").count(), 1)
        self.assertEqual(SubscriptionPeriod.objects.filter(subscription=self.sub).count(), 0)
        self.assertEqual(BillingInvoice.objects.filter(company=self.company).count(), 0)
        self.assertFalse(EntitlementService.get_company_entitlements(self.company.id)["has_paid_access"])

        # Real cycle #1 charge lands later via subscription.charged webhook -> creates Cycle #1 period + invoice
        now_ts = int(timezone.now().timestamp())
        end_ts = int((timezone.now() + timedelta(days=30)).timestamp())
        payload = {
            "event": "subscription.charged",
            "payload": {
                "subscription": {"entity": {"id": "sub_cert_001", "status": "active", "paid_count": 1, "remaining_count": 119, "current_start": now_ts, "current_end": end_ts, "charge_at": end_ts}},
                "payment": {"entity": {"id": "pay_cycle_1", "status": "captured", "amount": 19942, "currency": "INR", "method": "upi", "invoice_id": "inv_c1"}},
            },
        }
        raw = json.dumps(payload).encode("utf-8")
        wh_sig = RazorpayService.compute_webhook_signature(raw)
        SubscriptionService.process_webhook_event(payload, wh_sig, raw, header_event_id="evt_auth_then_c1")
        self.assertEqual(SubscriptionPeriod.objects.filter(subscription=self.sub, cycle_number=1, status="paid").count(), 1)
        self.assertEqual(BillingInvoice.objects.filter(company=self.company, cycle_number=1, status="paid").count(), 1)
        self.assertTrue(EntitlementService.get_company_entitlements(self.company.id)["has_paid_access"])


@override_settings(
    RAZORPAY_KEY_ID="rzp_test_unit_test_key",
    RAZORPAY_KEY_SECRET="unit_test_secret_key_value",
)
class InvoiceConcurrencyTests(TestCase):
    """
    Verifies InvoiceSequence initialization, rollback safety, and multi-threaded concurrent
    invoice & credit-note numbering (especially on PostgreSQL READ COMMITTED).
    """

    def test_invoice_sequence_uniqueness_and_rollback_safety(self):
        from django.db import transaction
        from apps.billing.services.invoice_service import InvoiceService
        from apps.billing.models import InvoiceSequence

        with transaction.atomic():
            n1 = InvoiceService.generate_invoice_number("SL-INV")
            n2 = InvoiceService.generate_invoice_number("SL-INV")
            c1 = InvoiceService.generate_invoice_number("SL-CN")
        self.assertNotEqual(n1, n2)
        self.assertTrue(n1.endswith("-0001"))
        self.assertTrue(n2.endswith("-0002"))
        self.assertTrue(c1.endswith("-0001"))
        self.assertEqual(InvoiceSequence.objects.count(), 2)

        # Rollback inside savepoint must restore sequence counter cleanly
        try:
            with transaction.atomic():
                _ = InvoiceService.generate_invoice_number("SL-INV")
                raise RuntimeError("Simulated rollback")
        except RuntimeError:
            pass

        with transaction.atomic():
            n3 = InvoiceService.generate_invoice_number("SL-INV")
        self.assertTrue(n3.endswith("-0003"))


from django.test import TransactionTestCase


class PostgresInvoiceConcurrencyTransactionTests(TransactionTestCase):
    """
    Real multi-threaded TransactionTestCase exercising concurrent PostgreSQL row locks
    on an initially empty InvoiceSequence table.
    """

    def test_concurrent_threads_allocate_unique_invoice_and_credit_note_numbers(self):
        from concurrent.futures import ThreadPoolExecutor
        from django.db import connection, connections, transaction
        from apps.billing.services.invoice_service import InvoiceService
        from apps.billing.models import InvoiceSequence

        if connection.vendor != "postgresql":
            self.skipTest("PostgreSQL concurrency test skipped on non-PostgreSQL backend")

        InvoiceSequence.objects.all().delete()

        def _worker(_idx):
            connections.close_all()
            with transaction.atomic():
                inv_num = InvoiceService.generate_invoice_number("SL-INV")
                cn_num = InvoiceService.generate_invoice_number("SL-CN")
            connections.close_all()
            return inv_num, cn_num

        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(_worker, range(8)))

        inv_nums = [r[0] for r in results]
        cn_nums = [r[1] for r in results]
        self.assertEqual(len(set(inv_nums)), 8, f"Duplicate invoice numbers: {inv_nums}")
        self.assertEqual(len(set(cn_nums)), 8, f"Duplicate credit-note numbers: {cn_nums}")
        self.assertEqual(sorted(int(x.split("-")[-1]) for x in inv_nums), list(range(1, 9)))
        self.assertEqual(sorted(int(x.split("-")[-1]) for x in cn_nums), list(range(1, 9)))

    def test_cancelled_unrefunded_subscription_preserves_ocr_quota_until_period_end(self):
        """
        Regression: A paid ₹69+GST (starter_monthly) subscription cancelled without a refund
        must retain OCR & paid entitlements until current_period_end even when Razorpay sends
        ended_at=now or cancel_at_cycle_end=False is used.
        """
        starter_mo = SubscriptionPlan.objects.get(id="starter_monthly")
        period_end = timezone.now() + timedelta(days=25)
        sub = Subscription.objects.create(
            company=self.company,
            user=self.user,
            plan=starter_mo,
            billing_interval="monthly",
            subscription_mode="recurring",
            razorpay_subscription_id="sub_starter_cancel_norefund",
            status="active",
            current_period_start=timezone.now() - timedelta(days=5),
            current_period_end=period_end,
        )
        txn = PaymentTransaction.objects.create(
            company=self.company,
            user=self.user,
            subscription=sub,
            transaction_number="PAY-STARTER-001",
            transaction_type="subscription_auth",
            razorpay_subscription_id="sub_starter_cancel_norefund",
            razorpay_payment_id="pay_starter_norefund_1",
            amount_paise=8142,
            status="captured",
            signature_verified=True,
        )

        # 1. Immediate cancel via API without refund preserves paid access & OCR quota
        with patch(
            "apps.billing.services.razorpay_service.RazorpayService.cancel_subscription",
            return_value={
                "id": "sub_starter_cancel_norefund",
                "status": "cancelled",
                "ended_at": int(timezone.now().timestamp()),
            },
        ):
            res = self.client.post(
                reverse("billing-subscription-cancel"),
                {"company_id": str(self.company.id), "cancel_at_cycle_end": False},
                format="json",
            )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        sub.refresh_from_db()
        self.assertEqual(sub.status, "cancelled")
        self.assertGreaterEqual(sub.ended_at, period_end - timedelta(seconds=2))

        ent = EntitlementService.get_company_entitlements(self.company.id)
        self.assertTrue(ent["has_paid_access"])
        self.assertEqual(ent["access_state"], "cancelled_prepaid")
        self.assertEqual(ent["limits"]["ocr_fast_daily"], 5)

        # 2. Razorpay subscription.cancelled webhook with ended_at=now must not revoke unrefunded period
        self._post_webhook(
            {
                "event": "subscription.cancelled",
                "payload": {
                    "subscription": {
                        "entity": {
                            "id": "sub_starter_cancel_norefund",
                            "status": "cancelled",
                            "ended_at": int(timezone.now().timestamp()),
                        }
                    }
                },
            },
            "evt_cancel_norefund_1",
        )
        ent_after_wh = EntitlementService.get_company_entitlements(self.company.id)
        self.assertTrue(ent_after_wh["has_paid_access"])
        self.assertEqual(ent_after_wh["limits"]["ocr_fast_daily"], 5)

        # 3. Once a refund.processed webhook arrives, paid access ends immediately
        self._post_webhook(
            {
                "event": "refund.processed",
                "payload": {
                    "refund": {
                        "entity": {
                            "id": "rfnd_starter_1",
                            "payment_id": txn.razorpay_payment_id,
                            "amount": 8142,
                        }
                    }
                },
            },
            "evt_refund_starter_1",
        )
        ent_after_refund = EntitlementService.get_company_entitlements(self.company.id)
        self.assertFalse(ent_after_refund["has_paid_access"])
        self.assertEqual(ent_after_refund["limits"]["ocr_fast_daily"], 0)


class FreeTrialAutopaySubscriptionTests(TestCase):
    """Verify free trial options and trial activation only after Autopay authorization."""

    def setUp(self):
        from apps.accounts.models import User
        from apps.companies.models import Company, UserCompany
        from apps.billing.services.entitlement_service import EntitlementService

        EntitlementService.sync_default_plans()
        self.user = User.objects.create_user(
            email="trial_owner@example.com",
            password="StrongPassword123!",
        )
        self.company = Company.objects.create(
            name="Trial Sandbox Co",
            email="trial_owner@example.com",
        )
        UserCompany.objects.create(user=self.user, company=self.company, role="OWNER")

    def test_trial_starts_after_autopay_authentication_and_blocks_repeat_trial(self):
        from unittest.mock import patch
        from rest_framework.exceptions import ValidationError
        from apps.billing.models import Subscription
        from apps.billing.services.entitlement_service import EntitlementService
        from apps.billing.services.subscription_service import SubscriptionService

        self.assertTrue(SubscriptionService.is_company_trial_eligible(self.company))

        with patch("apps.billing.services.subscription_service.SubscriptionService.ensure_razorpay_plan", return_value="plan_rzp_growth"), \
             patch("apps.billing.services.razorpay_service.RazorpayService.create_subscription") as mock_create, \
             patch("apps.billing.services.razorpay_service.RazorpayService.get_key_id", return_value="rzp_test_key"):
            mock_create.return_value = {
                "id": "sub_trial_001",
                "status": "created",
                "total_count": 10,
                "paid_count": 0,
                "remaining_count": 10,
                "short_url": "https://rzp.io/i/trial001",
            }
            checkout = SubscriptionService.create_subscription_checkout(
                company=self.company,
                user=self.user,
                plan_id="growth",
                start_trial=True,
            )

        self.assertTrue(checkout["start_trial"])
        self.assertEqual(checkout["trial_days"], 7)
        self.assertIsNotNone(checkout["trial_end_at"])
        self.assertIsNotNone(mock_create.call_args.kwargs.get("start_at"))

        # Before Autopay is completed, company has NO paid access
        pre_auth_ent = EntitlementService.get_company_entitlements(self.company.id)
        self.assertFalse(pre_auth_ent["has_paid_access"])
        self.assertFalse(pre_auth_ent["in_trial"])

        sub = Subscription.objects.get(razorpay_subscription_id="sub_trial_001")
        self.assertIsNone(sub.trial_end_at)

        # Complete Autopay mandate verification
        from apps.billing.services.razorpay_service import RazorpayService
        with patch("apps.billing.services.razorpay_service.RazorpayService.verify_subscription_payment_signature", return_value=True), \
             patch("apps.billing.services.razorpay_service.RazorpayService.fetch_payment") as mock_pay, \
             patch("apps.billing.services.razorpay_service.RazorpayService.fetch_subscription") as mock_sub:
            mock_pay.return_value = {
                "id": "pay_auth_001",
                "subscription_id": "sub_trial_001",
                "status": "authorized",
                "amount": 500,
                "currency": "INR",
                "method": "upi",
            }
            mock_sub.return_value = {
                "id": "sub_trial_001",
                "status": "authenticated",
                "paid_count": 0,
                "remaining_count": 10,
                "start_at": int(sub.start_at.timestamp()),
                "charge_at": int(sub.start_at.timestamp()),
            }
            sig = RazorpayService.compute_subscription_signature("sub_trial_001", "pay_auth_001")
            result = SubscriptionService.verify_subscription_checkout(
                company=self.company,
                razorpay_subscription_id="sub_trial_001",
                razorpay_payment_id="pay_auth_001",
                razorpay_signature=sig,
                user=self.user,
            )

        self.assertTrue(result["success"])
        self.assertTrue(result["auth_only"])
        sub.refresh_from_db()
        self.assertEqual(sub.status, "authenticated")
        self.assertIsNotNone(sub.trial_end_at)

        # Immediately after Autopay auth, trial is active and features are unlocked
        post_auth_ent = EntitlementService.get_company_entitlements(self.company.id)
        self.assertTrue(post_auth_ent["has_paid_access"])
        self.assertTrue(post_auth_ent["in_trial"])
        self.assertEqual(post_auth_ent["access_state"], "trial")
        self.assertTrue(post_auth_ent["features"]["bi_sales_timeline"])

        # Company can no longer claim a second free trial
        self.assertFalse(SubscriptionService.is_company_trial_eligible(self.company))
        with self.assertRaises(ValidationError):
            SubscriptionService.create_subscription_checkout(
                company=self.company,
                user=self.user,
                plan_id="pro_ai",
                start_trial=True,
            )

    def test_card_autopay_trial_and_expiry_revokes_access(self):
        from datetime import timedelta
        from unittest.mock import patch
        from django.utils import timezone
        from apps.billing.models import Subscription
        from apps.billing.services.entitlement_service import EntitlementService
        from apps.billing.services.razorpay_service import RazorpayService
        from apps.billing.services.subscription_service import SubscriptionService

        with patch("apps.billing.services.subscription_service.SubscriptionService.ensure_razorpay_plan", return_value="plan_rzp_pro_ai"), \
             patch("apps.billing.services.razorpay_service.RazorpayService.create_subscription") as mock_create, \
             patch("apps.billing.services.razorpay_service.RazorpayService.get_key_id", return_value="rzp_test_key"):
            mock_create.return_value = {
                "id": "sub_trial_card_001",
                "status": "created",
                "total_count": 10,
                "paid_count": 0,
                "remaining_count": 10,
                "short_url": "https://rzp.io/i/trialcard001",
            }
            checkout = SubscriptionService.create_subscription_checkout(
                company=self.company,
                user=self.user,
                plan_id="pro_ai",
                start_trial=True,
            )

        self.assertTrue(checkout["start_trial"])
        sub = Subscription.objects.get(razorpay_subscription_id="sub_trial_card_001")

        # Complete Card Autopay mandate verification
        with patch("apps.billing.services.razorpay_service.RazorpayService.verify_subscription_payment_signature", return_value=True), \
             patch("apps.billing.services.razorpay_service.RazorpayService.fetch_payment") as mock_pay, \
             patch("apps.billing.services.razorpay_service.RazorpayService.fetch_subscription") as mock_sub:
            mock_pay.return_value = {
                "id": "pay_card_auth_001",
                "subscription_id": "sub_trial_card_001",
                "status": "authorized",
                "amount": 200,
                "currency": "INR",
                "method": "card",
            }
            mock_sub.return_value = {
                "id": "sub_trial_card_001",
                "status": "authenticated",
                "paid_count": 0,
                "remaining_count": 10,
                "start_at": int(sub.start_at.timestamp()),
                "charge_at": int(sub.start_at.timestamp()),
            }
            sig = RazorpayService.compute_subscription_signature("sub_trial_card_001", "pay_card_auth_001")
            result = SubscriptionService.verify_subscription_checkout(
                company=self.company,
                razorpay_subscription_id="sub_trial_card_001",
                razorpay_payment_id="pay_card_auth_001",
                razorpay_signature=sig,
                user=self.user,
            )

        self.assertTrue(result["success"])
        self.assertTrue(result["auth_only"])
        sub.refresh_from_db()
        self.assertEqual(sub.status, "authenticated")
        self.assertEqual(sub.payment_method_type, "card")
        self.assertIsNotNone(sub.trial_end_at)

        post_auth_ent = EntitlementService.get_company_entitlements(self.company.id)
        self.assertTrue(post_auth_ent["has_paid_access"])
        self.assertTrue(post_auth_ent["in_trial"])
        self.assertEqual(post_auth_ent["access_state"], "trial")

        # Once trial_end_at passes without recurring charge activation, trial access expires
        sub.trial_end_at = timezone.now() - timedelta(minutes=5)
        sub.save(update_fields=["trial_end_at"])
        expired_ent = EntitlementService.get_company_entitlements(self.company.id)
        self.assertFalse(expired_ent["has_paid_access"])
        self.assertFalse(expired_ent["in_trial"])
