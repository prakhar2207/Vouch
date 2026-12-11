# Round 2.2 Notifications Reliability and Tenant Audit

**Date:** 2026-12-06  
**Branch / base HEAD:** `main` / `bd345b40e087ac30cba380c536fabcba1a0f3bbc`

## Tenant isolation and lifecycle

Notification list and mutation routes resolve the active company on the server, scope records to the authenticated recipient and company, and return 404 for guessed notification IDs outside that scope. The existing round-two reliability suite was run on SQLite as part of the focused backend run. It covers two companies/users, listing, forged company selection, guessed IDs, read/dismiss versus resolve semantics, push subscription ownership, VAPID-missing behavior, delivery success, and permanent/transient push failures.

The bell now sends an explicit company header for list/read operations and fences stale polling responses by company generation. On company change, the visible list and unread count are cleared. In-app links switch only to a company already present in the authenticated company list. Push payloads now carry the notification company ID; service-worker click navigation appends it, and company hydration selects it only if returned by the authorized companies API.

## Event identity and observability

Deduplicated events with a non-empty key now require a company in the service and at the database level. A check constraint protects direct ORM writes. Migration 0007 clears event keys only for legacy company-less rows before adding the constraint, preserving their notification content while preventing unsafe global dedupe. The new test verifies same-user event keys do not collide across two companies and rejects a direct company-less keyed insert.

The migration also changes notification-to-company deletion behavior from SET_NULL to CASCADE. This ensures tenant-owned notifications are removed with their company instead of violating the new event-key constraint or becoming orphaned. The migration remains local and unapplied to any shared database; its fresh SQLite migration/test passed.

Creation and dedupe produce structured logs with IDs and event type only. Existing delivery code records bounded retry outcomes and permanent/expired subscription outcomes; the inspected logs avoid notification text, taxpayer details, and credentials. Company selection denials and guessed notification-object access now log user/company/notification IDs and action without request bodies.

## Finding register

| ID | Finding | Evidence | Status |
|---|---|---|---|
| NT-01 | Tenant and recipient scoping across list/read/dismiss/resolve/subscriptions | Existing SQLite reliability tests pass in the 16-test focused run | FIXED |
| NT-02 | Database-level dedupe did not cover NULL company IDs | Service validation, check constraint, cleanup migration; same event key across tenants regression passes | FIXED |
| NT-03 | Stale polling could repaint another tenant's bell | Scope generation/header changes; TypeScript passes; no component race test | PARTIALLY FIXED |
| NT-04 | Push click did not restore notification company | Push payload company ID plus safe company-list selection in app; TS passes; browser click not exercised | PARTIALLY FIXED |
| NT-05 | Creation/dedupe/tenant-denial observability | Sanitized structured logs added; delivery logs already present | FIXED |
| NT-06 | Concurrent dedupe under PostgreSQL | SQLite uniqueness exercised; PostgreSQL was unavailable | NOT VERIFIED |

## Conclusion

In-app persistence, lifecycle separation, and basic tenant isolation have test evidence. Cross-device PostgreSQL concurrency and actual service-worker click navigation remain unverified. Push is optional; in-app persistence remains the primary delivery path.
