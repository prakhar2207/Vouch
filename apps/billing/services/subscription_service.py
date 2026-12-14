import calendar
import hashlib
import logging
import uuid
from datetime import datetime, timedelta, timezone as dt_timezone
from typing import Dict, Any, Optional, Tuple
from django.utils import timezone
from django.db import transaction
from django.db.models import Q
from rest_framework.exceptions import ValidationError, PermissionDenied

from apps.billing.models import (
    SubscriptionPlan,
    Subscription,
    SubscriptionPeriod,
    PlanChangeHistory,
    PaymentTransaction,
    BillingInvoice,
    WebhookEvent,
)
from apps.billing.services.razorpay_service import RazorpayService, RazorpayAPIError, RazorpayAuthError
from apps.billing.services.invoice_service import InvoiceService
from apps.billing.services.entitlement_service import EntitlementService

logger = logging.getLogger(__name__)


def _has_subscription_refund(sub: Subscription) -> bool:
    """Returns True if a refund has been recorded for this subscription."""
    meta = sub.metadata if isinstance(sub.metadata, dict) else {}
    if meta.get("refunded") or meta.get("refund_id"):
        return True
    return PaymentTransaction.objects.filter(subscription=sub, status="refunded").exists()


def _ts_to_dt(ts: Optional[Any]) -> Optional[datetime]:
    """Converts a Razorpay Unix epoch timestamp (seconds) into a timezone-aware UTC datetime."""
    if ts in (None, "", 0):
        return None
    try:
        return datetime.fromtimestamp(int(ts), tz=dt_timezone.utc)
    except (TypeError, ValueError, OSError):
        return None


def _add_calendar_months(dt: datetime, months: int) -> datetime:
    """
    Adds `months` calendar months to `dt`, clamping month-end days deterministically
    (e.g., Jan 31 + 1 month -> Feb 28/29) while preserving timezone awareness.
    """
    if timezone.is_naive(dt):
        dt = timezone.make_aware(dt, dt_timezone.utc)
    total_months = (dt.month - 1) + months
    year = dt.year + (total_months // 12)
    month = (total_months % 12) + 1
    max_day = calendar.monthrange(year, month)[1]
    day = min(dt.day, max_day)
    return dt.replace(year=year, month=month, day=day)


def _compute_period_end(start_dt: datetime, plan: SubscriptionPlan) -> datetime:
    """
    Computes the next calendar-aware billing boundary from a plan's billing_interval,
    billing_period, and billing_interval_count. Always returns a timezone-aware datetime.
    """
    if timezone.is_naive(start_dt):
        start_dt = timezone.make_aware(start_dt, dt_timezone.utc)
    count = max(1, int(getattr(plan, 'billing_interval_count', 1) or 1))
    interval = (getattr(plan, 'billing_interval', '') or '').lower()
    period = (getattr(plan, 'billing_period', '') or '').lower()

    if period == 'yearly' or interval == 'annual':
        return _add_calendar_months(start_dt, 12 * count)
    if period == 'monthly':
        return _add_calendar_months(start_dt, count)
    if interval == 'quarterly':
        return _add_calendar_months(start_dt, 3 * count)
    if interval == 'half_yearly':
        return _add_calendar_months(start_dt, 6 * count)
    if period == 'weekly':
        return start_dt + timedelta(weeks=count)
    if period == 'daily':
        return start_dt + timedelta(days=count)
    return _add_calendar_months(start_dt, count)


def _plan_snapshot(plan: SubscriptionPlan) -> Dict[str, Any]:
    return {
        "id": plan.id,
        "plan_code": plan.plan_code or plan.id,
        "name": plan.name,
        "billing_interval": plan.billing_interval,
        "billing_period": plan.billing_period,
        "billing_interval_count": plan.billing_interval_count,
        "base_amount_paise": plan.base_amount_paise,
        "tax_amount_paise": plan.tax_amount_paise,
        "total_amount_paise": plan.total_amount_paise,
        "currency": plan.currency,
        "version": plan.version,
    }


class SubscriptionService:
    """
    Core subscription orchestration service.
    Handles checkout order generation, cryptographic payment verification,
    subscription activation, renewals, cancellations, and webhook event dispatch.
    """

    @classmethod
    def ensure_razorpay_plan(cls, plan: SubscriptionPlan) -> str:
        """
        Idempotently ensures a local SubscriptionPlan is synced to a Razorpay Plan
        in the active Razorpay environment (test vs live). Never recreates on every checkout.
        """
        current_env = RazorpayService.get_environment()
        if plan.razorpay_plan_id and plan.razorpay_plan_environment == current_env:
            return plan.razorpay_plan_id

        with transaction.atomic():
            locked_plan = SubscriptionPlan.objects.select_for_update().get(id=plan.id)
            if locked_plan.razorpay_plan_id and locked_plan.razorpay_plan_environment == current_env:
                return locked_plan.razorpay_plan_id

            rzp_plan = RazorpayService.create_plan(
                period=locked_plan.billing_period,
                interval=locked_plan.billing_interval_count,
                name=f"SriLekh {locked_plan.name} ({locked_plan.billing_interval.replace('_', ' ').title()})",
                amount_paise=locked_plan.total_amount_paise,
                currency=locked_plan.currency,
                description=locked_plan.description or locked_plan.tagline,
                notes={
                    "srilekh_plan_id": locked_plan.id,
                    "plan_code": locked_plan.plan_code or locked_plan.id,
                    "version": str(locked_plan.version),
                    "environment": current_env,
                },
            )
            locked_plan.razorpay_plan_id = rzp_plan["id"]
            locked_plan.razorpay_plan_environment = current_env
            locked_plan.razorpay_plan_synced_at = timezone.now()
            locked_plan.save(update_fields=[
                'razorpay_plan_id',
                'razorpay_plan_environment',
                'razorpay_plan_synced_at',
                'updated_at',
            ])
            plan.razorpay_plan_id = locked_plan.razorpay_plan_id
            plan.razorpay_plan_environment = current_env
            return locked_plan.razorpay_plan_id

    @classmethod
    def is_company_trial_eligible(cls, company, plan: Optional[SubscriptionPlan] = None) -> bool:
        """
        A company is eligible for a free trial if it has never had an active,
        authenticated, cancelled, or trialed subscription before.
        Abandoned 'created' checkouts without trial_end_at do not consume eligibility.
        """
        if plan is not None and int(plan.trial_days or 0) <= 0:
            return False
        prior_used = Subscription.objects.filter(
            company=company,
        ).filter(
            Q(trial_end_at__isnull=False)
            | Q(status__in=('authenticated', 'active', 'cancelled', 'completed', 'pending', 'past_due', 'paused', 'halted'))
        ).exists()
        return not prior_used

    @staticmethod
    def _activate_trial_if_requested(sub: Subscription, now: datetime) -> None:
        """Set trial_end_at when Autopay mandate is authenticated for a trial subscription."""
        if sub.trial_end_at is not None:
            return
        meta = sub.metadata if isinstance(sub.metadata, dict) else {}
        trial_end = sub.start_at
        if trial_end and trial_end > now and meta.get("trial_requested"):
            sub.trial_end_at = trial_end
            sub.next_billing_at = trial_end

    @classmethod
    def create_subscription_checkout(
        cls,
        company,
        user,
        plan_id: str,
        quantity: int = 1,
        start_at: Optional[datetime] = None,
        start_trial: bool = False,
        offer_id: Optional[str] = None,
        upfront_amount_paise: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Creates a real Razorpay Subscription via POST /v1/subscriptions
        and persists the local Subscription record in 'created' state.
        """
        if not SubscriptionPlan.objects.exists():
            EntitlementService.sync_default_plans()

        try:
            plan = SubscriptionPlan.objects.get(id=plan_id, is_active=True)
        except SubscriptionPlan.DoesNotExist:
            raise ValidationError(f"Plan '{plan_id}' does not exist or is not active.")

        qty = max(1, int(quantity or 1))
        now = timezone.now()

        trial_days = int(plan.trial_days or 0)
        if start_trial:
            if trial_days <= 0:
                raise ValidationError(f"Free trial is not available for the '{plan.name}' plan.")
            if not cls.is_company_trial_eligible(company, plan):
                raise ValidationError("This company has already used its free trial. Please subscribe directly.")
            if start_at is None:
                start_at = now + timedelta(days=trial_days)

        rzp_plan_id = cls.ensure_razorpay_plan(plan)

        expire_by_dt = now + timedelta(hours=24)
        start_at_ts = int(start_at.timestamp()) if start_at else None
        expire_by_ts = int(expire_by_dt.timestamp())

        addons = None
        if upfront_amount_paise and int(upfront_amount_paise) >= RazorpayService.MIN_ORDER_AMOUNT_PAISE:
            addons = [{
                "item": {
                    "name": f"SriLekh {plan.name} Setup / Upfront Charge",
                    "amount": int(upfront_amount_paise),
                    "currency": plan.currency,
                }
            }]

        notes = {
            "company_id": str(company.id),
            "company_name": str(company.name)[:100],
            "user_id": str(user.id) if user else "",
            "plan_id": plan.id,
            "plan_version": str(plan.version),
        }

        rzp_sub = RazorpayService.create_subscription(
            razorpay_plan_id=rzp_plan_id,
            total_count=plan.default_total_count,
            quantity=qty,
            customer_notify=True,
            start_at=start_at_ts,
            expire_by=expire_by_ts,
            addons=addons,
            offer_id=offer_id,
            notes=notes,
        )

        rzp_sub_id = rzp_sub["id"]
        initial_start = start_at or _ts_to_dt(rzp_sub.get("start_at")) or now
        initial_end = _ts_to_dt(rzp_sub.get("current_end")) or _compute_period_end(initial_start, plan)

        sub = Subscription.objects.create(
            company=company,
            user=user,
            plan=plan,
            billing_interval=plan.billing_interval,
            subscription_mode='recurring',
            razorpay_subscription_id=rzp_sub_id,
            razorpay_plan_id=rzp_plan_id,
            gateway_status=rzp_sub.get("status", "created"),
            status='created',
            total_count=int(rzp_sub.get("total_count") or plan.default_total_count),
            paid_count=int(rzp_sub.get("paid_count") or 0),
            remaining_count=int(rzp_sub.get("remaining_count") or plan.default_total_count),
            quantity=qty,
            current_period_start=initial_start,
            current_period_end=initial_end,
            start_at=start_at or _ts_to_dt(rzp_sub.get("start_at")),
            charge_at=_ts_to_dt(rzp_sub.get("charge_at")),
            expire_by=_ts_to_dt(rzp_sub.get("expire_by")) or expire_by_dt,
            short_url=rzp_sub.get("short_url") or "",
            plan_snapshot=_plan_snapshot(plan),
            metadata={
                "created_via": "razorpay_subscriptions_api",
                "razorpay_subscription": rzp_sub,
                "trial_requested": bool(start_trial),
                "trial_days": trial_days if start_trial else 0,
            },
        )

        return {
            "subscription_id": rzp_sub_id,
            "local_subscription_id": str(sub.id),
            "amount": plan.total_amount_paise * qty,
            "currency": plan.currency,
            "key_id": RazorpayService.get_key_id(),
            "short_url": sub.short_url,
            "start_trial": bool(start_trial),
            "trial_days": trial_days if start_trial else 0,
            "trial_end_at": start_at.isoformat() if (start_trial and start_at) else None,
            "plan": {
                "id": plan.id,
                "plan_code": plan.plan_code or plan.id,
                "name": plan.name,
                "base_amount_rupees": float(plan.base_amount_rupees),
                "tax_amount_rupees": float(plan.tax_amount_rupees),
                "total_amount_rupees": float(plan.total_amount_rupees),
                "billing_interval": plan.billing_interval,
                "billing_period": plan.billing_period,
                "billing_interval_count": plan.billing_interval_count,
            },
            "company": {
                "id": str(company.id),
                "name": company.name,
                "email": company.email or (user.email if user else ""),
                "phone": getattr(company, "phone", "") or "",
            },
        }

    @classmethod
    def _record_subscription_auth_locked(
        cls,
        sub: Subscription,
        razorpay_payment_id: str,
        amount_paise: int,
        currency: str = "INR",
        razorpay_signature: str = "",
        payment_method: str = "",
        payment_status: str = "authorized",
        user=None,
        activated_via: str = "razorpay_subscription_auth",
    ) -> Tuple[PaymentTransaction, bool]:
        """
        Idempotently records a mandate authentication transaction WITHOUT creating a paid
        SubscriptionPeriod or a paid recurring BillingInvoice.
        Must be called inside transaction.atomic() with select_for_update() held on `sub`.
        """
        existing_txn = PaymentTransaction.objects.select_for_update().filter(
            razorpay_payment_id=razorpay_payment_id
        ).first()
        if existing_txn:
            if existing_txn.company_id != sub.company_id:
                raise ValidationError("Payment ID belongs to a different company workspace.")
            return existing_txn, False

        txn_status = 'captured' if str(payment_status).lower() == 'captured' else 'authorized'
        txn = PaymentTransaction.objects.create(
            transaction_number=f"TXN-{uuid.uuid4().hex[:12].upper()}",
            company=sub.company,
            user=user or sub.user,
            subscription=sub,
            transaction_type='subscription_auth',
            razorpay_subscription_id=sub.razorpay_subscription_id,
            razorpay_invoice_id="",
            razorpay_payment_id=razorpay_payment_id,
            razorpay_signature=razorpay_signature,
            amount_paise=max(0, int(amount_paise)),
            currency=(currency or sub.plan.currency).upper(),
            status=txn_status,
            payment_method=payment_method[:50] if payment_method else "",
            signature_verified=bool(razorpay_signature or activated_via.startswith("razorpay")),
            metadata={
                "activated_via": activated_via,
                "plan_id": sub.plan_id,
                "auth_only": True,
            },
        )
        return txn, True

    @classmethod
    def _record_subscription_charge_locked(
        cls,
        sub: Subscription,
        razorpay_payment_id: str,
        amount_paise: int,
        currency: str = "INR",
        razorpay_signature: str = "",
        payment_method: str = "",
        razorpay_invoice_id: str = "",
        transaction_type: str = "recurring_charge",
        period_start: Optional[datetime] = None,
        period_end: Optional[datetime] = None,
        cycle_number: Optional[int] = None,
        user=None,
        activated_via: str = "razorpay_subscription",
    ) -> Tuple[PaymentTransaction, BillingInvoice, bool]:
        """
        Idempotently records a verified recurring subscription payment, billing period, and invoice.
        Authentication-only transactions must use _record_subscription_auth_locked() instead.
        Must be called inside transaction.atomic() with select_for_update() held on `sub`.
        Returns (transaction, invoice, created_new).
        """
        if transaction_type == "subscription_auth":
            raise ValidationError("Authentication transactions cannot be recorded as recurring charges.")

        existing_txn = PaymentTransaction.objects.select_for_update().filter(
            razorpay_payment_id=razorpay_payment_id
        ).first()
        if existing_txn:
            if existing_txn.company_id != sub.company_id:
                raise ValidationError("Payment ID belongs to a different company workspace.")
            inv = InvoiceService.create_invoice_for_transaction(
                existing_txn,
                sub,
                razorpay_invoice_id=razorpay_invoice_id or existing_txn.razorpay_invoice_id,
            )
            return existing_txn, inv, False

        expected_amount = int(sub.plan.total_amount_paise) * max(1, int(sub.quantity or 1))
        if amount_paise != expected_amount:
            raise ValidationError(
                f"Payment amount mismatch for subscription={sub.razorpay_subscription_id}: "
                f"expected {expected_amount}, got {amount_paise}."
            )
        if not currency or currency.upper() != sub.plan.currency.upper():
            raise ValidationError(
                f"Payment currency mismatch: expected {sub.plan.currency}, got {currency}."
            )

        now = timezone.now()
        p_start = period_start or sub.current_period_start or now
        p_end = period_end or sub.current_period_end or _compute_period_end(p_start, sub.plan)
        eff_cycle = cycle_number or max(1, (sub.paid_count or 0) + 1)

        # If cycle number already paid (e.g. duplicate webhook), return existing period's invoice idempotently
        existing_period = SubscriptionPeriod.objects.filter(
            subscription=sub,
            cycle_number=eff_cycle,
            status='paid',
        ).first()
        if existing_period and existing_period.transaction:
            inv = existing_period.invoice or InvoiceService.create_invoice_for_transaction(existing_period.transaction, sub)
            return existing_period.transaction, inv, False

        txn = PaymentTransaction.objects.create(
            transaction_number=f"TXN-{uuid.uuid4().hex[:12].upper()}",
            company=sub.company,
            user=user or sub.user,
            subscription=sub,
            transaction_type=transaction_type,
            razorpay_subscription_id=sub.razorpay_subscription_id,
            razorpay_invoice_id=razorpay_invoice_id or "",
            razorpay_payment_id=razorpay_payment_id,
            razorpay_signature=razorpay_signature,
            amount_paise=amount_paise,
            currency=(currency or sub.plan.currency).upper(),
            status='captured',
            payment_method=payment_method[:50] if payment_method else "",
            signature_verified=bool(razorpay_signature or activated_via.startswith("razorpay")),
            metadata={
                "activated_via": activated_via,
                "plan_id": sub.plan_id,
                "cycle_number": eff_cycle,
            },
        )

        inv = InvoiceService.create_invoice_for_transaction(
            txn,
            sub,
            razorpay_invoice_id=razorpay_invoice_id or None,
            cycle_number=eff_cycle,
            period_start=p_start.date(),
            period_end=p_end.date(),
        )

        SubscriptionPeriod.objects.update_or_create(
            subscription=sub,
            cycle_number=eff_cycle,
            defaults={
                "company": sub.company,
                "plan": sub.plan,
                "period_start": p_start,
                "period_end": p_end,
                "amount_paise": amount_paise,
                "currency": txn.currency,
                "status": "paid",
                "razorpay_invoice_id": razorpay_invoice_id or "",
                "razorpay_payment_id": razorpay_payment_id,
                "transaction": txn,
                "invoice": inv,
                "paid_at": now,
            },
        )

        return txn, inv, True

    @classmethod
    def _mark_checkout_verification_pending(
        cls,
        sub_id,
        company,
        razorpay_payment_id: str,
        razorpay_signature: str,
        error_msg: str,
    ) -> None:
        """
        Preserves a fail-closed pending verification marker on Subscription without granting
        paid access, creating a captured PaymentTransaction, SubscriptionPeriod, or BillingInvoice.
        """
        with transaction.atomic():
            locked_sub = Subscription.objects.select_for_update().filter(id=sub_id, company=company).first()
            if not locked_sub:
                return
            meta = dict(locked_sub.metadata or {})
            meta["pending_checkout_verification"] = {
                "razorpay_payment_id": razorpay_payment_id,
                "razorpay_signature": razorpay_signature,
                "attempted_at": timezone.now().isoformat(),
                "error": str(error_msg)[:500],
            }
            locked_sub.metadata = meta
            if locked_sub.status == 'created':
                locked_sub.mandate_status = 'verification_pending'
            locked_sub.save(update_fields=['metadata', 'mandate_status', 'updated_at'])

    @classmethod
    def verify_subscription_checkout(
        cls,
        company,
        user,
        razorpay_subscription_id: str,
        razorpay_payment_id: str,
        razorpay_signature: str,
    ) -> Dict[str, Any]:
        """
        Fail-closed verification of Razorpay Subscription Checkout response:
        1. Verifies HMAC-SHA256(razorpay_payment_id + "|" + razorpay_subscription_id, KEY_SECRET).
        2. Resolves local Subscription scoped to authorized company.
        3. Authoritatively fetches payment + subscription from Razorpay.
           If Razorpay is unavailable, preserves a pending verification marker without granting
           paid access, captured transaction, paid period, or paid invoice.
        4. Validates payment identity, subscription association, status, amount, and currency.
        5. Separates mandate authentication (`subscription_auth`) from recurring charges (`recurring_charge`).
        """
        if not razorpay_subscription_id or not razorpay_payment_id or not razorpay_signature:
            raise ValidationError("razorpay_subscription_id, razorpay_payment_id, and razorpay_signature are required.")

        is_valid = RazorpayService.verify_subscription_payment_signature(
            razorpay_subscription_id=razorpay_subscription_id,
            razorpay_payment_id=razorpay_payment_id,
            razorpay_signature=razorpay_signature,
        )
        if not is_valid:
            raise ValidationError("Subscription checkout signature verification failed.")

        sub_lookup = Subscription.objects.filter(
            razorpay_subscription_id=razorpay_subscription_id,
            company=company,
        ).select_related('plan').first()
        if not sub_lookup:
            raise ValidationError("Subscription not found or not associated with this company workspace.")

        if sub_lookup.status in ('cancelled', 'expired', 'completed'):
            raise ValidationError(f"Cannot verify checkout for subscription in '{sub_lookup.status}' state.")

        # Idempotent replay check if this exact payment was already authoritatively verified
        existing_txn = PaymentTransaction.objects.filter(razorpay_payment_id=razorpay_payment_id).first()
        if existing_txn:
            if existing_txn.company_id != company.id:
                raise ValidationError("Payment ID belongs to a different company workspace.")
            if existing_txn.transaction_type == 'recurring_charge' and existing_txn.status == 'captured' and sub_lookup.status == 'active':
                inv = InvoiceService.create_invoice_for_transaction(existing_txn, sub_lookup)
                return {
                    "success": True,
                    "already_processed": True,
                    "subscription_id": str(sub_lookup.id),
                    "razorpay_subscription_id": sub_lookup.razorpay_subscription_id,
                    "plan_id": sub_lookup.plan_id,
                    "plan_name": sub_lookup.plan.name,
                    "status": sub_lookup.status,
                    "gateway_status": sub_lookup.gateway_status,
                    "current_period_end": sub_lookup.current_period_end.isoformat(),
                    "invoice_number": inv.invoice_number if inv else None,
                    "transaction_number": existing_txn.transaction_number,
                }
            if existing_txn.transaction_type == 'subscription_auth' and sub_lookup.status == 'authenticated':
                return {
                    "success": True,
                    "already_processed": True,
                    "auth_only": True,
                    "subscription_id": str(sub_lookup.id),
                    "razorpay_subscription_id": sub_lookup.razorpay_subscription_id,
                    "plan_id": sub_lookup.plan_id,
                    "plan_name": sub_lookup.plan.name,
                    "status": sub_lookup.status,
                    "gateway_status": sub_lookup.gateway_status,
                    "current_period_end": sub_lookup.current_period_end.isoformat(),
                    "invoice_number": None,
                    "transaction_number": existing_txn.transaction_number,
                }

        # Fail-closed authoritative fetch from Razorpay
        try:
            if not RazorpayService.get_key_id() or not RazorpayService.get_key_secret():
                raise RazorpayAuthError("Razorpay API credentials are not configured.")
            rzp_payment = RazorpayService.fetch_payment(razorpay_payment_id)
            rzp_sub = RazorpayService.fetch_subscription(razorpay_subscription_id)
        except (RazorpayAuthError, RazorpayAPIError) as e:
            cls._mark_checkout_verification_pending(
                sub_lookup.id, company, razorpay_payment_id, razorpay_signature, str(e.detail)
            )
            raise
        except ValidationError:
            raise
        except Exception as e:
            cls._mark_checkout_verification_pending(
                sub_lookup.id, company, razorpay_payment_id, razorpay_signature, str(e)
            )
            raise RazorpayAPIError("Unable to verify payment with Razorpay. Verification is pending.") from e

        if not isinstance(rzp_payment, dict) or rzp_payment.get("id") != razorpay_payment_id:
            cls._mark_checkout_verification_pending(
                sub_lookup.id, company, razorpay_payment_id, razorpay_signature, "Invalid payment payload from Razorpay"
            )
            raise RazorpayAPIError("Razorpay returned an invalid payment payload.")
        if not isinstance(rzp_sub, dict) or rzp_sub.get("id") != razorpay_subscription_id:
            cls._mark_checkout_verification_pending(
                sub_lookup.id, company, razorpay_payment_id, razorpay_signature, "Invalid subscription payload from Razorpay"
            )
            raise RazorpayAPIError("Razorpay returned an invalid subscription payload.")

        # Validate tenant notes if present
        pay_notes = rzp_payment.get("notes") if isinstance(rzp_payment.get("notes"), dict) else {}
        sub_notes = rzp_sub.get("notes") if isinstance(rzp_sub.get("notes"), dict) else {}
        if pay_notes.get("company_id") and str(pay_notes.get("company_id")) != str(company.id):
            raise ValidationError("Payment company metadata does not match the authorized company.")
        if sub_notes.get("company_id") and str(sub_notes.get("company_id")) != str(company.id):
            raise ValidationError("Subscription company metadata does not match the authorized company.")

        # Validate association between payment and subscription
        pay_sub_id = str(rzp_payment.get("subscription_id") or "").strip()
        rzp_invoice_id = str(rzp_payment.get("invoice_id") or "").strip()
        if pay_sub_id:
            if pay_sub_id != razorpay_subscription_id:
                raise ValidationError(
                    f"Payment {razorpay_payment_id} belongs to subscription {pay_sub_id}, not {razorpay_subscription_id}."
                )
        elif rzp_invoice_id:
            latest_inv = str(rzp_sub.get("latest_invoice") or "").strip()
            if latest_inv != rzp_invoice_id:
                try:
                    inv_obj = RazorpayService.fetch_invoice(rzp_invoice_id)
                except (RazorpayAuthError, RazorpayAPIError) as e:
                    cls._mark_checkout_verification_pending(
                        sub_lookup.id, company, razorpay_payment_id, razorpay_signature, str(e.detail)
                    )
                    raise
                if not isinstance(inv_obj, dict) or str(inv_obj.get("subscription_id") or "").strip() != razorpay_subscription_id:
                    raise ValidationError("Payment invoice does not belong to this Razorpay subscription.")
        else:
            raise ValidationError("Payment is not associated with this Razorpay subscription.")

        # Validate payment status, amount, currency
        pay_status = str(rzp_payment.get("status") or "").lower()
        if pay_status in ("failed", "refunded", "created", ""):
            raise ValidationError(f"Razorpay payment {razorpay_payment_id} has invalid status '{pay_status}'.")

        if rzp_payment.get("amount") is None:
            raise ValidationError("Razorpay payment response did not include an amount.")
        paid_amount = int(rzp_payment["amount"])
        paid_currency = str(rzp_payment.get("currency") or "").upper()
        if not paid_currency or paid_currency != sub_lookup.plan.currency.upper():
            raise ValidationError(
                f"Payment currency mismatch: expected {sub_lookup.plan.currency}, got {paid_currency or 'missing'}."
            )

        now = timezone.now()
        is_future_start = bool(sub_lookup.start_at and sub_lookup.start_at > now)
        gateway_st = str(rzp_sub.get("status") or "").lower()
        if not gateway_st:
            raise RazorpayAPIError("Razorpay subscription response did not include a status.")

        is_auth_only = is_future_start or gateway_st == 'authenticated'
        if not is_auth_only:
            if gateway_st != 'active':
                raise ValidationError(f"Razorpay subscription is in '{gateway_st}' state, not active.")
            if pay_status != 'captured':
                raise ValidationError(
                    f"Payment {razorpay_payment_id} is '{pay_status}', not captured. Paid access cannot be granted."
                )
            expected_amount = int(sub_lookup.plan.total_amount_paise) * max(1, int(sub_lookup.quantity or 1))
            if paid_amount != expected_amount:
                raise ValidationError(
                    f"Payment amount mismatch for subscription={razorpay_subscription_id}: "
                    f"expected {expected_amount}, got {paid_amount}."
                )
        else:
            if pay_status not in ('captured', 'authorized'):
                raise ValidationError(f"Mandate authentication payment has invalid status '{pay_status}'.")
            if paid_amount < 0:
                raise ValidationError("Mandate authentication payment amount cannot be negative.")

        payment_method = str(rzp_payment.get("method") or "")

        with transaction.atomic():
            sub = Subscription.objects.select_for_update().filter(
                id=sub_lookup.id,
                company=company,
            ).select_related('plan').first()

            if sub.status in ('cancelled', 'expired', 'completed'):
                raise ValidationError(f"Cannot verify checkout for subscription in '{sub.status}' state.")

            p_start = _ts_to_dt(rzp_sub.get("current_start")) or (sub.start_at if is_future_start else now)
            p_end = _ts_to_dt(rzp_sub.get("current_end")) or _compute_period_end(p_start, sub.plan)

            meta = dict(sub.metadata or {})
            meta.pop("pending_checkout_verification", None)
            sub.metadata = meta

            if not is_auth_only:
                Subscription.objects.filter(
                    company=company,
                    status__in=('active', 'cancelled', 'pending', 'past_due'),
                    ended_at__isnull=True,
                ).exclude(id=sub.id).update(
                    status='completed',
                    ended_at=now,
                    updated_at=now,
                )
                sub.status = 'active'
                sub.paid_count = max(1, int(rzp_sub.get("paid_count") or 1))
                sub.remaining_count = max(0, sub.total_count - sub.paid_count)
                sub.next_billing_at = _ts_to_dt(rzp_sub.get("charge_at")) or p_end
                sub.mandate_status = 'active'
            else:
                sub.status = 'authenticated'
                sub.next_billing_at = sub.start_at or p_start
                sub.mandate_status = 'authenticated'
                cls._activate_trial_if_requested(sub, now)

            sub.gateway_status = gateway_st
            sub.current_period_start = p_start
            sub.current_period_end = p_end
            sub.charge_at = _ts_to_dt(rzp_sub.get("charge_at")) or sub.next_billing_at
            if payment_method:
                sub.payment_method_type = payment_method.lower()
            sub.last_reconciled_at = now
            sub.save()

            if is_auth_only:
                txn, _ = cls._record_subscription_auth_locked(
                    sub=sub,
                    razorpay_payment_id=razorpay_payment_id,
                    amount_paise=paid_amount,
                    currency=paid_currency,
                    razorpay_signature=razorpay_signature,
                    payment_method=payment_method,
                    payment_status=pay_status,
                    user=user,
                    activated_via="razorpay_subscription_checkout_auth",
                )
                return {
                    "success": True,
                    "auth_only": True,
                    "subscription_id": str(sub.id),
                    "razorpay_subscription_id": sub.razorpay_subscription_id,
                    "plan_id": sub.plan_id,
                    "plan_name": sub.plan.name,
                    "status": sub.status,
                    "gateway_status": sub.gateway_status,
                    "current_period_end": sub.current_period_end.isoformat(),
                    "next_billing_at": sub.next_billing_at.isoformat() if sub.next_billing_at else None,
                    "invoice_number": None,
                    "transaction_number": txn.transaction_number,
                }

            txn, inv, _ = cls._record_subscription_charge_locked(
                sub=sub,
                razorpay_payment_id=razorpay_payment_id,
                amount_paise=paid_amount,
                currency=paid_currency,
                razorpay_signature=razorpay_signature,
                payment_method=payment_method,
                razorpay_invoice_id=rzp_invoice_id,
                transaction_type='recurring_charge',
                period_start=p_start,
                period_end=p_end,
                cycle_number=max(1, int(sub.paid_count or 1)),
                user=user,
                activated_via="razorpay_subscription_checkout",
            )

            return {
                "success": True,
                "auth_only": False,
                "subscription_id": str(sub.id),
                "razorpay_subscription_id": sub.razorpay_subscription_id,
                "plan_id": sub.plan_id,
                "plan_name": sub.plan.name,
                "status": sub.status,
                "gateway_status": sub.gateway_status,
                "current_period_end": sub.current_period_end.isoformat(),
                "next_billing_at": sub.next_billing_at.isoformat() if sub.next_billing_at else None,
                "invoice_number": inv.invoice_number,
                "transaction_number": txn.transaction_number,
            }

    @classmethod
    def create_checkout_order(
        cls,
        company,
        user,
        plan_id: str
    ) -> Dict[str, Any]:
        """
        Creates an order for subscription checkout.
        Enforces plan validity, company authorization, and records pending transaction.
        """
        if not SubscriptionPlan.objects.exists():
            EntitlementService.sync_default_plans()

        try:
            plan = SubscriptionPlan.objects.get(id=plan_id, is_active=True)
        except SubscriptionPlan.DoesNotExist:
            raise ValidationError(f"Plan '{plan_id}' does not exist or is not active.")

        total_amount_paise = plan.total_amount_paise
        transaction_number = f"TXN-{uuid.uuid4().hex[:12].upper()}"

        # 1. Create Razorpay order via Razorpay API
        notes = {
            "company_id": str(company.id),
            "company_name": company.name,
            "user_id": str(user.id) if user else "",
            "plan_id": plan.id,
            "transaction_number": transaction_number,
        }

        order_data = RazorpayService.create_order(
            amount_paise=total_amount_paise,
            currency=plan.currency,
            receipt=transaction_number,
            notes=notes
        )

        razorpay_order_id = order_data.get("id")

        # 2. Persist pending PaymentTransaction (razorpay_payment_id=None so unique index allows multiple orders)
        txn = PaymentTransaction.objects.create(
            transaction_number=transaction_number,
            company=company,
            user=user,
            razorpay_order_id=razorpay_order_id,
            razorpay_payment_id=None,
            amount_paise=total_amount_paise,
            currency=plan.currency,
            status='created',
            metadata={
                "plan_id": plan.id,
                "plan_name": plan.name,
                "billing_interval": plan.billing_interval,
                "order_details": order_data
            }
        )

        return {
            "order_id": razorpay_order_id,
            "amount": total_amount_paise,
            "currency": plan.currency,
            "key_id": RazorpayService.get_key_id(),
            "transaction_number": txn.transaction_number,
            "plan": {
                "id": plan.id,
                "name": plan.name,
                "total_amount_rupees": float(plan.total_amount_rupees),
                "billing_interval": plan.billing_interval,
            },
            "company": {
                "id": str(company.id),
                "name": company.name,
                "email": company.email or (user.email if user else ""),
            }
        }

    @classmethod
    def _activate_transaction_subscription_locked(
        cls,
        txn: PaymentTransaction,
        razorpay_payment_id: str,
        user=None,
        razorpay_signature: str = "",
        payment_method: str = "",
        activated_via: str = "razorpay_checkout",
    ) -> Tuple[Subscription, BillingInvoice]:
        """
        Idempotently captures a locked PaymentTransaction, supersedes prior open subscriptions
        on the company workspace, activates the purchased Subscription, and generates BillingInvoice.
        Must be executed inside transaction.atomic() with select_for_update() held on `txn`.
        """
        if txn.subscription_id and txn.status == 'captured':
            sub = txn.subscription
            invoice = InvoiceService.create_invoice_for_transaction(txn, sub)
            return sub, invoice

        plan_id = (txn.metadata or {}).get("plan_id")
        try:
            plan = SubscriptionPlan.objects.get(id=plan_id)
        except SubscriptionPlan.DoesNotExist:
            raise ValidationError(f"Plan '{plan_id}' does not exist.")

        now = timezone.now()
        period_end = _compute_period_end(now, plan)

        # Supersede prior active/cancelled subscriptions on this company to prevent split-brain active tiers
        Subscription.objects.filter(
            company=txn.company,
            status__in=('active', 'cancelled'),
            ended_at__isnull=True,
        ).update(
            status='completed',
            ended_at=now,
            updated_at=now,
        )

        effective_user = user or txn.user
        sub = Subscription.objects.create(
            company=txn.company,
            user=effective_user,
            plan=plan,
            billing_interval=plan.billing_interval,
            status='active',
            current_period_start=now,
            current_period_end=period_end,
            next_billing_at=period_end,
            metadata={
                "activated_via": activated_via,
                "payment_id": razorpay_payment_id,
                "order_id": txn.razorpay_order_id,
            }
        )

        txn.status = 'captured'
        txn.razorpay_payment_id = razorpay_payment_id
        if razorpay_signature:
            txn.razorpay_signature = razorpay_signature
        if payment_method:
            txn.payment_method = payment_method
        txn.signature_verified = True
        txn.failure_reason = ""
        txn.subscription = sub
        txn.save(update_fields=[
            'status',
            'razorpay_payment_id',
            'razorpay_signature',
            'payment_method',
            'signature_verified',
            'failure_reason',
            'subscription',
            'updated_at'
        ])

        invoice = InvoiceService.create_invoice_for_transaction(txn, sub)

        logger.info(
            f"Successfully activated {plan.name} for company={txn.company.name} "
            f"via {activated_via}, txn={txn.transaction_number}, invoice={invoice.invoice_number}"
        )
        return sub, invoice

    @classmethod
    def verify_and_activate_checkout(
        cls,
        company,
        user,
        razorpay_order_id: str,
        razorpay_payment_id: str,
        razorpay_signature: str
    ) -> Dict[str, Any]:
        """
        Authoritatively verifies Razorpay checkout signature and activates the subscription.
        Prevents duplicate execution, replay attacks, and cross-company tampering.
        """
        if not razorpay_order_id or not razorpay_payment_id or not razorpay_signature:
            raise ValidationError("razorpay_order_id, razorpay_payment_id, and razorpay_signature are required.")

        # 1. Verify cryptographic HMAC signature before mutating or accepting any replay
        is_valid = RazorpayService.verify_payment_signature(
            razorpay_order_id=razorpay_order_id,
            razorpay_payment_id=razorpay_payment_id,
            razorpay_signature=razorpay_signature
        )

        # 2. Look up pending transaction for this company
        txn_lookup = PaymentTransaction.objects.filter(
            razorpay_order_id=razorpay_order_id,
            company=company
        ).first()

        if not txn_lookup:
            logger.error(f"Unauthorized or non-existent transaction for order={razorpay_order_id}, company={company.id}")
            raise ValidationError("Order not found or not associated with this company workspace.")

        if not is_valid:
            # Never overwrite an already-captured/refunded transaction with failed
            if txn_lookup.status not in ('captured', 'refunded'):
                txn_lookup.status = 'failed'
                txn_lookup.failure_reason = "Cryptographic signature verification failed."
                txn_lookup.save(update_fields=['status', 'failure_reason', 'updated_at'])
            logger.warning(f"Signature verification failed for order={razorpay_order_id}, payment={razorpay_payment_id}")
            raise ValidationError("Payment signature verification failed.")

        with transaction.atomic():
            txn = PaymentTransaction.objects.select_for_update().filter(
                id=txn_lookup.id,
                company=company
            ).first()

            if txn.status == 'refunded':
                raise ValidationError("Cannot activate a refunded transaction.")

            # Duplicate / idempotent replay check (must match settled payment ID)
            if txn.status == 'captured' and txn.signature_verified:
                if txn.razorpay_payment_id and txn.razorpay_payment_id != razorpay_payment_id:
                    raise ValidationError("Order has already been captured under a different Razorpay payment ID.")
                logger.info(f"Transaction {txn.transaction_number} already verified and active.")
                if not txn.subscription_id:
                    sub, inv = cls._activate_transaction_subscription_locked(
                        txn=txn,
                        razorpay_payment_id=razorpay_payment_id,
                        user=user,
                        razorpay_signature=razorpay_signature,
                        activated_via="razorpay_checkout_recovery",
                    )
                else:
                    sub = txn.subscription
                    inv = InvoiceService.create_invoice_for_transaction(txn, sub)
                return {
                    "success": True,
                    "already_processed": True,
                    "subscription_id": str(sub.id) if sub else None,
                    "plan_id": sub.plan_id if sub else None,
                    "invoice_number": inv.invoice_number if inv else None,
                }

            sub, invoice = cls._activate_transaction_subscription_locked(
                txn=txn,
                razorpay_payment_id=razorpay_payment_id,
                user=user,
                razorpay_signature=razorpay_signature,
                activated_via="razorpay_checkout",
            )

            return {
                "success": True,
                "subscription_id": str(sub.id),
                "plan_id": sub.plan_id,
                "plan_name": sub.plan.name,
                "status": sub.status,
                "current_period_end": sub.current_period_end.isoformat(),
                "invoice_number": invoice.invoice_number,
                "transaction_number": txn.transaction_number,
            }

    @classmethod
    def cancel_subscription(
        cls,
        company,
        user,
        reason: str = "",
        cancel_at_cycle_end: bool = True,
    ) -> Dict[str, Any]:
        """
        Cancels the active/open company subscription.
        For recurring Razorpay Subscriptions, invokes POST /v1/subscriptions/:id/cancel first.
        Retains prepaid access until current_period_end when cancel_at_cycle_end=True.
        """
        sub_lookup = Subscription.objects.filter(
            company=company,
            status__in=('active', 'authenticated', 'pending', 'past_due', 'paused', 'halted'),
        ).order_by('-created_at').first()

        if not sub_lookup:
            raise ValidationError("No active subscription found to cancel.")

        if sub_lookup.status == 'cancelled':
            raise ValidationError("Subscription is already cancelled.")

        rzp_res = None
        if sub_lookup.razorpay_subscription_id and sub_lookup.subscription_mode == 'recurring':
            rzp_res = RazorpayService.cancel_subscription(
                subscription_id=sub_lookup.razorpay_subscription_id,
                cancel_at_cycle_end=cancel_at_cycle_end,
            )
            if not isinstance(rzp_res, dict) or rzp_res.get("id") != sub_lookup.razorpay_subscription_id:
                raise RazorpayAPIError("Razorpay returned an invalid cancellation response.")
            gw_cancel_status = str(rzp_res.get("status") or "").lower()
            if not cancel_at_cycle_end and gw_cancel_status not in ("cancelled", "completed"):
                raise RazorpayAPIError(
                    f"Razorpay did not confirm immediate cancellation (gateway status: '{gw_cancel_status or 'unknown'}')."
                )
            if cancel_at_cycle_end and gw_cancel_status not in ("active", "authenticated", "cancelled", "completed", "pending", "paused", "halted"):
                raise RazorpayAPIError(
                    f"Unexpected Razorpay status after scheduled cancellation: '{gw_cancel_status}'."
                )

        with transaction.atomic():
            sub = Subscription.objects.select_for_update().get(id=sub_lookup.id, company=company)
            now = timezone.now()
            gw_status = (rzp_res.get("status") if isinstance(rzp_res, dict) else None) or 'cancelled'
            sub.status = 'cancelled'
            sub.gateway_status = gw_status
            sub.cancel_at_cycle_end = bool(cancel_at_cycle_end)
            sub.cancelled_at = now
            sub.next_billing_at = None
            sub.mandate_status = 'cancelled'
            has_refund = _has_subscription_refund(sub)
            if not cancel_at_cycle_end and has_refund:
                ended = _ts_to_dt(rzp_res.get("ended_at")) if isinstance(rzp_res, dict) else None
                sub.ended_at = ended or now
            elif sub.current_period_end and sub.current_period_end > now and not has_refund:
                # Prepaid period without a refund remains active until current_period_end
                sub.ended_at = sub.current_period_end
            elif not cancel_at_cycle_end:
                ended = _ts_to_dt(rzp_res.get("ended_at")) if isinstance(rzp_res, dict) else None
                sub.ended_at = ended or now
            elif isinstance(rzp_res, dict) and rzp_res.get("ended_at"):
                sub.ended_at = _ts_to_dt(rzp_res.get("ended_at"))
            meta = dict(sub.metadata or {})
            meta["cancellation_reason"] = reason or "Customer requested cancellation"
            meta["cancelled_by_user_id"] = str(user.id) if user else ""
            if rzp_res:
                meta["razorpay_cancel_response"] = rzp_res
            sub.metadata = meta
            sub.save()

            logger.info(f"Cancelled subscription {sub.id} (cycle_end={cancel_at_cycle_end}) for company={company.name}")

            return {
                "success": True,
                "subscription_id": str(sub.id),
                "razorpay_subscription_id": sub.razorpay_subscription_id,
                "status": sub.status,
                "cancel_at_cycle_end": sub.cancel_at_cycle_end,
                "access_valid_until": (sub.ended_at or sub.current_period_end).isoformat(),
                "message": (
                    "Subscription cancelled. Auto-renewal is stopped and paid access remains active until the end of your current billing period."
                    if (sub.current_period_end and sub.current_period_end > now and not has_refund)
                    else (
                        "Subscription cancelled at cycle end. Access remains active until the end of your paid period."
                        if cancel_at_cycle_end
                        else "Subscription cancelled immediately."
                    )
                ),
            }

    @classmethod
    def pause_subscription(cls, company, user) -> Dict[str, Any]:
        sub_lookup = Subscription.objects.filter(
            company=company,
            status='active',
            subscription_mode='recurring',
        ).order_by('-created_at').first()
        if not sub_lookup or not sub_lookup.razorpay_subscription_id:
            raise ValidationError("No active recurring subscription found to pause.")

        supported, err_msg = RazorpayService.is_plan_change_supported(sub_lookup.payment_method_type)
        if not supported:
            raise ValidationError(err_msg.replace("upgraded or downgraded in-place", "paused"))

        rzp_res = RazorpayService.pause_subscription(sub_lookup.razorpay_subscription_id, pause_at="now")
        if not isinstance(rzp_res, dict) or rzp_res.get("id") != sub_lookup.razorpay_subscription_id:
            raise RazorpayAPIError("Razorpay returned an invalid pause response.")
        gw_pause_status = str(rzp_res.get("status") or "").lower()
        if gw_pause_status != "paused":
            raise RazorpayAPIError(f"Razorpay did not confirm subscription pause (status: '{gw_pause_status or 'unknown'}').")

        with transaction.atomic():
            sub = Subscription.objects.select_for_update().get(id=sub_lookup.id)
            sub.status = 'paused'
            sub.gateway_status = gw_pause_status
            sub.paused_at = _ts_to_dt(rzp_res.get("paused_at")) or timezone.now()
            sub.mandate_status = 'paused'
            sub.save(update_fields=['status', 'gateway_status', 'paused_at', 'mandate_status', 'updated_at'])

        return {
            "success": True,
            "subscription_id": str(sub.id),
            "status": sub.status,
            "message": "Subscription billing has been paused.",
        }

    @classmethod
    def resume_subscription(cls, company, user) -> Dict[str, Any]:
        sub_lookup = Subscription.objects.filter(
            company=company,
            status='paused',
            subscription_mode='recurring',
        ).order_by('-created_at').first()
        if not sub_lookup or not sub_lookup.razorpay_subscription_id:
            raise ValidationError("No paused recurring subscription found to resume.")

        rzp_res = RazorpayService.resume_subscription(sub_lookup.razorpay_subscription_id, resume_at="now")
        if not isinstance(rzp_res, dict) or rzp_res.get("id") != sub_lookup.razorpay_subscription_id:
            raise RazorpayAPIError("Razorpay returned an invalid resume response.")
        gw_resume_status = str(rzp_res.get("status") or "").lower()
        if gw_resume_status != "active":
            raise RazorpayAPIError(f"Razorpay did not confirm subscription resume (status: '{gw_resume_status or 'unknown'}').")

        with transaction.atomic():
            sub = Subscription.objects.select_for_update().get(id=sub_lookup.id)
            sub.status = 'active'
            sub.gateway_status = gw_resume_status
            sub.paused_at = None
            sub.mandate_status = 'active'
            if isinstance(rzp_res, dict) and rzp_res.get("charge_at"):
                sub.next_billing_at = _ts_to_dt(rzp_res.get("charge_at"))
                sub.charge_at = sub.next_billing_at
            sub.save()

        return {
            "success": True,
            "subscription_id": str(sub.id),
            "status": sub.status,
            "message": "Subscription has been resumed.",
        }

    @classmethod
    def change_subscription_plan(
        cls,
        company,
        user,
        new_plan_id: str,
        schedule_mode: str = "cycle_end",
        quantity: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Upgrades, downgrades, or changes billing interval on a recurring Razorpay Subscription.
        Enforces UPI AutoPay restrictions and persists PlanChangeHistory.
        """
        sub_lookup = Subscription.objects.filter(
            company=company,
            status__in=('active', 'authenticated'),
            subscription_mode='recurring',
        ).select_related('plan').order_by('-created_at').first()

        if not sub_lookup or not sub_lookup.razorpay_subscription_id:
            raise ValidationError("No active recurring subscription found to update.")

        try:
            new_plan = SubscriptionPlan.objects.get(id=new_plan_id, is_active=True)
        except SubscriptionPlan.DoesNotExist:
            raise ValidationError(f"Target plan '{new_plan_id}' does not exist or is not active.")

        if new_plan.id == sub_lookup.plan_id and (quantity is None or int(quantity) == sub_lookup.quantity):
            raise ValidationError("Subscription is already on the selected plan.")

        supported, err_msg = RazorpayService.is_plan_change_supported(sub_lookup.payment_method_type)
        if not supported:
            raise ValidationError(err_msg)

        rzp_plan_id = cls.ensure_razorpay_plan(new_plan)
        schedule_val = "now" if schedule_mode == "now" else "cycle_end"
        update_payload: Dict[str, Any] = {
            "plan_id": rzp_plan_id,
            "schedule_change_at": schedule_val,
            "customer_notify": 1,
        }
        if quantity is not None:
            update_payload["quantity"] = max(1, int(quantity))

        rzp_res = RazorpayService.update_subscription(sub_lookup.razorpay_subscription_id, update_payload)
        if not isinstance(rzp_res, dict) or rzp_res.get("id") != sub_lookup.razorpay_subscription_id:
            raise RazorpayAPIError("Razorpay returned an invalid subscription update response.")
        if schedule_val == "now" and rzp_res.get("plan_id") and rzp_res.get("plan_id") != rzp_plan_id:
            raise RazorpayAPIError("Razorpay did not apply the immediate plan update.")

        if new_plan.billing_interval != sub_lookup.plan.billing_interval:
            change_type = 'interval_change'
        elif new_plan.total_amount_paise > sub_lookup.plan.total_amount_paise:
            change_type = 'upgrade'
        else:
            change_type = 'downgrade'

        with transaction.atomic():
            sub = Subscription.objects.select_for_update().get(id=sub_lookup.id)
            now = timezone.now()
            effective_at = now if schedule_val == "now" else sub.current_period_end

            PlanChangeHistory.objects.create(
                subscription=sub,
                company=company,
                user=user,
                from_plan=sub.plan,
                to_plan=new_plan,
                change_type=change_type,
                schedule_mode=schedule_val,
                status='applied' if schedule_val == 'now' else 'pending',
                effective_at=effective_at,
                gateway_response=rzp_res if isinstance(rzp_res, dict) else {},
            )

            if schedule_val == "now":
                sub.plan = new_plan
                sub.billing_interval = new_plan.billing_interval
                sub.razorpay_plan_id = rzp_plan_id
                if quantity is not None:
                    sub.quantity = max(1, int(quantity))
                sub.pending_plan = None
                sub.pending_change_effective_at = None
                sub.plan_snapshot = _plan_snapshot(new_plan)
            else:
                sub.pending_plan = new_plan
                sub.pending_change_effective_at = sub.current_period_end

            sub.save()

        return {
            "success": True,
            "subscription_id": str(sub.id),
            "change_type": change_type,
            "schedule_mode": schedule_val,
            "current_plan_id": sub.plan_id,
            "pending_plan_id": sub.pending_plan_id,
            "effective_at": effective_at.isoformat() if effective_at else None,
            "message": (
                f"Plan updated immediately to {new_plan.name}."
                if schedule_val == "now"
                else f"Plan change to {new_plan.name} scheduled for end of current cycle."
            ),
        }

    @classmethod
    def cancel_pending_plan_change(cls, company, user) -> Dict[str, Any]:
        sub_lookup = Subscription.objects.filter(
            company=company,
            pending_plan__isnull=False,
            subscription_mode='recurring',
        ).order_by('-created_at').first()

        if not sub_lookup or not sub_lookup.razorpay_subscription_id:
            raise ValidationError("No pending scheduled plan change found.")

        RazorpayService.cancel_scheduled_changes(sub_lookup.razorpay_subscription_id)
        with transaction.atomic():
            sub = Subscription.objects.select_for_update().get(id=sub_lookup.id)
            PlanChangeHistory.objects.filter(subscription=sub, status='pending').update(
                status='cancelled',
                updated_at=timezone.now(),
            )
            sub.pending_plan = None
            sub.pending_change_effective_at = None
            sub.save(update_fields=['pending_plan', 'pending_change_effective_at', 'updated_at'])

        return {
            "success": True,
            "subscription_id": str(sub.id),
            "message": "Scheduled plan change cancelled.",
        }

    @classmethod
    def _apply_subscription_snapshot_locked(cls, sub: Subscription, rzp_sub: Dict[str, Any], event_type: str = "") -> None:
        """
        Applies authoritative Razorpay subscription state to `sub` inside select_for_update().
        Respects terminal/out-of-order guards so stale events never reactivate cancelled subscriptions.
        """
        if not isinstance(rzp_sub, dict):
            return

        gw_status = str(rzp_sub.get("status") or "").lower()
        now = timezone.now()
        if gw_status:
            sub.gateway_status = gw_status

        if rzp_sub.get("paid_count") is not None:
            sub.paid_count = int(rzp_sub["paid_count"])
        if rzp_sub.get("remaining_count") is not None:
            sub.remaining_count = int(rzp_sub["remaining_count"])
        if rzp_sub.get("quantity") is not None:
            sub.quantity = max(1, int(rzp_sub["quantity"]))
        if rzp_sub.get("charge_at"):
            sub.charge_at = _ts_to_dt(rzp_sub["charge_at"])
            sub.next_billing_at = sub.charge_at
        if rzp_sub.get("payment_method"):
            sub.payment_method_type = str(rzp_sub["payment_method"]).lower()

        # Terminal states cannot be overwritten back to active/pending by stale events
        if sub.status in ('cancelled', 'completed') and event_type not in ('subscription.completed', 'subscription.cancelled'):
            sub.last_reconciled_at = now
            sub.save()
            return
        if sub.status == 'completed' and event_type == 'subscription.cancelled':
            sub.last_reconciled_at = now
            sub.save()
            return

        if event_type == 'subscription.authenticated' or (not event_type and gw_status == 'authenticated'):
            if sub.status == 'created':
                sub.status = 'authenticated'
                sub.mandate_status = 'authenticated'
            cls._activate_trial_if_requested(sub, now)
        elif event_type == 'subscription.activated' or (not event_type and gw_status == 'active'):
            if sub.status in ('created', 'authenticated', 'pending', 'past_due', 'paused', 'halted'):
                sub.status = 'active'
                sub.mandate_status = 'active'
                sub.grace_until = None
                sub.paused_at = None
                if rzp_sub.get("current_start"):
                    sub.current_period_start = _ts_to_dt(rzp_sub["current_start"]) or sub.current_period_start
                if rzp_sub.get("current_end"):
                    sub.current_period_end = _ts_to_dt(rzp_sub["current_end"]) or sub.current_period_end
        elif event_type == 'subscription.pending' or (not event_type and gw_status == 'pending'):
            # Do not let an out-of-order pending event from an older cycle downgrade a newer paid cycle
            gw_paid_count = rzp_sub.get("paid_count")
            if gw_paid_count is not None and int(gw_paid_count) < (sub.paid_count or 0):
                sub.last_reconciled_at = now
                sub.save()
                return
            sub.status = 'pending'
            grace_days = EntitlementService.get_grace_days()
            if not sub.grace_until:
                sub.grace_until = now + timedelta(days=grace_days)
        elif event_type == 'subscription.halted' or (not event_type and gw_status == 'halted'):
            sub.status = 'halted'
            sub.mandate_status = 'halted'
            sub.grace_until = None
        elif event_type == 'subscription.paused' or (not event_type and gw_status == 'paused'):
            sub.status = 'paused'
            sub.mandate_status = 'paused'
            sub.paused_at = _ts_to_dt(rzp_sub.get("paused_at")) or now
        elif event_type == 'subscription.resumed':
            sub.status = 'active'
            sub.mandate_status = 'active'
            sub.paused_at = None
        elif event_type == 'subscription.cancelled' or (not event_type and gw_status == 'cancelled'):
            sub.status = 'cancelled'
            sub.mandate_status = 'cancelled'
            sub.cancelled_at = sub.cancelled_at or now
            sub.next_billing_at = None
            ended = _ts_to_dt(rzp_sub.get("ended_at"))
            if sub.current_period_end and sub.current_period_end > now and not _has_subscription_refund(sub):
                sub.ended_at = sub.current_period_end
            elif ended:
                sub.ended_at = ended
        elif event_type == 'subscription.completed' or (not event_type and gw_status == 'completed'):
            sub.status = 'completed'
            sub.ended_at = _ts_to_dt(rzp_sub.get("ended_at")) or sub.current_period_end or now
            sub.next_billing_at = None
        elif event_type == 'subscription.expired' or (not event_type and gw_status == 'expired'):
            if sub.status in ('created', 'authenticated'):
                sub.status = 'expired'
                sub.ended_at = now
        elif event_type == 'subscription.updated':
            # Apply plan switch if Razorpay plan_id changed
            new_rzp_plan_id = rzp_sub.get("plan_id")
            if new_rzp_plan_id and new_rzp_plan_id != sub.razorpay_plan_id:
                matched_plan = SubscriptionPlan.objects.filter(razorpay_plan_id=new_rzp_plan_id).first()
                if matched_plan:
                    sub.plan = matched_plan
                    sub.billing_interval = matched_plan.billing_interval
                    sub.razorpay_plan_id = new_rzp_plan_id
                    sub.plan_snapshot = _plan_snapshot(matched_plan)
                    sub.pending_plan = None
                    sub.pending_change_effective_at = None
                    PlanChangeHistory.objects.filter(subscription=sub, status='pending').update(
                        status='applied',
                        updated_at=now,
                    )

        sub.last_reconciled_at = now
        sub.save()

    @classmethod
    def process_webhook_event(
        cls,
        event_payload: Dict[str, Any],
        signature: str,
        raw_body: bytes,
        header_event_id: str = ""
    ) -> Dict[str, Any]:
        """
        Durable, idempotent Razorpay Webhook inbox processor.
        Supports both Razorpay Subscriptions lifecycle events and legacy Orders events.
        """
        if not RazorpayService.verify_webhook_signature(raw_body, signature):
            logger.warning("Rejected webhook with invalid signature.")
            raise ValidationError("Invalid webhook signature.")

        clean_header_id = (header_event_id or "").strip()
        payload_event_id = str(event_payload.get("event_id") or event_payload.get("id") or "").strip()
        body_digest = hashlib.sha256(raw_body or b"").hexdigest()
        event_id = clean_header_id or payload_event_id or f"sha256:{body_digest}"
        event_type = str(event_payload.get("event") or "unknown").strip()
        event_created_at = _ts_to_dt(event_payload.get("created_at"))

        payload_root = event_payload.get("payload", {}) or {}
        sub_entity = (payload_root.get("subscription") or {}).get("entity") or {}
        payment_entity = (payload_root.get("payment") or {}).get("entity") or {}
        invoice_entity = (payload_root.get("invoice") or {}).get("entity") or {}
        refund_entity = (payload_root.get("refund") or {}).get("entity") or {}

        rzp_sub_id = str(
            sub_entity.get("id")
            or invoice_entity.get("subscription_id")
            or payment_entity.get("subscription_id")
            or ""
        ).strip()
        rzp_pay_id = str(payment_entity.get("id") or refund_entity.get("payment_id") or "").strip()

        webhook_record, _ = WebhookEvent.objects.get_or_create(
            event_id=event_id,
            defaults={
                "event_type": event_type,
                "razorpay_subscription_id": rzp_sub_id,
                "razorpay_payment_id": rzp_pay_id,
                "event_created_at": event_created_at,
                "signature": signature,
                "signature_verified": True,
                "payload": event_payload,
                "processing_status": "pending",
            }
        )

        if webhook_record.processing_status == 'processed':
            logger.info(f"Duplicate webhook event {event_id} ignored (already processed).")
            return {"status": "ignored", "reason": "duplicate_event", "event_id": event_id}

        try:
            with transaction.atomic():
                locked_event = WebhookEvent.objects.select_for_update().get(id=webhook_record.id)
                if locked_event.processing_status == 'processed':
                    return {"status": "ignored", "reason": "duplicate_event", "event_id": event_id}

                locked_sub = None
                if rzp_sub_id:
                    locked_sub = Subscription.objects.select_for_update().filter(
                        razorpay_subscription_id=rzp_sub_id
                    ).select_related('plan').first()

                if locked_sub:
                    locked_event.subscription = locked_sub
                    locked_event.company = locked_sub.company

                # 1. Subscription lifecycle events
                if event_type == "subscription.charged" and locked_sub:
                    now = timezone.now()
                    p_start = _ts_to_dt(sub_entity.get("current_start")) or locked_sub.current_period_start or now
                    p_end = _ts_to_dt(sub_entity.get("current_end")) or _compute_period_end(p_start, locked_sub.plan)
                    charge_at = _ts_to_dt(sub_entity.get("charge_at")) or p_end
                    paid_count = int(sub_entity.get("paid_count") or (locked_sub.paid_count + 1))

                    pay_id = str(payment_entity.get("id") or "").strip()
                    inv_id = str(invoice_entity.get("id") or payment_entity.get("invoice_id") or "").strip()
                    paid_amount = int(payment_entity.get("amount") or (locked_sub.plan.total_amount_paise * max(1, locked_sub.quantity or 1)))
                    paid_currency = str(payment_entity.get("currency") or locked_sub.plan.currency).upper()
                    payment_method = str(payment_entity.get("method") or "")

                    if pay_id:
                        _, _, created_new = cls._record_subscription_charge_locked(
                            sub=locked_sub,
                            razorpay_payment_id=pay_id,
                            amount_paise=paid_amount,
                            currency=paid_currency,
                            payment_method=payment_method,
                            razorpay_invoice_id=inv_id,
                            transaction_type='recurring_charge',
                            period_start=p_start,
                            period_end=p_end,
                            cycle_number=paid_count,
                            activated_via="razorpay_webhook_charged",
                        )
                        if created_new:
                            # Supersede any other active subscription on company when first recurring charge lands
                            Subscription.objects.filter(
                                company=locked_sub.company,
                                status__in=('active', 'cancelled', 'pending', 'past_due'),
                                ended_at__isnull=True,
                            ).exclude(id=locked_sub.id).update(
                                status='completed',
                                ended_at=now,
                                updated_at=now,
                            )

                    # Apply pending plan switch if Razorpay shifted plan_id on renewal
                    new_rzp_plan_id = sub_entity.get("plan_id")
                    if new_rzp_plan_id and new_rzp_plan_id != locked_sub.razorpay_plan_id:
                        matched_plan = SubscriptionPlan.objects.filter(razorpay_plan_id=new_rzp_plan_id).first()
                        if matched_plan:
                            locked_sub.plan = matched_plan
                            locked_sub.billing_interval = matched_plan.billing_interval
                            locked_sub.razorpay_plan_id = new_rzp_plan_id
                            locked_sub.plan_snapshot = _plan_snapshot(matched_plan)
                            locked_sub.pending_plan = None
                            locked_sub.pending_change_effective_at = None
                            PlanChangeHistory.objects.filter(subscription=locked_sub, status='pending').update(
                                status='applied',
                                updated_at=now,
                            )

                    if locked_sub.status not in ('cancelled', 'completed'):
                        locked_sub.status = 'active'
                        locked_sub.mandate_status = 'active'
                        locked_sub.grace_until = None
                    locked_sub.gateway_status = sub_entity.get("status") or 'active'
                    locked_sub.paid_count = paid_count
                    if sub_entity.get("remaining_count") is not None:
                        locked_sub.remaining_count = int(sub_entity["remaining_count"])
                    locked_sub.current_period_start = p_start
                    locked_sub.current_period_end = p_end
                    locked_sub.charge_at = charge_at
                    locked_sub.next_billing_at = charge_at
                    if payment_method:
                        locked_sub.payment_method_type = payment_method.lower()
                    locked_sub.last_reconciled_at = now
                    locked_sub.save()

                elif event_type in (
                    "subscription.authenticated",
                    "subscription.activated",
                    "subscription.pending",
                    "subscription.halted",
                    "subscription.paused",
                    "subscription.resumed",
                    "subscription.cancelled",
                    "subscription.completed",
                    "subscription.expired",
                    "subscription.updated",
                ) and locked_sub:
                    cls._apply_subscription_snapshot_locked(locked_sub, sub_entity, event_type=event_type)

                elif event_type == "invoice.paid" and locked_sub:
                    pay_id = str(invoice_entity.get("payment_id") or payment_entity.get("id") or "").strip()
                    inv_id = str(invoice_entity.get("id") or "").strip()
                    qty = max(1, int(locked_sub.quantity or 1))
                    amt = int(invoice_entity.get("amount_paid") or invoice_entity.get("amount") or (locked_sub.plan.total_amount_paise * qty))
                    curr = str(invoice_entity.get("currency") or locked_sub.plan.currency).upper()
                    p_start = _ts_to_dt(invoice_entity.get("billing_start")) or locked_sub.current_period_start
                    p_end = _ts_to_dt(invoice_entity.get("billing_end")) or locked_sub.current_period_end
                    if pay_id:
                        cls._record_subscription_charge_locked(
                            sub=locked_sub,
                            razorpay_payment_id=pay_id,
                            amount_paise=amt,
                            currency=curr,
                            razorpay_invoice_id=inv_id,
                            transaction_type='recurring_charge',
                            period_start=p_start,
                            period_end=p_end,
                            activated_via="razorpay_webhook_invoice_paid",
                        )

                elif event_type == "payment.captured":
                    order_id = payment_entity.get("order_id")
                    payment_id = payment_entity.get("id")
                    paid_amount = payment_entity.get("amount")
                    paid_currency = str(payment_entity.get("currency") or "").upper()
                    payment_method = str(payment_entity.get("method") or "")[:50]

                    if order_id and payment_id:
                        txn = PaymentTransaction.objects.select_for_update().filter(
                            razorpay_order_id=order_id
                        ).first()
                        if txn:
                            locked_event.company = txn.company
                            if paid_amount is not None and int(paid_amount) != txn.amount_paise:
                                raise ValidationError(
                                    f"Webhook amount mismatch for order={order_id}: "
                                    f"expected {txn.amount_paise}, got {paid_amount}."
                                )
                            if paid_currency and paid_currency != txn.currency.upper():
                                raise ValidationError(
                                    f"Webhook currency mismatch for order={order_id}: "
                                    f"expected {txn.currency}, got {paid_currency}."
                                )
                            if txn.status != 'captured' or not txn.subscription_id:
                                cls._activate_transaction_subscription_locked(
                                    txn=txn,
                                    razorpay_payment_id=payment_id,
                                    payment_method=payment_method,
                                    activated_via="razorpay_webhook",
                                )

                elif event_type == "payment.failed":
                    order_id = payment_entity.get("order_id")
                    payment_id = payment_entity.get("id")
                    err_desc = payment_entity.get("error_description") or "Payment failed"
                    if order_id:
                        txn = PaymentTransaction.objects.select_for_update().filter(
                            razorpay_order_id=order_id
                        ).first()
                        # Protect captured/refunded payment records from out-of-order failed webhooks
                        if txn and txn.status not in ('captured', 'refunded'):
                            txn.status = 'failed'
                            txn.failure_reason = err_desc
                            txn.save(update_fields=['status', 'failure_reason', 'updated_at'])
                    elif locked_sub and payment_id:
                        existing = PaymentTransaction.objects.filter(razorpay_payment_id=payment_id).first()
                        if not existing:
                            PaymentTransaction.objects.create(
                                transaction_number=f"TXN-{uuid.uuid4().hex[:12].upper()}",
                                company=locked_sub.company,
                                user=locked_sub.user,
                                subscription=locked_sub,
                                transaction_type='recurring_charge',
                                razorpay_subscription_id=locked_sub.razorpay_subscription_id,
                                razorpay_invoice_id=str(payment_entity.get("invoice_id") or ""),
                                razorpay_payment_id=payment_id,
                                amount_paise=int(payment_entity.get("amount") or locked_sub.plan.total_amount_paise),
                                currency=str(payment_entity.get("currency") or locked_sub.plan.currency).upper(),
                                status='failed',
                                failure_reason=err_desc,
                            )

                elif event_type == "refund.processed":
                    payment_id = refund_entity.get("payment_id")
                    refunded_amt = refund_entity.get("amount")
                    if payment_id:
                        txn = PaymentTransaction.objects.select_for_update().filter(
                            razorpay_payment_id=payment_id
                        ).first()
                        if txn and txn.status == 'captured':
                            txn.status = 'refunded'
                            txn.save(update_fields=['status', 'updated_at'])
                            InvoiceService.mark_invoice_refunded(txn, refunded_amount_paise=refunded_amt)
                            if txn.subscription_id:
                                ref_sub = Subscription.objects.select_for_update().filter(id=txn.subscription_id).first()
                                if ref_sub:
                                    meta = dict(ref_sub.metadata or {})
                                    meta["refunded"] = True
                                    ref_sub.metadata = meta
                                    if ref_sub.status == 'cancelled':
                                        ref_sub.ended_at = timezone.now()
                                    ref_sub.save(update_fields=['metadata', 'ended_at', 'updated_at'])

                locked_event.processing_status = 'processed'
                locked_event.error_message = ''
                locked_event.processed_at = timezone.now()
                locked_event.save(update_fields=[
                    'company', 'subscription', 'processing_status', 'error_message', 'processed_at'
                ])

                return {
                    "status": "success",
                    "event_id": event_id,
                    "event_type": event_type,
                    "razorpay_subscription_id": rzp_sub_id,
                }

        except Exception as e:
            logger.error(f"Error processing webhook event {event_id}: {e}", exc_info=True)
            WebhookEvent.objects.filter(id=webhook_record.id).update(
                processing_status='failed',
                error_message=str(e),
                retry_count=webhook_record.retry_count + 1,
            )
            raise

    @classmethod
    def reconcile_subscription(cls, sub: Subscription, fetch_invoices: bool = True) -> Dict[str, Any]:
        """
        Fetches authoritative subscription and invoice state from Razorpay to repair
        any missed or delayed webhooks without creating duplicate charges or extensions.
        """
        if not sub.razorpay_subscription_id or sub.subscription_mode != 'recurring':
            return {"reconciled": False, "reason": "not_recurring"}

        rzp_sub = RazorpayService.fetch_subscription(sub.razorpay_subscription_id)
        invoices_res = RazorpayService.fetch_subscription_invoices(sub.razorpay_subscription_id) if fetch_invoices else {}

        with transaction.atomic():
            locked_sub = Subscription.objects.select_for_update().select_related('plan').get(id=sub.id)
            cls._apply_subscription_snapshot_locked(locked_sub, rzp_sub)

            if locked_sub.status in ('active', 'authenticated') and isinstance(locked_sub.metadata, dict):
                if "pending_checkout_verification" in locked_sub.metadata:
                    meta = dict(locked_sub.metadata)
                    meta.pop("pending_checkout_verification", None)
                    locked_sub.metadata = meta
                    locked_sub.save(update_fields=['metadata', 'updated_at'])

            items = invoices_res.get("items", []) if isinstance(invoices_res, dict) else []
            repaired_invoices = 0
            qty = max(1, int(locked_sub.quantity or 1))
            for idx, inv_item in enumerate(items, start=1):
                if str(inv_item.get("status") or "").lower() == "paid" and inv_item.get("payment_id"):
                    pay_id = str(inv_item["payment_id"])
                    amt = int(inv_item.get("amount_paid") or inv_item.get("amount") or (locked_sub.plan.total_amount_paise * qty))
                    curr = str(inv_item.get("currency") or locked_sub.plan.currency).upper()
                    p_start = _ts_to_dt(inv_item.get("billing_start")) or locked_sub.current_period_start
                    p_end = _ts_to_dt(inv_item.get("billing_end")) or locked_sub.current_period_end
                    _, _, created_new = cls._record_subscription_charge_locked(
                        sub=locked_sub,
                        razorpay_payment_id=pay_id,
                        amount_paise=amt,
                        currency=curr,
                        razorpay_invoice_id=str(inv_item.get("id") or ""),
                        period_start=p_start,
                        period_end=p_end,
                        cycle_number=idx,
                        activated_via="razorpay_reconciliation_job",
                    )
                    if created_new:
                        repaired_invoices += 1

        return {
            "reconciled": True,
            "subscription_id": str(sub.id),
            "status": locked_sub.status,
            "repaired_invoices": repaired_invoices,
        }

    @classmethod
    def reconcile_open_subscriptions(cls) -> Dict[str, Any]:
        """Scheduled reconciliation sweep across open recurring subscriptions."""
        open_subs = Subscription.objects.filter(
            subscription_mode='recurring',
            razorpay_subscription_id__gt='',
            status__in=('created', 'authenticated', 'active', 'pending', 'past_due', 'paused', 'halted'),
        ).select_related('plan')

        checked = 0
        repaired = 0
        errors = 0
        for sub in open_subs:
            checked += 1
            try:
                res = cls.reconcile_subscription(sub)
                if res.get("repaired_invoices"):
                    repaired += res["repaired_invoices"]
            except Exception as e:
                errors += 1
                logger.error(
                    f"Reconciliation failed for subscription={sub.id} rzp={sub.razorpay_subscription_id}: {e}",
                    exc_info=True,
                )

        return {"checked": checked, "repaired_invoices": repaired, "errors": errors}
