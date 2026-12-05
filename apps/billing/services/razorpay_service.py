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

        import razorpay
        bad_request_err = getattr(razorpay.errors, 'BadRequestError', Exception)
        gateway_err = getattr(razorpay.errors, 'GatewayError', Exception)
        server_err = getattr(razorpay.errors, 'ServerError', Exception)

        try:
            order = client.order.create(data=data)
            if not isinstance(order, dict) or not order.get("id"):
                raise RazorpayAPIError("Razorpay API returned an invalid order response.")
            return order
        except RazorpayAuthError:
            raise
        except bad_request_err as e:
            msg = str(e)
            lower_msg = msg.lower()
            if any(token in lower_msg for token in ("authentication", "unauthorized", "api_key", "invalid key", "key_id")):
                logger.error(f"Razorpay authentication failed during order creation: {msg}")
                raise RazorpayAuthError("Razorpay authentication failed. Verify RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET.")
            logger.error(f"Razorpay BadRequestError during order creation: {msg}")
            raise RazorpayAPIError("Razorpay rejected order creation request.")
        except (gateway_err, server_err, requests.exceptions.RequestException) as e:
            logger.error(f"Razorpay upstream API error during order creation: {e}")
            raise RazorpayAPIError("Razorpay payment gateway is temporarily unavailable. Please try again.")
        except RazorpayAPIError:
            raise
        except Exception as e:
            logger.error(f"Unexpected error creating Razorpay order: {e}", exc_info=True)
            raise RazorpayAPIError("Unexpected error communicating with Razorpay payment gateway.")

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
    def compute_webhook_signature(cls, raw_body: bytes) -> str:
        """
        Utility for automated testing: computes valid webhook HMAC signature.
        """
        webhook_secret = cls.get_webhook_secret()
        return hmac.new(webhook_secret.encode('utf-8'), raw_body, hashlib.sha256).hexdigest()
