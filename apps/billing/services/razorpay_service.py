import os
import hmac
import hashlib
import logging
from typing import Dict, Any, Optional
import requests
from django.conf import settings
from rest_framework import status
from rest_framework.exceptions import APIException, ValidationError

logger = logging.getLogger(__name__)


class RazorpayAuthError(APIException):
    status_code = status.HTTP_401_UNAUTHORIZED
    default_detail = "Razorpay authentication failed. Please verify gateway credentials."
    default_code = "razorpay_authentication_failed"


class RazorpayAPIError(APIException):
    status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
    default_detail = "Payment gateway error occurred while communicating with Razorpay."
    default_code = "razorpay_api_error"


class RazorpayService:
    """
    Official Razorpay Gateway & Subscription integration service.
    Handles cryptographic signature verification, order creation,
    and webhook authenticity checks.
    """

    MIN_ORDER_AMOUNT_PAISE = 100

    @classmethod
    def get_environment(cls) -> str:
        key_id = cls.get_key_id()
        if key_id.startswith("rzp_live_"):
            return "live"
        if key_id.startswith("rzp_test_"):
            return "test"
        if hasattr(settings, "RAZORPAY_ENVIRONMENT"):
            env_val = str(getattr(settings, "RAZORPAY_ENVIRONMENT") or "test").strip().lower()
            return "live" if env_val == "live" else "test"
        return "test"

    @classmethod
    def is_plan_change_supported(cls, payment_method_type: str) -> tuple[bool, str]:
        """
        Enforces Razorpay documented payment-method restrictions on subscription updates.
        UPI AutoPay mandates do not support mid-cycle plan/amount/quantity PATCH updates.
        """
        pm = (payment_method_type or "").strip().lower()
        if pm in ("upi", "upi_autopay"):
            return (
                False,
                "UPI AutoPay subscriptions cannot be upgraded or downgraded in-place on Razorpay. "
                "Please cancel future renewals at cycle end and subscribe to the new plan."
            )
        return True, ""

    @classmethod
    def _execute_gateway_call(cls, action: str, fn):
        """
        Shared Razorpay SDK call wrapper normalizing authentication, bad-request,
        and transient gateway/network exceptions without duplicating error handlers.
        """
        import razorpay
        bad_request_err = getattr(razorpay.errors, 'BadRequestError', Exception)
        gateway_err = getattr(razorpay.errors, 'GatewayError', Exception)
        server_err = getattr(razorpay.errors, 'ServerError', Exception)

        try:
            return fn()
        except (RazorpayAuthError, RazorpayAPIError, ValidationError):
            raise
        except bad_request_err as e:
            msg = str(e)
            lower_msg = msg.lower()
            if any(token in lower_msg for token in ("authentication", "unauthorized", "api_key", "invalid key", "key_id")):
                logger.error(f"Razorpay authentication failed during {action}: {msg}")
                raise RazorpayAuthError("Razorpay authentication failed. Verify RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET.")
            logger.error(f"Razorpay BadRequestError during {action}: {msg}")
            raise ValidationError(f"Razorpay rejected {action}: {msg}")
        except (gateway_err, server_err, requests.exceptions.RequestException) as e:
            logger.error(f"Razorpay upstream API error during {action}: {e}")
            raise RazorpayAPIError("Razorpay payment gateway is temporarily unavailable. Please try again.")
        except Exception as e:
            logger.error(f"Unexpected error during Razorpay {action}: {e}", exc_info=True)
            raise RazorpayAPIError(f"Unexpected error communicating with Razorpay during {action}.")

    @classmethod
    def get_key_id(cls) -> str:
        if hasattr(settings, 'RAZORPAY_KEY_ID'):
            return str(getattr(settings, 'RAZORPAY_KEY_ID') or '').strip()
        return os.environ.get('RAZORPAY_KEY_ID', '').strip()

    @classmethod
    def get_key_secret(cls) -> str:
        if hasattr(settings, 'RAZORPAY_KEY_SECRET'):
            return str(getattr(settings, 'RAZORPAY_KEY_SECRET') or '').strip()
        return os.environ.get('RAZORPAY_KEY_SECRET', '').strip()

    @classmethod
    def get_webhook_secret(cls) -> str:
        if hasattr(settings, 'RAZORPAY_WEBHOOK_SECRET'):
            return str(getattr(settings, 'RAZORPAY_WEBHOOK_SECRET') or '').strip()
        return os.environ.get('RAZORPAY_WEBHOOK_SECRET', '').strip()

    @classmethod
    def get_client(cls):
        key_id = cls.get_key_id()
        key_secret = cls.get_key_secret()
        if not key_id or not key_secret:
            raise RazorpayAuthError("Razorpay API credentials (RAZORPAY_KEY_ID / RAZORPAY_KEY_SECRET) are not configured.")
        try:
            import razorpay
            return razorpay.Client(auth=(key_id, key_secret))
        except Exception as e:
            logger.error(f"Failed to instantiate razorpay.Client: {e}")
            raise RazorpayAPIError("Unable to initialize Razorpay SDK client.")

    @classmethod
    def create_order(
        cls,
        amount_paise: int,
        currency: str = 'INR',
        receipt: Optional[str] = None,
        notes: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """
        Creates a Razorpay Order for Standard Checkout via POST https://api.razorpay.com/v1/orders.
        Enforces Razorpay minimum order amount of 100 paise (INR 1.00).
        """
        try:
            amount_int = int(amount_paise)
        except (TypeError, ValueError):
            raise ValidationError("Order amount must be a valid integer in paise.")

        if isinstance(amount_paise, bool) or amount_int < cls.MIN_ORDER_AMOUNT_PAISE:
            raise ValidationError("Order amount must be at least 100 paise (INR 1.00).")

        clean_currency = (currency or 'INR').strip().upper()
        clean_receipt = str(receipt or "").strip()[:40]

        data = {
            "amount": amount_int,
            "currency": clean_currency,
            "receipt": clean_receipt,
            "notes": notes or {},
        }

        client = cls.get_client()

        def _call():
            order = client.order.create(data=data)
            if not isinstance(order, dict) or not order.get("id"):
                raise RazorpayAPIError("Razorpay API returned an invalid order response.")
            return order

        try:
            return cls._execute_gateway_call("order creation", _call)
        except ValidationError as e:
            # Preserve historical APIError contract for invalid order payload rejected by gateway
            raise RazorpayAPIError("Razorpay rejected order creation request.") from e

    # ==========================================
    # Razorpay Plans & Subscriptions APIs
    # ==========================================

    @classmethod
    def create_plan(
        cls,
        period: str,
        interval: int,
        name: str,
        amount_paise: int,
        currency: str = 'INR',
        description: str = '',
        notes: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Creates a Razorpay Plan via POST /v1/plans."""
        amount_int = int(amount_paise)
        if amount_int < cls.MIN_ORDER_AMOUNT_PAISE:
            raise ValidationError("Plan amount must be at least 100 paise (INR 1.00).")

        payload = {
            "period": (period or "yearly").strip().lower(),
            "interval": int(interval or 1),
            "item": {
                "name": str(name).strip()[:100],
                "amount": amount_int,
                "currency": (currency or "INR").strip().upper(),
                "description": str(description or name).strip()[:255],
            },
        }
        if notes:
            payload["notes"] = notes

        client = cls.get_client()

        def _call():
            plan = client.plan.create(data=payload)
            if not isinstance(plan, dict) or not plan.get("id"):
                raise RazorpayAPIError("Razorpay API returned an invalid plan response.")
            return plan

        return cls._execute_gateway_call("plan creation", _call)

    @classmethod
    def fetch_plan(cls, plan_id: str) -> Dict[str, Any]:
        client = cls.get_client()
        return cls._execute_gateway_call("plan fetch", lambda: client.plan.fetch(plan_id))

    @classmethod
    def create_subscription(
        cls,
        razorpay_plan_id: str,
        total_count: int,
        quantity: int = 1,
        customer_notify: bool = True,
        start_at: Optional[int] = None,
        expire_by: Optional[int] = None,
        addons: Optional[list] = None,
        offer_id: Optional[str] = None,
        notes: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Creates a Razorpay Subscription via POST /v1/subscriptions."""
        if not razorpay_plan_id:
            raise ValidationError("razorpay_plan_id is required to create a subscription.")

        payload: Dict[str, Any] = {
            "plan_id": razorpay_plan_id,
            "total_count": max(1, int(total_count)),
            "quantity": max(1, int(quantity)),
            "customer_notify": 1 if customer_notify else 0,
        }
        if start_at is not None:
            payload["start_at"] = int(start_at)
        if expire_by is not None:
            payload["expire_by"] = int(expire_by)
        if addons:
            payload["addons"] = addons
        if offer_id:
            payload["offer_id"] = str(offer_id).strip()
        if notes:
            payload["notes"] = notes

        client = cls.get_client()

        def _call():
            sub = client.subscription.create(data=payload)
            if not isinstance(sub, dict) or not sub.get("id"):
                raise RazorpayAPIError("Razorpay API returned an invalid subscription response.")
            return sub

        return cls._execute_gateway_call("subscription creation", _call)

    @classmethod
    def fetch_subscription(cls, subscription_id: str) -> Dict[str, Any]:
        client = cls.get_client()
        return cls._execute_gateway_call("subscription fetch", lambda: client.subscription.fetch(subscription_id))

    @classmethod
    def update_subscription(cls, subscription_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Updates a subscription via PATCH /v1/subscriptions/:id."""
        client = cls.get_client()
        return cls._execute_gateway_call("subscription update", lambda: client.subscription.edit(subscription_id, payload))

    @classmethod
    def fetch_pending_update(cls, subscription_id: str) -> Dict[str, Any]:
        client = cls.get_client()
        return cls._execute_gateway_call("subscription pending update fetch", lambda: client.subscription.pending_update(subscription_id))

    @classmethod
    def cancel_scheduled_changes(cls, subscription_id: str) -> Dict[str, Any]:
        client = cls.get_client()
        return cls._execute_gateway_call("cancel scheduled subscription changes", lambda: client.subscription.cancel_scheduled_changes(subscription_id))

    @classmethod
    def cancel_subscription(cls, subscription_id: str, cancel_at_cycle_end: bool = True) -> Dict[str, Any]:
        """Cancels a subscription via POST /v1/subscriptions/:id/cancel."""
        client = cls.get_client()
        payload = {"cancel_at_cycle_end": 1 if cancel_at_cycle_end else 0}
        return cls._execute_gateway_call("subscription cancellation", lambda: client.subscription.cancel(subscription_id, payload))

    @classmethod
    def pause_subscription(cls, subscription_id: str, pause_at: str = "now") -> Dict[str, Any]:
        """Pauses an active subscription via POST /v1/subscriptions/:id/pause."""
        client = cls.get_client()
        return cls._execute_gateway_call("subscription pause", lambda: client.subscription.pause(subscription_id, {"pause_at": pause_at}))

    @classmethod
    def resume_subscription(cls, subscription_id: str, resume_at: str = "now") -> Dict[str, Any]:
        """Resumes a paused subscription via POST /v1/subscriptions/:id/resume."""
        client = cls.get_client()
        return cls._execute_gateway_call("subscription resume", lambda: client.subscription.resume(subscription_id, {"resume_at": resume_at}))

    @classmethod
    def fetch_payment(cls, payment_id: str) -> Dict[str, Any]:
        client = cls.get_client()
        return cls._execute_gateway_call("payment fetch", lambda: client.payment.fetch(payment_id))

    @classmethod
    def fetch_invoice(cls, invoice_id: str) -> Dict[str, Any]:
        client = cls.get_client()
        return cls._execute_gateway_call("invoice fetch", lambda: client.invoice.fetch(invoice_id))

    @classmethod
    def fetch_subscription_invoices(cls, subscription_id: str) -> Dict[str, Any]:
        client = cls.get_client()
        return cls._execute_gateway_call("subscription invoices fetch", lambda: client.invoice.all({"subscription_id": subscription_id}))

    @classmethod
    def verify_payment_signature(
        cls,
        razorpay_order_id: str,
        razorpay_payment_id: str,
        razorpay_signature: str
    ) -> bool:
        """
        Cryptographically verifies the Razorpay payment signature using SHA-256 HMAC.
        Payload: {razorpay_order_id}|{razorpay_payment_id}
        """
        if not razorpay_order_id or not razorpay_payment_id or not razorpay_signature:
            return False

        secret = cls.get_key_secret()
        if not secret:
            logger.error("Cannot verify Razorpay payment signature: RAZORPAY_KEY_SECRET is not configured.")
            return False

        msg = f"{razorpay_order_id}|{razorpay_payment_id}".encode('utf-8')
        expected = hmac.new(secret.encode('utf-8'), msg, hashlib.sha256).hexdigest()

        return hmac.compare_digest(expected, razorpay_signature)

    @classmethod
    def verify_subscription_payment_signature(
        cls,
        razorpay_subscription_id: str,
        razorpay_payment_id: str,
        razorpay_signature: str
    ) -> bool:
        """
        Cryptographically verifies the Razorpay subscription payment signature.
        Payload: {razorpay_payment_id}|{razorpay_subscription_id}
        """
        if not razorpay_subscription_id or not razorpay_payment_id or not razorpay_signature:
            return False

        secret = cls.get_key_secret()
        if not secret:
            logger.error("Cannot verify Razorpay subscription signature: RAZORPAY_KEY_SECRET is not configured.")
            return False

        msg = f"{razorpay_payment_id}|{razorpay_subscription_id}".encode('utf-8')
        expected = hmac.new(secret.encode('utf-8'), msg, hashlib.sha256).hexdigest()

        return hmac.compare_digest(expected, razorpay_signature)

    @classmethod
    def verify_webhook_signature(
        cls,
        raw_body: bytes,
        signature: str
    ) -> bool:
        """
        Cryptographically verifies the Razorpay webhook signature header (`X-Razorpay-Signature`).
        Calculates SHA-256 HMAC of raw request body using RAZORPAY_WEBHOOK_SECRET.
        """
        if not raw_body or not signature:
            return False

        webhook_secret = cls.get_webhook_secret()
        if not webhook_secret:
            logger.error("Cannot verify Razorpay webhook signature: RAZORPAY_WEBHOOK_SECRET is not configured.")
            return False

        expected = hmac.new(webhook_secret.encode('utf-8'), raw_body, hashlib.sha256).hexdigest()

        return hmac.compare_digest(expected, signature)

    @classmethod
    def compute_signature(cls, order_id: str, payment_id: str) -> str:
        """
        Utility for automated testing: computes valid HMAC signature.
        """
        secret = cls.get_key_secret()
        msg = f"{order_id}|{payment_id}".encode('utf-8')
        return hmac.new(secret.encode('utf-8'), msg, hashlib.sha256).hexdigest()

    @classmethod
    def compute_subscription_signature(cls, subscription_id: str, payment_id: str) -> str:
        """
        Utility for automated testing: computes valid subscription checkout HMAC signature.
        Payload: {razorpay_payment_id}|{razorpay_subscription_id}
        """
        secret = cls.get_key_secret()
        msg = f"{payment_id}|{subscription_id}".encode('utf-8')
        return hmac.new(secret.encode('utf-8'), msg, hashlib.sha256).hexdigest()

    @classmethod
    def compute_webhook_signature(cls, raw_body: bytes) -> str:
        """
        Utility for automated testing: computes valid webhook HMAC signature.
        """
        webhook_secret = cls.get_webhook_secret()
        return hmac.new(webhook_secret.encode('utf-8'), raw_body, hashlib.sha256).hexdigest()
