import json
import base64
import time
import os
from dataclasses import dataclass
from typing import Dict, Any, Optional

from .crypto import ProtocolCrypto, ProtocolSigner, Ed25519Signer
from .handshake import EdiStateMachine, EdiState

class SecurityViolation(Exception):
    pass

@dataclass
class QRBootstrapPayload:
    """Ephemeral Data strictly used to initialize an EDI session."""
    protocol_version: str
    transaction_id: str
    session_id: str
    nonce: str
    issuer_id: str
    transaction_digest: str
    expires_at: int
    signature: Optional[str] = None

    def serialize_for_signature(self) -> str:
        """Concatenates fields deterministically for signing."""
        return f"{self.protocol_version}|{self.transaction_id}|{self.session_id}|{self.nonce}|{self.issuer_id}|{self.transaction_digest}|{self.expires_at}"

    def encode_to_qr_string(self) -> str:
        """Minifies into a compact base64url string for the physical QR matrix."""
        payload = {
            "v": self.protocol_version,
            "tx": self.transaction_id,
            "sid": self.session_id,
            "n": self.nonce,
            "iss": self.issuer_id,
            "dig": self.transaction_digest,
            "exp": self.expires_at,
            "sig": self.signature
        }
        json_str = json.dumps(payload, separators=(',', ':'))
        return base64.urlsafe_b64encode(json_str.encode('utf-8')).decode('utf-8').rstrip('=')

    @classmethod
    def decode_from_qr_string(cls, qr_string: str) -> 'QRBootstrapPayload':
        """Decodes the scanned QR matrix back into the payload object."""
        padding = '=' * (4 - len(qr_string) % 4)
        json_str = base64.urlsafe_b64decode(qr_string + padding).decode('utf-8')
        data = json.loads(json_str)
        return cls(
            protocol_version=data['v'],
            transaction_id=data['tx'],
            session_id=data['sid'],
            nonce=data['n'],
            issuer_id=data['iss'],
            transaction_digest=data['dig'],
            expires_at=data['exp'],
            signature=data.get('sig')
        )

class QRSessionManager:
    """
    Validates scanned QR codes and bootstraps them directly into 
    the Phase 8 EDI Distributed State Machine.
    Uses atomic cache-backed nonce tracking (Redis/DB) with in-memory fallback.
    """
    def __init__(self, signer: Optional[ProtocolSigner] = None, public_keys: Optional[Dict[str, str]] = None):
        self.signer = signer or Ed25519Signer()
        self.public_keys = public_keys or {}
        self.used_nonces = set()

    def initiate_session_from_scan(self, qr_string: str, current_timestamp: int) -> EdiStateMachine:
        # 1. Decode
        payload = QRBootstrapPayload.decode_from_qr_string(qr_string)
        
        # 2. Expiry Check (e.g., QRs expire 5 minutes after rendering)
        if current_timestamp > payload.expires_at:
            raise SecurityViolation("QR Code has expired. Please refresh the sender's screen.")

        # 3. Signature Verification (Mandatory BEFORE nonce consumption to defeat Nonce Starvation DoS)
        if not payload.signature:
            raise SecurityViolation("QR lacks cryptographic signature.")
            
        public_key = self.public_keys.get(payload.issuer_id, f"PUB_{payload.issuer_id}")
        is_valid = self.signer.verify(
            payload_hash=payload.serialize_for_signature(),
            signature=payload.signature,
            public_key=public_key
        )
        if not is_valid:
            raise SecurityViolation("Cryptographic signature validation failed.")
            
        # 4. Nonce Check (Cross-Instance Multi-Node Replay Attack Prevention)
        nonce_consumed = False
        nonce_key = f"qr_nonce:{payload.issuer_id}:{payload.nonce}"
        timeout = max(60, payload.expires_at - current_timestamp)

        # Tier 1: Shared atomic cache (Redis)
        try:
            from django.core.cache import cache
            # cache.add is atomic in Redis: returns True only if key did NOT already exist
            added = cache.add(nonce_key, 1, timeout=timeout)
            if not added:
                raise SecurityViolation("Replay Attack Detected: Nonce has already been consumed.")
            nonce_consumed = True
        except SecurityViolation:
            raise
        except Exception:
            pass

        # Tier 2: Durable atomic database uniqueness (guaranteed cross-server consistency)
        if not nonce_consumed:
            try:
                from .models import ProtocolConsumedNonce
                from django.db import IntegrityError
                ProtocolConsumedNonce.objects.create(
                    nonce_key=nonce_key,
                    issuer_id=payload.issuer_id,
                    nonce=payload.nonce,
                    expires_at=payload.expires_at
                )
                nonce_consumed = True
            except IntegrityError:
                raise SecurityViolation("Replay Attack Detected: Nonce has already been consumed.")
            except Exception as ex:
                if "already exists" in str(ex) or "UNIQUE" in str(ex).upper():
                    raise SecurityViolation("Replay Attack Detected: Nonce has already been consumed.")
                # Fail-closed defense barrier (DEFECT-EDI-06 remediation):
                # All non-test environments (production, staging, live servers) MUST strictly fail closed
                # if durable Redis and database replay protection are both unavailable.
                # Process-local in-memory fallback is permitted strictly in explicitly isolated test environments.
                from django.conf import settings
                import sys
                is_explicit_test = (
                    getattr(settings, 'TESTING', False) is True
                    or getattr(settings, 'TEST', False) is True
                    or ('test' in sys.argv)
                )
                env_name = str(getattr(settings, 'ENVIRONMENT', '') or os.environ.get('ENVIRONMENT', '') or '').strip().lower()
                is_prod_or_staging = (not getattr(settings, 'DEBUG', True)) or env_name in ('production', 'prod', 'staging', 'stage')

                if not is_explicit_test or is_prod_or_staging:
                    raise SecurityViolation("Durable replay protection store is unavailable. Aborting for security.")

                # Process-local fallback strictly within isolated test executions
                if payload.nonce in self.used_nonces:
                    raise SecurityViolation("Replay Attack Detected: Nonce has already been consumed.")
                self.used_nonces.add(payload.nonce)
                nonce_consumed = True

        # 5. Legacy QR bootstrap is only a local negotiation preview. Durable
        # sessions must be created through the authenticated handshake API,
        # which binds current company membership and registered devices.
        session = EdiStateMachine(session_id=payload.session_id, persist=False)
        
        # Advance through discovery since the QR *is* the discovery.
        session.advance(EdiState.CAPABILITY_EXCHANGE)
        
        return session
