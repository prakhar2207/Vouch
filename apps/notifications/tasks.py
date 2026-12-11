import logging
import json
import base64
import binascii
from pathlib import Path
from celery import shared_task
from django.db import models
from django.utils import timezone

logger = logging.getLogger(__name__)


def _vapid_configuration_is_valid(private_value, public_value):
    """Fail closed unless the configured VAPID public key matches its P-256 private key."""
    try:
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

        private_text = str(private_value or "").strip()
        if not private_text:
            return False
        if private_text.startswith("-----BEGIN"):
            private_key = serialization.load_pem_private_key(private_text.encode(), password=None)
        elif len(private_text) == 64 and all(ch in "0123456789abcdefABCDEF" for ch in private_text):
            private_key = ec.derive_private_key(int(private_text, 16), ec.SECP256R1())
        else:
            candidate = Path(private_text)
            if candidate.is_file():
                private_key = serialization.load_pem_private_key(candidate.read_bytes(), password=None)
            else:
                raw = base64.urlsafe_b64decode(private_text + "=" * (-len(private_text) % 4))
                if len(raw) != 32:
                    return False
                private_key = ec.derive_private_key(int.from_bytes(raw, "big"), ec.SECP256R1())
        if not isinstance(private_key, ec.EllipticCurvePrivateKey) or not isinstance(private_key.curve, ec.SECP256R1):
            return False
        expected = private_key.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
        public_text = str(public_value or "").strip()
        if len(public_text) == 130 and all(ch in "0123456789abcdefABCDEF" for ch in public_text):
            configured = bytes.fromhex(public_text)
        else:
            configured = base64.urlsafe_b64decode(public_text + "=" * (-len(public_text) % 4))
        return len(configured) == 65 and configured == expected
    except (ValueError, TypeError, OSError, binascii.Error):
        return False


@shared_task(bind=True, acks_late=True, max_retries=4, default_retry_delay=30)
def deliver_notification_push_task(self, notification_id):
    """Deliver an already-persisted in-app notification to active browser subscriptions."""
    from datetime import timedelta
    from django.conf import settings
    from django.db import transaction as db_transaction
    from apps.notifications.models import Notification, NotificationPushDelivery, PushSubscription

    notification = Notification.objects.filter(pk=notification_id).first()
    if not notification:
        return {"status": "NOT_FOUND"}
    try:
        from pywebpush import webpush, WebPushException
    except ImportError:
        Notification.objects.filter(pk=notification.pk).update(push_status="failed", push_error="pywebpush dependency unavailable")
        logger.error("Push unavailable: pywebpush dependency missing (notification_id=%s)", notification.pk)
        return {"status": "FAILED", "reason": "DEPENDENCY_MISSING"}

    private_key = getattr(settings, "VAPID_PRIVATE_KEY", "")
    public_key = getattr(settings, "VAPID_PUBLIC_KEY", "")
    if not _vapid_configuration_is_valid(private_key, public_key):
        Notification.objects.filter(pk=notification.pk).update(push_status="failed", push_error="VAPID keys are not configured")
        logger.error("Push unavailable: VAPID key configuration is missing or inconsistent (notification_id=%s)", notification.pk)
        return {"status": "FAILED", "reason": "VAPID_NOT_CONFIGURED"}

    subs = list(PushSubscription.objects.filter(user=notification.user, is_active=True))
    if not subs:
        Notification.objects.filter(pk=notification.pk).update(push_status="skipped", push_error="No active push subscription")
        logger.info("Push skipped: no active subscription (notification_id=%s)", notification.pk)
        return {"status": "SKIPPED", "reason": "NO_SUBSCRIPTION"}

    now = timezone.now()
    for sub in subs:
        delivery, _ = NotificationPushDelivery.objects.get_or_create(notification=notification, subscription=sub)
        with db_transaction.atomic():
            delivery = NotificationPushDelivery.objects.select_for_update().get(pk=delivery.pk)
            if delivery.status in ("sent", "failed", "expired"):
                continue
            if delivery.status == "sending" and delivery.next_attempt_at and delivery.next_attempt_at > now:
                continue
            if delivery.status == "retry_pending" and delivery.next_attempt_at and delivery.next_attempt_at > now:
                continue
            delivery.status = "sending"
            delivery.attempts += 1
            delivery.next_attempt_at = now + timedelta(minutes=2)  # lease for worker crash recovery
            delivery.save(update_fields=["status", "attempts", "next_attempt_at"])

        payload = json.dumps({"title": notification.title, "body": notification.message, "url": notification.link or "/dashboard", "notification_id": str(notification.pk), "company_id": str(notification.company_id or "")})
        try:
            webpush(
                subscription_info={"endpoint": sub.endpoint, "keys": {"p256dh": sub.p256dh, "auth": sub.auth}},
                data=payload, vapid_private_key=private_key,
                vapid_claims={"sub": getattr(settings, "VAPID_SUBJECT", "mailto:admin@vouchapp.in")},
            )
            NotificationPushDelivery.objects.filter(pk=delivery.pk).update(status="sent", sent_at=timezone.now(), next_attempt_at=None, last_error="")
        except WebPushException as exc:
            code = getattr(getattr(exc, "response", None), "status_code", None)
            if code in (404, 410):
                PushSubscription.objects.filter(pk=sub.pk).update(is_active=False)
                NotificationPushDelivery.objects.filter(pk=delivery.pk).update(status="expired", next_attempt_at=None, last_error=f"Endpoint expired ({code})")
            elif code in (400, 401, 403):
                NotificationPushDelivery.objects.filter(pk=delivery.pk).update(status="failed", next_attempt_at=None, last_error=f"Permanent provider rejection ({code})")
            else:
                attempts = delivery.attempts
                if attempts >= 4:
                    NotificationPushDelivery.objects.filter(pk=delivery.pk).update(status="failed", next_attempt_at=None, last_error=f"Retry limit reached ({code or 'network'})")
                else:
                    due = timezone.now() + timedelta(seconds=min(30 * (2 ** (attempts - 1)), 300))
                    NotificationPushDelivery.objects.filter(pk=delivery.pk).update(status="retry_pending", next_attempt_at=due, last_error=f"Temporary push failure ({code or 'network'})")
            logger.warning("Push attempt failed (notification_id=%s subscription_id=%s status=%s)", notification.pk, sub.pk, code)
        except Exception:
            if delivery.attempts >= 4:
                NotificationPushDelivery.objects.filter(pk=delivery.pk).update(status="failed", next_attempt_at=None, last_error="Retry limit reached (unexpected provider error)")
            else:
                due = timezone.now() + timedelta(seconds=min(30 * (2 ** (delivery.attempts - 1)), 300))
                NotificationPushDelivery.objects.filter(pk=delivery.pk).update(status="retry_pending", next_attempt_at=due, last_error="Temporary push failure")
            logger.exception("Push attempt raised unexpected error (notification_id=%s subscription_id=%s)", notification.pk, sub.pk)

    deliveries = list(NotificationPushDelivery.objects.filter(notification=notification))
    waiting = [d.next_attempt_at for d in deliveries if d.status in ("retry_pending", "sending") and d.next_attempt_at]
    if waiting:
        next_attempt = min(waiting)
        Notification.objects.filter(pk=notification.pk).update(push_status="retry_pending", next_push_attempt_at=next_attempt, push_attempts=sum(d.attempts for d in deliveries))
        deliver_notification_push_task.apply_async(args=[notification.pk], countdown=max(1, (next_attempt - timezone.now()).total_seconds()))
        return {"status": "RETRY_PENDING", "notification_id": str(notification.pk)}
    if any(d.status == "sent" for d in deliveries):
        aggregate = "sent"
    elif all(d.status in ("failed", "expired") for d in deliveries):
        aggregate = "failed"
    else:
        aggregate = "skipped"
    Notification.objects.filter(pk=notification.pk).update(push_status=aggregate, next_push_attempt_at=None, push_attempts=sum(d.attempts for d in deliveries))
    return {"status": aggregate.upper(), "notification_id": str(notification.pk)}


@shared_task(acks_late=True, ignore_result=True)
def retry_pending_notification_push_task():
    from datetime import timedelta
    from apps.notifications.models import Notification, NotificationPushDelivery

    now = timezone.now()
    # Recover a worker that died while a delivery lease was active.
    NotificationPushDelivery.objects.filter(status="sending", next_attempt_at__lte=now, attempts__lt=4).update(status="retry_pending")
    NotificationPushDelivery.objects.filter(status="sending", next_attempt_at__lte=now, attempts__gte=4).update(
        status="failed", next_attempt_at=None, last_error="Retry limit reached after worker lease expired"
    )
    due_ids = list(Notification.objects.filter(push_status="retry_pending", next_push_attempt_at__lte=now).values_list("id", flat=True)[:100])
    for notification_id in due_ids:
        deliver_notification_push_task.delay(notification_id)
    return len(due_ids)


@shared_task(bind=True, acks_late=True, max_retries=3, default_retry_delay=60)
def process_outbox_event_task(self, event_id: str):
    """
    Celery background worker task for asynchronous outbox event processing.
    Ensures that high-volume voucher postings are never blocked by PDF generation or email delivery.
    """
    from apps.notifications.outbox_service import OutboxService

    try:
        success = OutboxService.process_outbox_event(event_id)
        if not success:
            logger.warning(f"[Celery] Outbox processing reported failure for event {event_id}")
        return {"success": success, "event_id": event_id}
    except Exception as exc:
        logger.exception(f"[Celery] Unhandled exception processing outbox event {event_id}: {exc}")
        raise self.retry(exc=exc)


@shared_task(acks_late=True, ignore_result=True)
def retry_pending_outbox_events_task():
    """
    Periodic maintenance task to sweep and retry pending, retry-eligible, and abandoned outbox events.
    Worker Crash Recovery: Detects PROCESSING events with expired leases and safely resets them to RETRY_PENDING.
    """
    from datetime import timedelta
    from django.db import transaction
    from apps.notifications.models import TransactionalOutboxEvent
    from apps.notifications.outbox_service import OutboxService

    now = timezone.now()

    from apps.notifications.models import EmailDeliveryLog

    # 1. Crash recovery: Detect abandoned PROCESSING events whose leases have expired
    abandoned_events = TransactionalOutboxEvent.objects.filter(
        status='PROCESSING',
        lease_expires_at__lte=now
    )[:50]

    recovered = 0
    for ev in abandoned_events:
        with transaction.atomic():
            locked = (
                TransactionalOutboxEvent.objects
                .select_for_update()
                .filter(id=ev.id, status='PROCESSING', lease_expires_at__lte=now)
                .first()
            )
            if locked:
                email_log = locked.email_delivery_log
                if not email_log and locked.idempotency_key:
                    email_log = EmailDeliveryLog.objects.filter(idempotency_key=locked.idempotency_key).first()

                if email_log and email_log.status in ('SENT', 'DELIVERY_ACCEPTED'):
                    # Prior worker actually delivered the email before dying! Advance outbox to PROCESSED
                    locked.status = 'PROCESSED'
                    locked.processed_at = now
                    locked.claim_token = None
                    locked.lease_expires_at = None
                    locked.save(update_fields=['status', 'processed_at', 'claim_token', 'lease_expires_at'])
                    recovered += 1
                elif email_log and email_log.status == 'DELIVERY_UNKNOWN':
                    locked.status = 'DELIVERY_UNKNOWN'
                    locked.claim_token = None
                    locked.lease_expires_at = None
                    locked.error_log = "Associated email delivery is in DELIVERY_UNKNOWN status; automated retry suspended pending reconciliation."
                    locked.save(update_fields=['status', 'claim_token', 'lease_expires_at', 'error_log'])
                    recovered += 1
                else:
                    locked.retry_count += 1
                    locked.claim_token = None
                    locked.lease_expires_at = None
                    if locked.retry_count >= locked.max_retries:
                        locked.status = 'DEAD_LETTER'
                        locked.error_log = "Processing lease expired and maximum retries exceeded (suspected worker crash)."
                    else:
                        locked.status = 'RETRY_PENDING'
                        locked.next_retry_at = now + timedelta(seconds=15)
                    locked.save(update_fields=['status', 'retry_count', 'claim_token', 'lease_expires_at', 'error_log', 'next_retry_at'])
                    recovered += 1

    if recovered > 0:
        logger.warning(f"Recovered {recovered} abandoned outbox event(s) with expired leases.")

    # 2. Concurrency-Safe FIFO Dispatch for eligible PENDING and RETRY_PENDING events (skip_locked prevents competing sweepers from double-queueing)
    eligible_ids = []
    with transaction.atomic():
        eligible_qs = (
            TransactionalOutboxEvent.objects
            .select_for_update(skip_locked=True)
            .filter(status__in=['PENDING', 'RETRY_PENDING'])
            .filter(models.Q(next_retry_at__isnull=True) | models.Q(next_retry_at__lte=now))
            .order_by('created_at', 'id')[:100]
        )
        eligible_ids = list(eligible_qs.values_list('id', flat=True))
        if eligible_ids:
            TransactionalOutboxEvent.objects.filter(id__in=eligible_ids).update(
                next_retry_at=now + timedelta(seconds=60)
            )

    count = 0
    for event_id in eligible_ids:
        OutboxService.dispatch_outbox_event_async(event_id)
        count += 1

    logger.info(f"Triggered async dispatch for {count} outbox events (recovered {recovered} abandoned).")
    return count
