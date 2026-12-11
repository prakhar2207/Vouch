# EDI Security Remediation Report — Round 2

## Revision and scope

- Branch: `main`.
- Base SHA: `81aa9d73380865ac67c47d355b5b11990b56edaa` (Round 1 remediation; verified at the start of this round).
- Final implementation SHA: `bd345b40e087ac30cba380c536fabcba1a0f3bbc`; no remote push is authorized or performed.
- Scope: server-authoritative EDI session identity, handshake authorization, replay checks, device administration, sync tenant selection, and notification events for EDI outcomes.

The prior Round 1 commit was present at local `HEAD`. The repository also contained independent, uncommitted billing changes and a billing migration. They were left out of this remediation. The locally recorded `origin/main` reference was behind the Round 1 commit at initial inspection; no live remote query was performed, so remote publication is not asserted.

## Findings and remediation

| Severity | Finding | Remediation |
| --- | --- | --- |
| Critical | The prior handshake accepted sessions without trusted company and device bindings, and context could be used to infer identity. | Replaced the route handler with signed, device-bound session creation and transitions. Client context cannot contain identity-like keys. Tenant IDs are derived from active registered devices and current user memberships. |
| High | Legacy sessions had no identity binding but could reach the old state-transition path. | Legacy/unbound sessions remain in storage for evidence and are rejected by the API. The prior unsafe route implementation was removed. |
| High | Nonces and state changes were not durably coupled to transition authorization. | Added durable unique nonce consumption, signed payloads bound to session, state, actor, transaction and context hash, and a transaction with `select_for_update()` for each state transition. Replays return conflict. |
| High | Device management and EDI tenant selection included superuser shortcuts. | Device registration requires owner/admin membership in an active company; rotation and sync require active company membership; commitment reads require participant membership. |
| High | QR bootstrap could create an unbound persisted session through the legacy state machine. | The legacy QR helper now yields only an in-memory negotiation preview. Durable sessions must be created through the authenticated handshake endpoint. |
| Medium | No server-side session expiry or trusted counterpart registration was enforced. | New sessions bind an active registered responder device from another active company and receive a bounded expiry. Expired transitions are rejected and record an `EXPIRED` state. |

## Authorization map

See [EDI_SESSION_AUTHORIZATION_MATRIX.md](EDI_SESSION_AUTHORIZATION_MATRIX.md) for per-operation rules. The current API exposes session creation and transition through `POST /api/v1/protocol/handshake/`; it has no session retrieval endpoint. The sync, commitment, device registration, rotation, revocation and mapping APIs remain separate protocol surfaces and were reviewed for tenant selection. Sync and commitment reads now require active tenant membership. A production two-tenant bridge integration test was not available, so bridge authorization is not certified end to end.

## Cryptographic and state controls

- Device proofs use the existing Ed25519 verification implementation and keys pinned to active `AuthorizedDevice` records.
- The signed canonical payload binds action, session UUIDv4, transaction, current/target states, participant or actor identity, context hash, nonce and signed timestamp.
- Nonces are unique in `ProtocolConsumedNonce`; nonce use and state persistence occur in one database transaction.
- Session ownership references are immutable through this API. Incoming identity-like context keys are rejected.
- Session transition role mapping is explicit in `apps/protocol/handshake_api.py` and terminal states cannot advance.
- Row locking is implemented, but the PostgreSQL concurrency test was skipped in the available SQLite environment. SQLite does not prove row-lock correctness.
- Key rotation is row-locked and audited, but a concurrent key-rotation integration test was not run.

## Tests and evidence

- `apps.protocol.test_round2_security`: passed under SQLite with the Django migration graph. Covers unauthenticated creation, forged identity context, unregistered/outsider device rejection, legacy unbound session rejection, registered two-company binding, responder authorization, nonce replay, membership removal and expiry.
- PostgreSQL same-session concurrent transition test: skipped because this environment uses SQLite and no local PostgreSQL service was available.
- `manage.py check` and `makemigrations --check --dry-run`: passed under local SQLite settings.
- No staging deployment, independent staging participants, external counterparty delivery, or authenticated external acknowledgement was tested.
- No production database was connected to or modified. The configured remote PostgreSQL service was unreachable from the sandbox; migrations were exercised only against the isolated SQLite test database.

## Migration and rollback

Migration: `apps/protocol/migrations/0007_tenant_identity_and_delivery.py`. It adds nullable identity references and expiry/status metadata without deleting or rewriting historical EDI sessions. Existing unbound rows remain inaccessible through the hardened transition endpoint.

Rollback strategy: deploy code rollback while keeping the additive migration applied. Reverse the migration only after a database backup and an explicit decision to discard all newly recorded identity and expiry fields; reversal drops those fields. No migration was applied to staging or production in this round.

## Remaining risks and verdict

- EDI-to-accounting bridge authorization has source-level tenant checks but lacks the required PostgreSQL/two-tenant end-to-end test in this run.
- Concurrent transitions, concurrent key rotation, acceptance versus expiry, and commitment races were not exercised against PostgreSQL.
- The internal `EdiStateMachine` remains a compatibility utility; production durable session operations must continue to enter through the authenticated API.
- No external EDI exchange or acknowledgement was observed. Local `COMMITTED` is explicitly reported as local state only.

**EDI verdict: FAIL against the strict acceptance criteria.** The core route was hardened and local two-company behavior passed, but the required PostgreSQL concurrency and two-tenant bridge evidence is missing. External delivery is **NOT VERIFIED**.

## Files changed

`apps/protocol/handshake_api.py`, `apps/protocol/models.py`, `apps/protocol/migrations/0007_tenant_identity_and_delivery.py`, `apps/protocol/urls.py`, `apps/protocol/views.py`, `apps/protocol/qr_bootstrap.py`, `apps/protocol/test_round2_security.py`, `apps/accounting/services/edi_service.py`, `apps/accounting/services/integrity_engine.py`, `apps/gst/services/reconciliation_service.py`, `apps/notifications/*`, `apps/payments/services/payment_notification_service.py`, `config/settings.py`, and `frontend/src/components/NotificationBell.tsx`.
