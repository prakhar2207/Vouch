import hashlib
import logging
import uuid
from datetime import timedelta
from typing import Dict, Any, Optional, Tuple
from django.utils import timezone
from django.db import transaction
from rest_framework.exceptions import ValidationError, PermissionDenied

from apps.billing.models import (
    SubscriptionPlan,
    Subscription,
    PaymentTransaction,
    BillingInvoice,
    WebhookEvent
)
from apps.billing.services.razorpay_service import RazorpayService
from apps.billing.services.invoice_service import InvoiceService
from apps.billing.services.entitlement_service import EntitlementService

logger = logging.getLogger(__name__)


class SubscriptionService:
    """
    Core subscription orchestration service.
    Handles checkout order generation, cryptographic payment verification,
    subscription activation, renewals, cancellations, and webhook event dispatch.
    """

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
        if plan.billing_interval == 'annual':
            period_end = now + timedelta(days=365)
        else:
            period_end = now + timedelta(days=30)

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
        reason: str = ""
    ) -> Dict[str, Any]:
        """
        Cancels the active company subscription.
        Access continues until current_period_end per standard SaaS billing policy.
        """
        with transaction.atomic():
            sub = Subscription.objects.select_for_update().filter(
                company=company,
                status='active'
            ).order_by('-created_at').first()

            if not sub:
                raise ValidationError("No active subscription found to cancel.")

            sub.status = 'cancelled'
            sub.cancelled_at = timezone.now()
            meta = dict(sub.metadata)
            meta["cancellation_reason"] = reason or "Customer requested cancellation"
            meta["cancelled_by_user_id"] = str(user.id) if user else ""
            sub.metadata = meta
            sub.save(update_fields=['status', 'cancelled_at', 'metadata', 'updated_at'])

            logger.info(f"Cancelled subscription {sub.id} for company={company.name}")

            return {
                "success": True,
                "subscription_id": str(sub.id),
                "status": sub.status,
                "access_valid_until": sub.current_period_end.isoformat(),
                "message": "Subscription cancelled. Access remains active until the end of your billing cycle."
            }

    @classmethod
    def process_webhook_event(
        cls,
        event_payload: Dict[str, Any],
        signature: str,
        raw_body: bytes,
        header_event_id: str = ""
    ) -> Dict[str, Any]:
        """
        Idempotent Razorpay Webhook processor.
        Verifies cryptographic authenticity of raw body, deduplicates via X-Razorpay-Event-Id
        (or payload ID / body SHA-256 fallback), validates amount/currency consistency,
        activates subscriptions when frontend callback was missed, and protects against
        out-of-order overwrites.
        """
        # 1. Verify webhook signature
        if not RazorpayService.verify_webhook_signature(raw_body, signature):
            logger.warning("Rejected webhook with invalid signature.")
            raise ValidationError("Invalid webhook signature.")

        clean_header_id = (header_event_id or "").strip()
        payload_event_id = str(event_payload.get("event_id") or event_payload.get("id") or "").strip()
        body_digest = hashlib.sha256(raw_body or b"").hexdigest()
        event_id = clean_header_id or payload_event_id or f"sha256:{body_digest}"
        event_type = event_payload.get("event") or "unknown"

        webhook_record, _ = WebhookEvent.objects.get_or_create(
            event_id=event_id,
            defaults={
                "event_type": event_type,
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

                if event_type == "payment.captured":
                    payment_entity = event_payload.get("payload", {}).get("payment", {}).get("entity", {})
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
                    payment_entity = event_payload.get("payload", {}).get("payment", {}).get("entity", {})
                    order_id = payment_entity.get("order_id")
                    if order_id:
                        txn = PaymentTransaction.objects.select_for_update().filter(
                            razorpay_order_id=order_id
                        ).first()
                        # Protect captured/refunded payment records from out-of-order failed webhooks
                        if txn and txn.status not in ('captured', 'refunded'):
                            txn.status = 'failed'
                            txn.failure_reason = payment_entity.get("error_description", "Payment failed")
                            txn.save(update_fields=['status', 'failure_reason', 'updated_at'])

                elif event_type == "refund.processed":
                    refund_entity = event_payload.get("payload", {}).get("refund", {}).get("entity", {})
                    payment_id = refund_entity.get("payment_id")
                    if payment_id:
                        txn = PaymentTransaction.objects.select_for_update().filter(
                            razorpay_payment_id=payment_id
                        ).first()
                        if txn and txn.status == 'captured':
                            txn.status = 'refunded'
                            txn.save(update_fields=['status', 'updated_at'])

                elif event_type == "subscription.cancelled":
                    sub_entity = event_payload.get("payload", {}).get("subscription", {}).get("entity", {})
                    sub_id = sub_entity.get("id")
                    if sub_id:
                        sub = Subscription.objects.select_for_update().filter(
                            razorpay_subscription_id=sub_id
                        ).first()
                        if sub:
                            sub.status = 'cancelled'
                            sub.cancelled_at = timezone.now()
                            sub.save(update_fields=['status', 'cancelled_at', 'updated_at'])

                locked_event.processing_status = 'processed'
                locked_event.error_message = ''
                locked_event.processed_at = timezone.now()
                locked_event.save(update_fields=['processing_status', 'error_message', 'processed_at'])

                return {"status": "success", "event_id": event_id, "event_type": event_type}

        except Exception as e:
            logger.error(f"Error processing webhook event {event_id}: {e}", exc_info=True)
            WebhookEvent.objects.filter(id=webhook_record.id).update(
                processing_status='failed',
                error_message=str(e),
                retry_count=webhook_record.retry_count + 1,
            )
            raise
