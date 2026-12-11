import json
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from unittest import skipUnless

from django.db import connection
from django.test import TestCase, TransactionTestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.companies.models import Company, UserCompany
from apps.protocol.crypto import ProtocolCrypto
from apps.protocol.models import AuthorizedDevice, EdiSession


def _canonical(payload):
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


class EdiHandshakeSecurityTests(TestCase):
    def setUp(self):
        self.company_a = Company.objects.create(name="Round Two Seller")
        self.company_b = Company.objects.create(name="Round Two Buyer")
        self.company_c = Company.objects.create(name="Round Two Outsider")
        self.user_a = User.objects.create_user(email="round2-a@test.invalid", password="Pass123!", role="OWNER")
        self.user_b = User.objects.create_user(email="round2-b@test.invalid", password="Pass123!", role="OWNER")
        self.user_c = User.objects.create_user(email="round2-c@test.invalid", password="Pass123!", role="OWNER")
        for user, company in ((self.user_a, self.company_a), (self.user_b, self.company_b), (self.user_c, self.company_c)):
            UserCompany.objects.create(user=user, company=company, role="OWNER")
        self.private_a, public_a = ProtocolCrypto.generate_keypair()
        self.private_b, public_b = ProtocolCrypto.generate_keypair()
        self.private_c, public_c = ProtocolCrypto.generate_keypair()
        self.device_a = self.device("dev-a", "rep-a", self.company_a, public_a)
        self.device_b = self.device("dev-b", "rep-b", self.company_b, public_b)
        self.device_c = self.device("dev-c", "rep-c", self.company_c, public_c)
        self.client_a = APIClient()
        self.client_a.force_authenticate(self.user_a)
        self.client_b = APIClient()
        self.client_b.force_authenticate(self.user_b)
        self.client_c = APIClient()
        self.client_c.force_authenticate(self.user_c)

    @staticmethod
    def device(device_id, replica_id, company, public_key):
        return AuthorizedDevice.objects.create(
            device_id=device_id, replica_id=replica_id, company=company,
            public_key_hex=public_key, key_id=f"key-{device_id}", status="ACTIVE",
        )

    def request_data(self, session_id, state, actor, private_key, nonce, **extra):
        now = int(timezone.now().timestamp())
        context = extra.pop("context_data", {})
        if state == "DISCOVER":
            payload = {
                "action": "CREATE", "session_id": session_id,
                "initiator_company_id": str(self.company_a.id), "initiator_replica_id": actor.replica_id,
                "responder_company_id": str(self.company_b.id), "responder_replica_id": self.device_b.replica_id,
                "transaction_id": "", "context_hash": __import__("hashlib").sha256(_canonical(context).encode()).hexdigest(),
            }
        else:
            current = EdiSession.objects.get(session_id=session_id).current_state
            payload = {
                "action": "TRANSITION", "session_id": session_id, "transaction_id": "",
                "current_state": current, "target_state": state,
                "actor_company_id": str(actor.company_id), "actor_replica_id": actor.replica_id,
                "context_hash": __import__("hashlib").sha256(_canonical(context).encode()).hexdigest(),
            }
        payload.update({"nonce": nonce, "signed_at": now})
        signature = ProtocolCrypto.sign(_canonical(payload), private_key)
        return {
            "session_id": session_id, "target_state": state, "actor_replica_id": actor.replica_id,
            "nonce": nonce, "signed_at": now, "signature": signature, "context_data": context, **extra,
        }

    def create_session(self, session_id=None):
        session_id = session_id or str(uuid.uuid4())
        response = self.client_a.post("/api/v1/protocol/handshake/", self.request_data(
            session_id, "DISCOVER", self.device_a, self.private_a, "nonce_create_00000001",
            responder_replica_id=self.device_b.replica_id,
            initiator_company_id=str(self.company_c.id),
        ), format="json")
        return session_id, response

    def test_session_identity_comes_from_registered_devices_and_legacy_sessions_fail_closed(self):
        session_id, response = self.create_session()
        self.assertEqual(response.status_code, 201, response.data)
        session = EdiSession.objects.get(session_id=session_id)
        self.assertEqual(session.initiator_company_id, self.company_a.id)
        self.assertEqual(session.responder_company_id, self.company_b.id)
        self.assertEqual(session.initiator_user_id, self.user_a.id)
        self.assertTrue(session.identity_verified)

        legacy = EdiSession.objects.create(session_id="LEGACY-UNBOUND", current_state="DISCOVER")
        data = self.request_data(legacy.session_id, "CAPABILITY_EXCHANGE", self.device_a, self.private_a, "nonce_legacy_000001")
        denied = self.client_a.post("/api/v1/protocol/handshake/", data, format="json")
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(denied.data["status"], "UNBOUND_SESSION")

    def test_identity_context_cannot_be_forged_and_unregistered_actor_is_rejected(self):
        bad = self.client_a.post("/api/v1/protocol/handshake/", {
            "session_id": str(uuid.uuid4()), "target_state": "DISCOVER", "actor_replica_id": "rep-a",
            "context_data": {"source_company_id": str(self.company_c.id)},
        }, format="json")
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(bad.data["status"], "IDENTITY_FIELDS_FORBIDDEN")
        forged = self.client_a.post("/api/v1/protocol/handshake/", {
            "session_id": str(uuid.uuid4()), "target_state": "DISCOVER", "actor_replica_id": "rep-c",
            "nonce": "nonce_invalid_000001", "signed_at": int(timezone.now().timestamp()), "signature": "0" * 128,
            "responder_replica_id": "rep-b", "context_data": {},
        }, format="json")
        self.assertEqual(forged.status_code, 403)

    def test_only_bound_responder_can_advance_and_nonce_replay_is_rejected(self):
        session_id, created = self.create_session()
        self.assertEqual(created.status_code, 201, created.data)
        data = self.request_data(session_id, "CAPABILITY_EXCHANGE", self.device_b, self.private_b, "nonce_transition_0001")
        accepted = self.client_b.post("/api/v1/protocol/handshake/", data, format="json")
        self.assertEqual(accepted.status_code, 200, accepted.data)
        self.assertEqual(EdiSession.objects.get(session_id=session_id).current_state, "CAPABILITY_EXCHANGE")
        replay = self.client_b.post("/api/v1/protocol/handshake/", data, format="json")
        self.assertEqual(replay.status_code, 409)

        outsider_data = self.request_data(session_id, "AUTHENTICATE", self.device_c, self.private_c, "nonce_outsider_00001")
        outsider = self.client_c.post("/api/v1/protocol/handshake/", outsider_data, format="json")
        self.assertEqual(outsider.status_code, 403)
        self.assertEqual(EdiSession.objects.get(session_id=session_id).current_state, "CAPABILITY_EXCHANGE")

    def test_unrelated_registered_device_cannot_reject_session(self):
        session_id, created = self.create_session()
        self.assertEqual(created.status_code, 201, created.data)
        data = self.request_data(session_id, "REJECTED", self.device_c, self.private_c, "nonce_outsider_reject_001")
        denied = self.client_c.post("/api/v1/protocol/handshake/", data, format="json")
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(EdiSession.objects.get(session_id=session_id).current_state, "DISCOVER")

        participant_data = self.request_data(session_id, "REJECTED", self.device_b, self.private_b, "nonce_participant_reject_01")
        accepted = self.client_b.post("/api/v1/protocol/handshake/", participant_data, format="json")
        self.assertEqual(accepted.status_code, 200, accepted.data)
        self.assertEqual(EdiSession.objects.get(session_id=session_id).current_state, "REJECTED")

    def test_membership_removal_and_expiry_block_later_transitions(self):
        session_id, created = self.create_session()
        self.assertEqual(created.status_code, 201)
        UserCompany.objects.filter(user=self.user_b, company=self.company_b).delete()
        request = self.request_data(session_id, "CAPABILITY_EXCHANGE", self.device_b, self.private_b, "nonce_removed_000001")
        response = self.client_b.post("/api/v1/protocol/handshake/", request, format="json")
        self.assertEqual(response.status_code, 403)

        UserCompany.objects.create(user=self.user_b, company=self.company_b, role="OWNER")
        session = EdiSession.objects.get(session_id=session_id)
        session.expires_at = timezone.now() - timedelta(seconds=1)
        session.save(update_fields=["expires_at"])
        request = self.request_data(session_id, "CAPABILITY_EXCHANGE", self.device_b, self.private_b, "nonce_expired_000001")
        response = self.client_b.post("/api/v1/protocol/handshake/", request, format="json")
        self.assertEqual(response.status_code, 409)
        self.assertEqual(EdiSession.objects.get(session_id=session_id).current_state, "EXPIRED")

    def test_unauthenticated_create_rejected(self):
        response = APIClient().post("/api/v1/protocol/handshake/", {"session_id": str(uuid.uuid4()), "target_state": "DISCOVER"}, format="json")
        self.assertEqual(response.status_code, 401)


@skipUnless(connection.vendor == "postgresql", "Row-lock concurrency coverage requires PostgreSQL")
class EdiHandshakePostgresConcurrencyTests(TransactionTestCase):
    reset_sequences = True

    def setUp(self):
        self.company_a = Company.objects.create(name="Concurrent Seller")
        self.company_b = Company.objects.create(name="Concurrent Buyer")
        self.user_a = User.objects.create_user(email="concurrent-a@test.invalid", password="Pass123!", role="OWNER")
        self.user_b = User.objects.create_user(email="concurrent-b@test.invalid", password="Pass123!", role="OWNER")
        UserCompany.objects.create(user=self.user_a, company=self.company_a, role="OWNER")
        UserCompany.objects.create(user=self.user_b, company=self.company_b, role="OWNER")
        self.private_a, public_a = ProtocolCrypto.generate_keypair()
        self.private_b, public_b = ProtocolCrypto.generate_keypair()
        self.device_a = AuthorizedDevice.objects.create(device_id="concurrent-dev-a", replica_id="concurrent-rep-a", company=self.company_a, public_key_hex=public_a, key_id="concurrent-key-a")
        self.device_b = AuthorizedDevice.objects.create(device_id="concurrent-dev-b", replica_id="concurrent-rep-b", company=self.company_b, public_key_hex=public_b, key_id="concurrent-key-b")
        self.session_id = str(uuid.uuid4())
        now = int(timezone.now().timestamp())
        context = {}
        action = {
            "action": "CREATE", "session_id": self.session_id,
            "initiator_company_id": str(self.company_a.id), "initiator_replica_id": self.device_a.replica_id,
            "responder_company_id": str(self.company_b.id), "responder_replica_id": self.device_b.replica_id,
            "transaction_id": "", "context_hash": __import__("hashlib").sha256(_canonical(context).encode()).hexdigest(),
        }
        nonce = "concurrent_create_nonce_01"
        signature = ProtocolCrypto.sign(_canonical({**action, "nonce": nonce, "signed_at": now}), self.private_a)
        client = APIClient(); client.force_authenticate(self.user_a)
        response = client.post("/api/v1/protocol/handshake/", {
            "session_id": self.session_id, "target_state": "DISCOVER", "actor_replica_id": self.device_a.replica_id,
            "responder_replica_id": self.device_b.replica_id, "nonce": nonce, "signed_at": now,
            "signature": signature, "context_data": context,
        }, format="json")
        self.assertEqual(response.status_code, 201, response.data)

    def test_two_concurrent_identical_transitions_only_advance_once(self):
        now = int(timezone.now().timestamp())
        context = {}
        action = {
            "action": "TRANSITION", "session_id": self.session_id, "transaction_id": "",
            "current_state": "DISCOVER", "target_state": "CAPABILITY_EXCHANGE",
            "actor_company_id": str(self.company_b.id), "actor_replica_id": self.device_b.replica_id,
            "context_hash": __import__("hashlib").sha256(_canonical(context).encode()).hexdigest(),
        }
        nonce = "concurrent_transition_nonce_01"
        signature = ProtocolCrypto.sign(_canonical({**action, "nonce": nonce, "signed_at": now}), self.private_b)
        body = {
            "session_id": self.session_id, "target_state": "CAPABILITY_EXCHANGE", "actor_replica_id": self.device_b.replica_id,
            "nonce": nonce, "signed_at": now, "signature": signature, "context_data": context,
        }
        def advance():
            client = APIClient(); client.force_authenticate(self.user_b)
            return client.post("/api/v1/protocol/handshake/", body, format="json").status_code
        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = sorted(pool.map(lambda _: advance(), range(2)))
        self.assertEqual(statuses, [200, 409])
        self.assertEqual(EdiSession.objects.get(session_id=self.session_id).current_state, "CAPABILITY_EXCHANGE")
