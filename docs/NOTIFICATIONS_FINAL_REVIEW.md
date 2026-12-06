# Notifications Final Review

**Round 2.3 Verdict: NOT VERIFIED — GitHub Actions pending**
**Source:** `fix/books-health`, `81aa9d73380865ac67c47d355b5b11990b56edaa`
**Target:** `origin/main`, `d0149d830881b17ecebe078691b6b6e63c62324d`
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

## Round 2.3 remediation addendum

**Remediation base:** `d0149d830881b17ecebe078691b6b6e63c62324d`
**Verified code candidate:** `86cb0494057c48d9ecce67532cc7ae21057ed29f` on `codex/books-health-round2-3`

Notification polling is tied to `CompanyContext.companyId`, sends `X-Company-ID`, aborts superseded reads, and rejects responses unless both generation and company still match. The bell hides data whose stored company ID differs from the active company. Logout clears results, counts, and toast IDs; effect cleanup clears the timer, removes auth listeners, invalidates the generation, and aborts the active poll. Read mutations capture the company and only trigger a refresh if it is still active. Frontend cancellation does not cancel an already-sent backend mutation.

Unseen unread IDs are tracked per company; the initial list is silent, and later polls toast each new unread ID once. Company-switch, late-poll, unmount, logout, and toast-deduplication helper tests pass as part of **22/22 focused** and **76/76 full frontend tests**. Backend authorization/persistence code was not changed in the remediation commits; the original source commit's backend notification service change is included unchanged.

The exact production dependency audit is clear; see the Books Health addendum for package paths, fixed versions, and the remaining dev-only `tar` advisory. No Web Push retry/outbox was introduced; push remains best effort. Vercel passed for pushed head `0d1dc8c7f4ac104529714d0b7ce04f2d01f58840`; GitHub Actions remains pending because no PR was opened. The verdict remains **NOT VERIFIED**.
