# Books Health Final Review

**Round 2.3 Verdict: NOT VERIFIED — GitHub Actions pending**
**Source:** `fix/books-health`, `81aa9d73380865ac67c47d355b5b11990b56edaa`
**Target:** `origin/main`, `d0149d830881b17ecebe078691b6b6e63c62324d`
**Review date:** 2026-12-06

## Scope inspected

Reviewed the exact source commit’s `frontend/src/app/health/health-filters.ts`, its tests, `frontend/src/app/health/page.tsx`, and the category choices in `apps/accounting/models.py` (`AccountingFinding.CATEGORY_CHOICES`). The source commit’s intended change is limited to the five files recorded in the release certification report.

The backend taxonomy includes TRIAL_BALANCE, WRONG_PARTY, DUPLICATE, BANK, PAYMENT, GST, INVENTORY, OPENING_BALANCE, NUMBERING, UNUSUAL_ACTIVITY, MARGIN_RISK, and LIQUIDITY. The new filter classifies inventory, bank/liquidity, GST/TDS/tax, duplicate overlays, party balance, trial balance, and several ledger categories. UNUSUAL_ACTIVITY and MARGIN_RISK safely fall through to OTHER and remain visible in All.

The source commit’s frontend tests assert inventory findings do not leak into Bank or GST, and duplicate bank/inventory findings retain their primary category while appearing in Duplicates. Existing filter tests cover counts, search composition, malformed evidence, and empty categories. The local workspace’s 68-test frontend suite passed in the preceding Round 2.2 work; this is not a clean checkout run of source SHA 81aa9d7.

## Findings

| Severity | Finding | Disposition |
|---|---|---|
| P2 | Health fetch aborts on company switch and clears old report, but has no request-generation fence. A response that wins the abort race, or an older company-list lookup, may still apply stale state. | OPEN |
| P2 | Diagnostic and fix-preview requests in the source commit are not scoped to an active-company request generation. | OPEN |
| P2 | Notification bell source commit does not bind polling responses to a company generation. | Recorded in Notifications review |
| P3 | Unknown categories map to OTHER and remain visible under All; the taxonomy is deliberate and safe. | FIXED |

The source commit adds an abort controller and clears stale report state in `frontend/src/app/health/page.tsx`; it does not fully satisfy the stronger stale-response race requirements in the review brief. Company-switch race tests were not present in the exact five-file diff.

## Checks

- Source-commit workflow run [47617876662](https://github.com/prakhar2207/Vouch/actions/runs/47617876662): backend PostgreSQL job passed; frontend job failed at `npm audit --omit=dev` before TypeScript, tests, Next build, or Android build.
- Vercel status for source SHA: success ([deployment check](https://vercel.com/trail-blazer/vouch/nxiKXHhMW6rFsUFS8VoAtkck1B8p)).
- No clean-checkout source-branch test run was performed during this review.

## Merge decision

No merge or push was performed. CI is failing and the source SHA lacks complete request-generation guards; the mandatory merge conditions are not met.

## Round 2.3 remediation addendum

**Remediation base:** `d0149d830881b17ecebe078691b6b6e63c62324d` (`origin/main`)
**Reviewed source:** `81aa9d73380865ac67c47d355b5b11990b56edaa`
**Verified code candidate:** `86cb0494057c48d9ecce67532cc7ae21057ed29f` on `codex/books-health-round2-3`

The health page now gives each initialize, audit, diagnostic, preview, and fix UI result an owning request generation. Read requests abort on company change/unmount; both successes and failures check the request token and active company before changing report, error, or loading state. Company-list hydration/refresh results are fenced; explicit company switches invalidate earlier lookups. The accounting fix is a POST and is not cancelled when the UI switches companies: it remains bound to its captured company via the request header/body, and its late result cannot replace the new company's screen.

Focused regression tests simulate out-of-order company A/B health results, overlapping refresh ownership after a late failure, company-list completion out of order, diagnostic/preview results after a switch, unmount invalidation, stale notification unread counts, and toast ID deduplication. Result: **22/22 focused tests passed**. Full frontend suite: **76/76 passed**. `npx tsc --noEmit --incremental false`: passed. `npm run build` with the staging API URL: passed; 61 static pages generated.

The exact `npm audit --omit=dev` initially reproduced the high findings: DOMPurify `3.4.17` (GHSA-qm7q-q8h9-jg8q, GHSA-hrxw-jjj6-2g2j) via `jspdf`, and nested minimatch `11.0.8` (GHSA-3924-r96c-gp9w) via `@serwist/next` → `@serwist/build` → `glob`. Lockfile-only semver-compatible updates moved them to DOMPurify `3.5.1` and minimatch `11.0.10`; declared package ranges were preserved. `npm ci` completed and the exact production audit reports **0 vulnerabilities**. Source review found no direct DOMPurify call or jsPDF HTML-rendering use; minimatch is in Serwist build scanning. Both were patched to satisfy CI regardless of that limited app usage.

The full, dev-inclusive audit still reports one high `tar` advisory at `tar@7.5.24`, pulled by dev-only `@capacitor/cli@8.6.3` (`tar: ^7.5.3`). npm's non-forced fix updated compatible packages but cannot move that dependency outside the parent's range; the fixed tar release is on major 8. `tar` is not in the production install and this finding does not appear in the CI's production-only audit. Its major upgrade was not forced. GitHub Actions for the final candidate has not yet run; this review is therefore **NOT VERIFIED**, not production certified.

The Vercel commit status for pushed head `0d1dc8c7f4ac104529714d0b7ce04f2d01f58840` subsequently completed successfully ([deployment](https://vercel.com/trail-blazer/vouch/AvrcBWjajomFxRp6J6iCZ1s1B4sE)). GitHub Actions has no run for this head because `codex/**` push branches are outside the workflow's push filters; it requires the pending PR event. The PR creation API returned 403, and browser submission is awaiting the user's confirmation.
