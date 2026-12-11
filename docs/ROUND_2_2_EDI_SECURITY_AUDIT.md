# Round 2.2 EDI Security and Protocol Audit

**Date:** 2026-12-06  
**Branch / base HEAD:** `main` / `bd345b40e087ac30cba380c536fabcba1a0f3bbc`

## Session and cryptographic controls

The current handshake implementation binds sessions to registered initiator/responder devices, companies, and initiating user; checks active membership and device state; verifies signatures and timestamp/nonce proofs; stores consumed nonces uniquely; rejects unbound legacy sessions; and locks the session row during transitions. Focused SQLite handshake tests passed, including creation binding, forged context rejection, outsider advancement denial, replay denial, membership removal, expiry, and terminal rejection behavior.

An actor-selection defect was found in REJECTED transitions: the prior `either` check allowed a registered outsider whose session side was null. The check now requires an initiator or responder device for either-side transitions. The new outsider test verifies 403 and unchanged state; a bound participant can reject.

## EDI-to-accounting bridge

The sync endpoint previously passed a parsed canonical transaction into the bridge without requiring a committed EDI session. Canonical accounting payloads now require:

- a supplied session ID;
- a matching transaction ID and COMMITTED state;
- verified identity bindings, active participant companies and devices;
- membership of the current company in the session; and
- canonical source/destination identities matching the two bound parties by GSTIN or company ID.

The canonical hash is checked before session authorization. API regression tests were updated so a validly hashed canonical payload without a committed session fails closed with `SESSION_REQUIRED`. These tests are being run against isolated SQLite. No valid committed-session-to-balanced-voucher end-to-end test was completed in this round.

## Finding register

| ID | Finding | Evidence | Status |
|---|---|---|---|
| EDI-01 | Unrelated registered device could reject a session | Participant-side guard and outsider/participant regression test | FIXED |
| EDI-02 | Canonical sync could bridge without committed handshake | Session, transaction, tenant, device, and party binding added; missing-session API regression | FIXED |
| EDI-03 | Forged identity, unbound legacy session, replay, and expiry | Current source inspection and existing focused handshake tests passed | FIXED |
| EDI-04 | Concurrent session transitions / nonce uniqueness on PostgreSQL | PostgreSQL-only test skipped/unavailable; SQLite cannot establish lock behavior | NOT VERIFIED |
| EDI-05 | Successful bridge accounting totals, GST and inventory treatment, rollback, and duplicate processing | No valid committed-session bridge was exercised this round | NOT VERIFIED |
| EDI-06 | Real external trading-partner connectivity and acknowledgements | No external EDI endpoint used | NOT VERIFIED |

## Capability statement

This certification covers local protocol source and mocked/local tests only. It does not establish external EDI network delivery, partner acknowledgement, production key custody, or production-ready accounting bridge behavior.
