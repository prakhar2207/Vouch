import json
import logging
from django.conf import settings
from .models import PushSubscription, Notification

logger = logging.getLogger(__name__)

class NotificationService:
    @staticmethod
    def send_notification(user, title, message, link=None):
        notification = Notification.objects.create(user=user, title=title, message=message, link=link)
        subs = PushSubscription.objects.filter(user=user)
        if not subs.exists():
            logger.info("Push delivery skipped: no subscription (notification_id=%s user_id=%s)", notification.id, user.pk)
            return

        try:
            from pywebpush import webpush, WebPushException
        except ImportError:
            logger.error("Push delivery unavailable: pywebpush is not installed (notification_id=%s)", notification.id)
            return

        vapid_private_key = getattr(settings, 'VAPID_PRIVATE_KEY', None)
        if not vapid_private_key:
            logger.error("Push delivery unavailable: VAPID_PRIVATE_KEY is not configured (notification_id=%s)", notification.id)
            return

        payload = json.dumps({'title': title, 'body': message, 'url': link})
        for sub in subs:
            try:
                webpush(
                    subscription_info={'endpoint': sub.endpoint, 'keys': {'p256dh': sub.p256dh, 'auth': sub.auth}},
                    data=payload,
                    vapid_private_key=vapid_private_key,
                    vapid_claims={'sub': getattr(settings, 'VAPID_SUBJECT', 'mailto:admin@vouchapp.in')}
                )
            except WebPushException as ex:
                if ex.response and getattr(ex.response, 'status_code', 500) in [404, 410]:
                    sub.delete()
                else:
                    logger.error("Push delivery failed (notification_id=%s subscription_id=%s status=%s)", notification.id, sub.pk, getattr(ex.response, 'status_code', None))
            except Exception as ex:
                logger.exception("Push delivery failed unexpectedly (notification_id=%s subscription_id=%s): %s", notification.id, sub.pk, ex)
