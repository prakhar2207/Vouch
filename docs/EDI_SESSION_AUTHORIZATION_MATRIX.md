# EDI Session Authorization Matrix — Round 2

## Revision

- Branch: `main`.
- Base SHA: `81aa9d73380865ac67c47d355b5b11990b56edaa`.
- Final implementation SHA: `bd345b40e087ac30cba380c536fabcba1a0f3bbc`.
- Endpoint: `POST /api/v1/protocol/handshake/`; there is no API session retrieval route.

| Operation | Required actor | Server-side tenant / device proof | State and time checks | Result |
| --- | --- | --- | --- | --- |
| Create (`DISCOVER`) | Authenticated user currently OWNER, ADMIN, CA or EMPLOYEE in initiator company | Active registered initiator replica; active company; active registered responder replica in a different company; both company/device identities recorded from database | Canonical UUIDv4; unique signed nonce; ±300 second timestamp; requested state must be `DISCOVER`; expiry clamped to 30–1800 seconds | Creates verified, immutable participant binding; conflicts on ID or nonce reuse |
| Capability exchange | Responder device | Must match bound responder device and current active membership | Current-state transition map; session not expired; Ed25519 proof binds session and states | Advances once under a row lock; replay/illegal transition conflicts |
| Authenticate / Propose | Initiator device | Must match bound initiator device and current active membership | Same proof, state, and expiry checks | Advances under transaction and row lock |
| Receive / Validate | Responder device | Must match bound responder device and current active membership | Same proof, state, and expiry checks | Advances under transaction and row lock |
| Prepare / Commit | Initiator device | Must match bound initiator device and current active membership | Same proof, state, and expiry checks | `COMMITTED` is only a local protocol state |
| Ready / Accept / Committed | Responder device | Must match bound responder device and current active membership | Same proof, state, and expiry checks | Local `COMMITTED` does not prove external receipt or acknowledgement |
| Reject | Either bound participant device | Must match either bound device and its current active membership | Must be an allowed transition before expiry; signed and nonce-protected | Persists terminal `REJECTED` state |
| Expire | Server on a participant transition attempt after expiry | No client may choose the expired identity or state | `expires_at` checked inside the locked transaction | Persists `EXPIRED`; next requested transition returns conflict |
| Read session | Not exposed as a separate route | N/A | N/A | Transition responses return history only to an authorized participant |
| Sync transaction | Authenticated current member of an active company plus active registered replica; each operation signature is verified in sync service | Company comes from membership, never a superuser fallback; operations must match registered device ownership and participant checks | Sync service validates canonical transaction and operations | Local authorization is source-reviewed; bridge end-to-end test not run |
| Read commitment | Authenticated active member of source or destination participant (company ID or GSTIN mapping) | Current active memberships and companies | Transaction commitment must exist | Cross-tenant reads return 403 |
| Register device | Authenticated OWNER or ADMIN of active company | Required explicit company ID must match membership; exact 32-byte Ed25519 public key format | Unique device and replica binding; conflicting registrations return 409 | Registers pinned public key |
| Rotate device key | Active company member presenting valid old-key proof, or OWNER/ADMIN of that device's active company | Device query restricted to the caller's active company memberships | Database row lock; new public key format checked; audit record is created | Rotation is serialized and audited |
| Revoke device | OWNER or ADMIN of active company | Device restricted to active company membership; platform superuser status alone is insufficient | Database row lock | Device is marked revoked |

## Denials exercised locally

- Unauthenticated creation: 401.
- Forged identity in context: 400.
- Unregistered or unrelated device: 403.
- Legacy session with no bound identities: 403.
- Removed membership: 403.
- Replayed nonce: 409.
- Expired session: 409 and persisted `EXPIRED` state.
- Simultaneous identical transition: PostgreSQL test exists but was skipped under SQLite; concurrency result is not certified.

## Limits

The responder must be registered and must sign its own later transitions. Session creation alone is not counterparty acceptance. QR bootstrap is now a local in-memory preview and does not create an authoritative persisted session. PostgreSQL locking, external participant deployment and actual exchange/acknowledgement remain unverified.
