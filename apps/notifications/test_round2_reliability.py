import sys
import types
import base64
from unittest.mock import Mock, patch

from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.companies.models import Company, UserCompany
from apps.notifications.models import Notification, NotificationPushDelivery, PushSubscription
from apps.notifications.services import NotificationService
from apps.notifications.tasks import deliver_notification_push_task
from django.db import IntegrityError, transaction


def valid_vapid_pair():
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives import serialization
    private = ec.generate_private_key(ec.SECP256R1())
    private_pem = private.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    public_raw = private.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    public = base64.urlsafe_b64encode(public_raw).decode().rstrip("=")
    return private_pem, public


class TenantNotificationReliabilityTests(TestCase):
    def setUp(self):
        self.company_a = Company.objects.create(name="Notification Tenant A")
        self.company_b = Company.objects.create(name="Notification Tenant B")
        self.user_a = User.objects.create_user(email="notif-a@test.invalid", password="Pass123!", role="OWNER")
        self.user_b = User.objects.create_user(email="notif-b@test.invalid", password="Pass123!", role="OWNER")
        UserCompany.objects.create(user=self.user_a, company=self.company_a, role="OWNER")
        UserCompany.objects.create(user=self.user_b, company=self.company_b, role="OWNER")
        self.client_a = APIClient(); self.client_a.force_authenticate(self.user_a)
        self.client_b = APIClient(); self.client_b.force_authenticate(self.user_b)

    def test_event_keys_require_company_and_are_tenant_scoped(self):
        with self.assertRaises(ValueError):
            NotificationService.send_notification(
                user=self.user_a, title="test", message="test", event_key="global-event"
            )
        first = NotificationService.send_notification(
            user=self.user_a, company=self.company_a, title="test", message="test", event_key="shared-key"
        )
        second = NotificationService.send_notification(
            user=self.user_a, company=self.company_b, title="test", message="test", event_key="shared-key"
        )
        self.assertNotEqual(first.pk, second.pk)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Notification.objects.create(user=self.user_a, company=None, event_key="direct-null-key", title="x", message="x")

    @patch("apps.notifications.tasks.deliver_notification_push_task.delay")
    def test_persistent_event_is_company_scoped_and_deduplicated(self, enqueue):
        first = NotificationService.send_notification(
            user=self.user_a, company=self.company_a, event_type="BOOKS_HEALTH_FINDING",
            event_key="finding:abc:critical", title="Critical Books Health alert", message="Review the books.",
            severity="warning", category="accounting", related_object_type="AccountingFinding",
            related_object_id="abc", link="/health?finding=abc",
        )
        same_event = NotificationService.send_notification(
            user=self.user_a, company=self.company_a, event_type="BOOKS_HEALTH_FINDING",
            event_key="finding:abc:critical", title="Critical Books Health alert", message="Review the books.",
            severity="critical", category="accounting", related_object_type="AccountingFinding",
            related_object_id="abc", link="/health?finding=abc",
        )
        self.assertEqual(first.pk, same_event.pk)
        same_event.refresh_from_db()
        self.assertEqual(same_event.severity, "critical")
        self.assertEqual(same_event.metadata["severity_history"][-1]["to"], "critical")
        self.assertEqual(Notification.objects.filter(user=self.user_a, company=self.company_a).count(), 1)

        response = self.client_a.get("/api/v1/notifications/", HTTP_X_COMPANY_ID=str(self.company_a.pk))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["unread_count"], 1)
        self.assertEqual(response.data["results"][0]["severity"], "critical")
        self.assertEqual(response.data["results"][0]["company_id"], str(self.company_a.pk))

        # Guessed IDs and a forged tenant header never cross the recipient/membership boundary.
        cross_company = self.client_a.get("/api/v1/notifications/", HTTP_X_COMPANY_ID=str(self.company_b.pk))
        self.assertEqual(cross_company.status_code, 403)
        guessed = self.client_b.post(f"/api/v1/notifications/{first.pk}/mark-read/", {}, HTTP_X_COMPANY_ID=str(self.company_b.pk))
        self.assertEqual(guessed.status_code, 404)
        first.refresh_from_db()
        self.assertFalse(first.is_read)

    @patch("apps.notifications.tasks.deliver_notification_push_task.delay")
    def test_read_and_dismiss_only_change_presentation_state(self, enqueue):
        notification = NotificationService.send_notification(
            user=self.user_a, company=self.company_a, event_type="BOOKS_HEALTH_FINDING",
            event_key="finding:def:warning", title="Warning", message="Review it.", severity="warning",
            category="accounting", related_object_type="AccountingFinding", related_object_id="def",
        )
        response = self.client_a.post(f"/api/v1/notifications/{notification.pk}/mark-read/", {}, HTTP_X_COMPANY_ID=str(self.company_a.pk))
        self.assertEqual(response.status_code, 200)
        notification.refresh_from_db()
        self.assertTrue(notification.is_read)
        self.assertIsNone(notification.resolved_at)
        response = self.client_a.post(f"/api/v1/notifications/{notification.pk}/dismiss/", {}, HTTP_X_COMPANY_ID=str(self.company_a.pk))
        self.assertEqual(response.status_code, 200)
        notification.refresh_from_db()
        self.assertIsNotNone(notification.dismissed_at)
        self.assertIsNone(notification.resolved_at)
        response = self.client_a.post(f"/api/v1/notifications/{notification.pk}/resolve/", {}, HTTP_X_COMPANY_ID=str(self.company_a.pk))
        self.assertEqual(response.status_code, 403)
        notification.refresh_from_db()
        self.assertIsNone(notification.resolved_at)

    def test_push_success_and_permanent_expiry_keep_in_app_record(self):
        notification = Notification.objects.create(
            user=self.user_a, company=self.company_a, event_type="TEST", event_key="push-success",
            title="Persistent first", message="The record survives push outcomes.",
        )
        subscription = PushSubscription.objects.create(
            user=self.user_a, endpoint="https://push.example.invalid/endpoint", p256dh="P" * 64, auth="A" * 24,
        )
        fake_module = types.SimpleNamespace(webpush=Mock(), WebPushException=type("WebPushException", (Exception,), {}))
        private, public = valid_vapid_pair()
        with override_settings(VAPID_PRIVATE_KEY=private, VAPID_PUBLIC_KEY=public):
            with patch.dict(sys.modules, {"pywebpush": fake_module}):
                result = deliver_notification_push_task.run(notification.pk)
        self.assertEqual(result["status"], "SENT")
        delivery = NotificationPushDelivery.objects.get(notification=notification, subscription=subscription)
        self.assertEqual(delivery.status, "sent")
        notification.refresh_from_db()
        self.assertEqual(notification.push_status, "sent")

    def test_missing_vapid_marks_push_unavailable_without_losing_in_app_record(self):
        notification = Notification.objects.create(user=self.user_a, company=self.company_a, title="Still in app", message="Persisted")
        PushSubscription.objects.create(user=self.user_a, endpoint="https://push.example.invalid/endpoint", p256dh="P" * 64, auth="A" * 24)
        with override_settings(VAPID_PRIVATE_KEY="", VAPID_PUBLIC_KEY=""):
            result = deliver_notification_push_task.run(notification.pk)
        self.assertEqual(result["status"], "FAILED")
        notification.refresh_from_db()
        self.assertEqual(notification.push_status, "failed")
        self.assertTrue(Notification.objects.filter(pk=notification.pk, message="Persisted").exists())

    def test_subscription_validation_and_owner_cleanup(self):
        bad = self.client_a.post("/api/v1/notifications/subscribe/", {
            "endpoint": "http://push.example.invalid/endpoint", "keys": {"p256dh": "P" * 64, "auth": "A" * 24},
        }, format="json")
        self.assertEqual(bad.status_code, 400)
        good = self.client_a.post("/api/v1/notifications/subscribe/", {
            "endpoint": "https://push.example.invalid/endpoint", "keys": {"p256dh": "P" * 64, "auth": "A" * 24},
        }, format="json")
        self.assertEqual(good.status_code, 200)
        self.assertTrue(PushSubscription.objects.get(user=self.user_a).is_active)
        removed = self.client_a.delete("/api/v1/notifications/subscribe/", {"endpoint": "https://push.example.invalid/endpoint"}, format="json")
        self.assertEqual(removed.status_code, 200)
        self.assertFalse(PushSubscription.objects.get(user=self.user_a).is_active)

    def test_vapid_public_and_private_keys_must_match(self):
        from apps.notifications.tasks import _vapid_configuration_is_valid
        private, public = valid_vapid_pair()
        other_private, _ = valid_vapid_pair()
        self.assertTrue(_vapid_configuration_is_valid(private, public))
        self.assertFalse(_vapid_configuration_is_valid(other_private, public))

    def test_temporary_push_failure_is_scheduled_for_bounded_retry(self):
        notification = Notification.objects.create(user=self.user_a, company=self.company_a, title="Retry", message="Temporary failure")
        subscription = PushSubscription.objects.create(user=self.user_a, endpoint="https://push.example.invalid/retry", p256dh="P" * 64, auth="A" * 24)
        class TemporaryFailure(Exception):
            response = types.SimpleNamespace(status_code=503)
        fake_module = types.SimpleNamespace(webpush=Mock(side_effect=TemporaryFailure()), WebPushException=TemporaryFailure)
        private, public = valid_vapid_pair()
        with override_settings(VAPID_PRIVATE_KEY=private, VAPID_PUBLIC_KEY=public):
            with patch.dict(sys.modules, {"pywebpush": fake_module}), patch.object(deliver_notification_push_task, "apply_async") as retry:
                result = deliver_notification_push_task.run(notification.pk)
        self.assertEqual(result["status"], "RETRY_PENDING")
        retry.assert_called_once()
        delivery = NotificationPushDelivery.objects.get(notification=notification, subscription=subscription)
        self.assertEqual(delivery.status, "retry_pending")
        self.assertEqual(delivery.attempts, 1)

    def test_expired_push_endpoint_is_deactivated_and_record_remains(self):
        notification = Notification.objects.create(user=self.user_a, company=self.company_a, title="Expired", message="Still in app")
        subscription = PushSubscription.objects.create(user=self.user_a, endpoint="https://push.example.invalid/expired", p256dh="P" * 64, auth="A" * 24)
        class ExpiredEndpoint(Exception):
            response = types.SimpleNamespace(status_code=410)
        fake_module = types.SimpleNamespace(webpush=Mock(side_effect=ExpiredEndpoint()), WebPushException=ExpiredEndpoint)
        private, public = valid_vapid_pair()
        with override_settings(VAPID_PRIVATE_KEY=private, VAPID_PUBLIC_KEY=public):
            with patch.dict(sys.modules, {"pywebpush": fake_module}):
                result = deliver_notification_push_task.run(notification.pk)
        self.assertEqual(result["status"], "FAILED")
        subscription.refresh_from_db()
        self.assertFalse(subscription.is_active)
        self.assertTrue(Notification.objects.filter(pk=notification.pk, message="Still in app").exists())
