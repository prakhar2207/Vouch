# Notifications Final Review

**Verdict: CONDITIONAL PASS — NOT PRODUCTION CERTIFIED**  
**Source:** `fix/books-health`, `81aa9d73380865ac67c47d355b5b11990b56edaa`  
**Target:** `origin/main`, `71440254a7d68192f07d7d67523aa523538137d4`  
**Review date:** 2026-12-06

## Backend lifecycle and tenant authorization

Inspected `apps/notifications/services.py`, `apps/notifications/models.py`, serializers, notification views, and querysets in the local repository. Notification persistence precedes optional push dispatch. No subscription and missing VAPID configuration are observable; expired 404/410 subscriptions are removed; transient delivery errors are logged. The notification list and mutation views scope records to the authenticated user and the authorized company. Push subscriptions are user-scoped.

The exact five-file source commit changes the notification service to log push skipped/unavailable/failure conditions. It does not alter models, API querysets, or authorization, so the established backend scoping remains unchanged by this commit. The service still uses best-effort synchronous Web Push: this diff does not add durable retry scheduling, receipts, or a transactional outbox, and does not deduplicate repeated notification events.

## Frontend behavior

The exact source commit adds initial-load toast suppression, a set of seen notification IDs, unread counts, explicit push permission handling, unsupported/denied states, missing-key messaging, and company-aware navigation. These changes are within `frontend/src/components/NotificationBell.tsx`.

**Open P2:** polling is not fenced by a request generation, company changes do not attach a company ID to each request in this source commit, and there is no cleanup guard against a response arriving after component unmount/authentication changes. Consequently the source commit does not prove stale tenant responses cannot overwrite the bell state. No focused polling/toast component tests are included in the five-file change.

The source commit’s exact GitHub check failed during the frontend audit step, before `npm test`, TypeScript, or a production build could execute. The failure is the dependency audit: DOMPurify (high advisories) and nested minimatch (high advisory). This is a release blocker outside the approved five-file scope.

## CI and deployment evidence

- GitHub Actions run [47617876662](https://github.com/prakhar2207/Vouch/actions/runs/47617876662): backend PostgreSQL job passed; frontend job failed at `npm audit --omit=dev`.
- Vercel status for source SHA: success ([deployment check](https://vercel.com/trail-blazer/vouch/nxiKXHhMW6rFsUFS8VoAtkck1B8p)).
- No test was run against live user/company data; no push delivery was sent.

## Merge decision

No merge or push was performed. The CI failure and outstanding frontend response-scope race prevent a PASS.
