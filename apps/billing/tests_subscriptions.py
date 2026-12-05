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
            "invoice_id": f"inv_{pid}",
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
