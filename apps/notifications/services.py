import logging
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone

from .models import Notification

logger = logging.getLogger(__name__)


class NotificationService:
    @staticmethod
    @transaction.atomic
    def send_notification(
        user, title, message, link=None, *, company=None, event_type="GENERAL", event_key="",
        severity="info", category="general", related_object_type="", related_object_id="", metadata=None,
    ):
        """Persist an in-app alert first, deduplicate by event identity, then queue optional push."""
        if event_key and company is None:
            raise ValueError("Deduplicated notifications require a company tenant.")
        if link is not None and (not isinstance(link, str) or not link.startswith("/") or link.startswith("//") or "\\" in link):
            link = "/dashboard"
        if severity not in dict(Notification.SEVERITY_CHOICES):
            severity = "info"
        fields = {
            "title": title, "message": message, "link": link, "company": company,
            "event_type": event_type, "event_key": event_key or "", "severity": severity,
            "category": category, "related_object_type": related_object_type,
            "related_object_id": str(related_object_id or ""), "metadata": metadata or {},
        }
        created = True
        if event_key:
            try:
                notification, created = Notification.objects.get_or_create(
                    user=user, company=company, event_key=event_key, defaults=fields,
                )
            except IntegrityError:
                # Concurrent identical producer calls converge on the database constraint.
                notification = Notification.objects.get(user=user, company=company, event_key=event_key)
                created = False
            if not created and not notification.resolved_at:
                metadata_value = {**(notification.metadata or {}), **fields["metadata"]}
                if notification.severity != fields["severity"]:
                    history = list(metadata_value.get("severity_history", []))
                    history.append({"from": notification.severity, "to": fields["severity"], "at": timezone.now().isoformat()})
                    metadata_value["severity_history"] = history
                for field in ("title", "message", "link", "severity", "category", "metadata"):
                    value = metadata_value if field == "metadata" else fields[field]
                    if getattr(notification, field) != value:
                        setattr(notification, field, value)
                notification.save(update_fields=["title", "message", "link", "severity", "category", "metadata"])
            logger.info("Notification %s (notification_id=%s user_id=%s company_id=%s event_type=%s)",
                        "created" if created else "deduplicated", notification.pk, user.pk, company.pk, event_type)
        else:
            notification = Notification.objects.create(user=user, **fields)
            logger.info("Notification created (notification_id=%s user_id=%s company_id=%s event_type=%s)",
                        notification.pk, user.pk, company.pk if company else None, event_type)

        if notification.push_status in ("pending", "retry_pending"):
            def enqueue():
                try:
                    from .tasks import deliver_notification_push_task
                    deliver_notification_push_task.delay(notification.pk)
                except Exception as exc:
                    Notification.objects.filter(pk=notification.pk).update(
                        push_status="retry_pending", push_error="Push worker enqueue failed",
                        next_push_attempt_at=timezone.now() + timedelta(minutes=1),
                    )
                    logger.exception("Notification push enqueue failed (notification_id=%s): %s", notification.pk, exc)
            transaction.on_commit(enqueue)
        return notification
