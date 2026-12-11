import hashlib
import json
import logging
import re
import uuid
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .crypto import ProtocolCrypto
from .handshake import EdiState, EdiStateMachine
from .models import AuthorizedDevice, EdiSession, ProtocolConsumedNonce

logger = logging.getLogger(__name__)

_ALLOWED_ACTORS = {
    "CAPABILITY_EXCHANGE": "responder", "AUTHENTICATE": "initiator",
    "PROPOSE": "initiator", "RECEIVE": "responder", "VALIDATE": "responder",
    "PREPARE": "initiator", "READY": "responder", "ACCEPT": "responder",
    "COMMIT": "initiator", "COMMITTED": "responder", "REJECTED": "either",
}
_IDENTITY_KEYS = ("company", "replica", "device", "identity", "initiator", "responder", "user_id")


def _canonical(payload):
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _proof(request, device, payload):
    nonce = str(request.data.get("nonce") or "")
    signature = str(request.data.get("signature") or "")
    try:
        signed_at = int(request.data.get("signed_at"))
    except (TypeError, ValueError):
        return None, "signed_at must be a Unix timestamp"
    now = int(timezone.now().timestamp())
    if not re.fullmatch(r"[A-Za-z0-9_-]{16,128}", nonce) or abs(now - signed_at) > 300:
        return None, "nonce or timestamp is invalid or expired"
    signed_payload = {**payload, "nonce": nonce, "signed_at": signed_at}
    if not ProtocolCrypto.verify(_canonical(signed_payload), signature, device.public_key_hex):
        return None, "device signature verification failed"
    nonce_key = hashlib.sha256(f"edi:{device.pk}:{nonce}".encode()).hexdigest()
    return {"nonce": nonce, "nonce_key": nonce_key, "signed_at": signed_at}, None


def _context_hash(context):
    return hashlib.sha256(_canonical(context).encode()).hexdigest()


def _notify_company(company, event_type, event_key, title, message, severity="warning"):
    from apps.notifications.services import NotificationService
    recipients = company.users.filter(role__in=["OWNER", "ADMIN", "CA"], user__is_active=True).select_related("user")
    for membership in recipients:
        NotificationService.send_notification(
            user=membership.user, company=company, event_type=event_type, event_key=event_key,
            title=title, message=message, link="/network/inbox", severity=severity,
            category="edi", related_object_type="EdiSession", related_object_id=event_key.split(":")[1],
        )


class ProtocolHandshakeAPIView(APIView):
    """Every session and transition is bound to current membership and registered device proof."""
    permission_classes = [IsAuthenticated]

    def post(self, request, *args, **kwargs):
        data = request.data
        session_id = str(data.get("session_id") or "")
        replica_id = str(data.get("actor_replica_id") or "")
        context = data.get("context_data", {})
        if not session_id or not replica_id or not isinstance(context, dict):
            return Response({"error": "session_id, actor_replica_id and object context_data are required", "status": "INVALID_PAYLOAD"}, status=400)
        if any(any(key in str(k).lower() for key in _IDENTITY_KEYS) for k in context):
            return Response({"error": "Identity fields are server-managed", "status": "IDENTITY_FIELDS_FORBIDDEN"}, status=400)
        try:
            target = EdiState[str(data.get("target_state") or "").strip().upper()]
        except KeyError:
            return Response({"error": "Invalid target_state", "status": "INVALID_STATE"}, status=400)
        if not all(key in data for key in ("nonce", "signature", "signed_at")):
            return Response({"error": "A signed nonce proof is required", "status": "SIGNATURE_REQUIRED"}, status=400)

        actor = AuthorizedDevice.objects.filter(replica_id=replica_id, status="ACTIVE", company__is_active=True).select_related("company").first()
        if not actor or not request.user.companies.filter(company_id=actor.company_id, company__is_active=True, role__in=["OWNER", "ADMIN", "CA", "EMPLOYEE"]).exists():
            return Response({"error": "Actor must be an active registered device of a company the user currently belongs to", "status": "ACCESS_DENIED"}, status=403)

        if not EdiSession.objects.filter(session_id=session_id).exists():
            return self._create(request, session_id, target, actor, context)
        return self._transition(request, session_id, target, actor, context)

    def _create(self, request, session_id, target, actor, context):
        try:
            parsed_id = uuid.UUID(session_id)
        except (ValueError, TypeError, AttributeError):
            return Response({"error": "New session_id must be a UUIDv4", "status": "INVALID_SESSION_ID"}, status=400)
        if parsed_id.version != 4 or str(parsed_id) != session_id.lower() or target != EdiState.DISCOVER:
            return Response({"error": "New sessions require canonical UUIDv4 and initial DISCOVER state", "status": "INVALID_SESSION_ID"}, status=400)
        responder_replica = str(request.data.get("responder_replica_id") or "")
        responder = AuthorizedDevice.objects.filter(replica_id=responder_replica, status="ACTIVE", company__is_active=True).select_related("company").first()
        if not responder or responder.company_id == actor.company_id:
            return Response({"error": "An active registered counterparty device from another company is required", "status": "COUNTERPARTY_NOT_REGISTERED"}, status=400)
        try:
            timeout = min(max(int(request.data.get("timeout_seconds", 300)), 30), 1800)
        except (TypeError, ValueError):
            return Response({"error": "timeout_seconds must be an integer", "status": "INVALID_PAYLOAD"}, status=400)
        tx_id = str(request.data.get("transaction_id") or "")
        payload = {
            "action": "CREATE", "session_id": session_id,
            "initiator_company_id": str(actor.company_id), "initiator_replica_id": actor.replica_id,
            "responder_company_id": str(responder.company_id), "responder_replica_id": responder.replica_id,
            "transaction_id": tx_id, "context_hash": _context_hash(context),
        }
        proof, err = _proof(request, actor, payload)
        if err:
            return Response({"error": err, "status": "SIGNATURE_INVALID"}, status=403)
        now = timezone.now()
        try:
            with transaction.atomic():
                ProtocolConsumedNonce.objects.create(nonce_key=proof["nonce_key"], issuer_id=actor.replica_id, nonce=proof["nonce"], expires_at=proof["signed_at"] + 300)
                session = EdiSession.objects.create(
                    session_id=session_id, current_state="DISCOVER", transaction_id=tx_id or None,
                    initiator_replica_id=actor.replica_id, responder_replica_id=responder.replica_id,
                    initiator_company=actor.company, initiator_user=request.user, initiator_device=actor,
                    responder_company=responder.company, responder_device=responder, identity_verified=True,
                    timeout_seconds=timeout, expires_at=now + timedelta(seconds=timeout), context_data=context,
                    transition_history=[{"state": "DISCOVER", "timestamp": now.isoformat(), "actor_company_id": str(actor.company_id), "actor_user_id": str(request.user.pk), "actor_replica_id": actor.replica_id, "signature_verified": True}],
                )
        except IntegrityError:
            return Response({"error": "Session ID or nonce already used", "status": "REPLAY_OR_CONFLICT"}, status=409)
        return Response({"session_id": session.session_id, "current_state": session.current_state, "history": session.transition_history}, status=201)

    def _transition(self, request, session_id, target, actor, context):
        try:
            with transaction.atomic():
                session = EdiSession.objects.select_for_update().select_related("initiator_device", "responder_device").filter(session_id=session_id).first()
                if not session:
                    return Response({"error": "Session not found", "status": "SESSION_NOT_FOUND"}, status=404)
                if not session.identity_verified or not all((session.initiator_company_id, session.responder_company_id, session.initiator_device_id, session.responder_device_id)):
                    return Response({"error": "Session has no trusted identity binding", "status": "UNBOUND_SESSION"}, status=403)
                if not session.initiator_company.is_active or not session.responder_company.is_active:
                    return Response({"error": "A participant company is inactive", "status": "PARTICIPANT_INACTIVE"}, status=403)
                if not session.expires_at or timezone.now() >= session.expires_at:
                    if session.current_state not in {EdiState.COMMITTED.name, EdiState.REJECTED.name, EdiState.EXPIRED.name}:
                        session.current_state = EdiState.EXPIRED.name
                        session.transition_history = list(session.transition_history or []) + [{"state": "EXPIRED", "timestamp": timezone.now().isoformat(), "actor": "SERVER", "reason": "timeout"}]
                        session.save(update_fields=["current_state", "transition_history", "updated_at"])
                        _notify_company(session.initiator_company, "EDI_SESSION_EXPIRED", f"edi-expired:{session.pk}:initiator", "EDI session expired", "An EDI session expired before completion.")
                        _notify_company(session.responder_company, "EDI_SESSION_EXPIRED", f"edi-expired:{session.pk}:responder", "EDI session expired", "An EDI session expired before completion.")
                    return Response({"error": "EDI session expired", "status": "SESSION_EXPIRED"}, status=409)
                if session.initiator_device.status != "ACTIVE" or session.responder_device.status != "ACTIVE":
                    return Response({"error": "A participant device is no longer active", "status": "DEVICE_REVOKED"}, status=403)
                side = "initiator" if actor.pk == session.initiator_device_id else "responder" if actor.pk == session.responder_device_id else None
                allowed_side = _ALLOWED_ACTORS.get(target.name)
                if (allowed_side == "either" and side is None) or (allowed_side not in (side, "either")):
                    return Response({"error": "Device is not authorized for this transition", "status": "ACCESS_DENIED"}, status=403)
                if not request.user.companies.filter(company_id=actor.company_id, company__is_active=True, role__in=["OWNER", "ADMIN", "CA", "EMPLOYEE"]).exists():
                    return Response({"error": "Current company membership is required", "status": "ACCESS_DENIED"}, status=403)
                try:
                    current = EdiState[session.current_state]
                except KeyError:
                    return Response({"error": "Persisted session state is invalid", "status": "INVALID_STATE"}, status=409)
                if target not in EdiStateMachine.VALID_TRANSITIONS.get(current, []):
                    return Response({"error": f"Cannot transition from {current.name} to {target.name}", "status": "ILLEGAL_STATE_TRANSITION"}, status=409)
                payload = {
                    "action": "TRANSITION", "session_id": session.session_id,
                    "transaction_id": session.transaction_id or "", "current_state": current.name,
                    "target_state": target.name, "actor_company_id": str(actor.company_id),
                    "actor_replica_id": actor.replica_id, "context_hash": _context_hash(context),
                }
                proof, err = _proof(request, actor, payload)
                if err:
                    _notify_company(actor.company, "EDI_SIGNATURE_FAILURE", f"edi-signature-failure:{session.pk}:{actor.company_id}", "EDI signature verification failed", "A device signature for an EDI session failed verification.", "critical")
                    logger.warning("EDI signature verification failure (session_id=%s actor_device_id=%s user_id=%s)", session.pk, actor.pk, request.user.pk)
                    return Response({"error": err, "status": "SIGNATURE_INVALID"}, status=403)
                ProtocolConsumedNonce.objects.create(nonce_key=proof["nonce_key"], issuer_id=actor.replica_id, nonce=proof["nonce"], expires_at=proof["signed_at"] + 300)
                now = timezone.now()
                session.current_state = target.name
                session.transition_history = list(session.transition_history or []) + [{
                    "state": target.name, "timestamp": now.isoformat(), "actor_company_id": str(actor.company_id),
                    "actor_user_id": str(request.user.pk), "actor_replica_id": actor.replica_id,
                    "nonce_hash": proof["nonce_key"], "signature_verified": True, "context": context,
                }]
                session.save(update_fields=["current_state", "transition_history", "updated_at"])
                if target == EdiState.COMMITTED:
                    _notify_company(session.initiator_company, "EDI_SESSION_LOCAL_COMMITTED", f"edi-local-commit:{session.pk}:initiator", "EDI session reached local COMMITTED state", "The local protocol state reached COMMITTED. This does not confirm external delivery or acknowledgement.", "info")
                    _notify_company(session.responder_company, "EDI_SESSION_LOCAL_COMMITTED", f"edi-local-commit:{session.pk}:responder", "EDI session reached local COMMITTED state", "The local protocol state reached COMMITTED. This does not confirm external delivery or acknowledgement.", "info")
        except IntegrityError:
            return Response({"error": "Signed nonce already consumed", "status": "REPLAY_DETECTED"}, status=409)
        except Exception:
            logger.exception("EDI transition persistence failure (session_id=%s)", session_id)
            return Response({"error": "EDI transition was not durably recorded", "status": "PERSISTENCE_FAILED"}, status=500)
        return Response({"session_id": session.session_id, "current_state": session.current_state, "history": session.transition_history}, status=200)
