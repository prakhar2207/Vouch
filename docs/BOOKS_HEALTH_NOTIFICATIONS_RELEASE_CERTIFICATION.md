# Books Health & Notifications Release Certification

**Verdict: CONDITIONAL PASS — NOT PRODUCTION CERTIFIED**  
**Source branch:** `fix/books-health`  
**Source SHA:** `81aa9d73380865ac67c47d355b5b11990b56edaa`  
**Target branch:** `main`  
**Target SHA:** `71440254a7d68192f07d7d67523aa523538137d4`  
**Review date:** 2026-12-06

## Branch and scope review

The expected source commit exists. GitHub compares it against current main as 1 commit ahead and 9 behind, with merge base `3297ba6f075adef053aa44d07983597b84fcc1eb`. The one-commit source diff contains exactly:

1. `apps/notifications/services.py`
2. `frontend/src/app/health/health-filters.test.ts`
3. `frontend/src/app/health/health-filters.ts`
4. `frontend/src/app/health/page.tsx`
5. `frontend/src/components/NotificationBell.tsx`

The current local checkout is on `main` at `10c0acc10cd09a89186ca230914c58059ffd23b0` and has extensive unrelated staged/unstaged history and worktree edits, including billing and Round 2.2 changes. Those changes were not staged, committed, or pushed. A direct `git fetch` was blocked because the sandbox denies writing `.git/FETCH_HEAD`; GitHub API evidence was used for remote refs and checks.

## Findings and remediation

- Books Health primary category classification is based on backend category values, with duplicate overlays separate and unknown values retained under All.
- The source page clears the prior report and aborts the prior fetch on company change, but lacks a generation fence for late report, diagnostic, preview, and company-list responses. **P2 remains open.**
- Notification service delivery failures are logged without secret payloads; notification persistence is not rolled back when push is unavailable.
- Backend notification queries remain user/company scoped. The source frontend adds company-aware navigation and toast dedupe, but polling is not response-scoped against company switch or component teardown. **P2 remains open.**
- Web Push in this diff is best effort; durable retry/outbox/receipts and event dedupe are not added.

## Verification

| Gate | Evidence | Result |
|---|---|---|
| Source commit CI | [Run 47617876662](https://github.com/prakhar2207/Vouch/actions/runs/47617876662) | FAIL: `npm audit --omit=dev` fails on DOMPurify high advisories and nested minimatch high advisory. TypeScript, tests, Next build, and Android build are skipped. |
| Backend PostgreSQL CI job | Same run, backend audit/PG18/Redis job | PASS; includes core tests, PostgreSQL 18 backup/restore, and Redis/Celery roundtrip. This is not focused evidence for the new frontend race cases. |
| Vercel | [Vercel check](https://vercel.com/trail-blazer/vouch/nxiKXHhMW6rFsUFS8VoAtkck1B8p) | PASS |
| Local frontend tests | 68 passed in the preceding workspace Round 2.2 session | Historical/local workspace evidence, not a clean source-commit run |
| Local TypeScript | Passed in the preceding workspace Round 2.2 session | Historical/local workspace evidence, not a clean source-commit run |
| Live integration and browser race flow | Not executed | NOT VERIFIED |
| Production migration/deployment | None performed | NOT PERFORMED |

The same dependency-audit failure recurs on the current target-main check [run 47630337196](https://github.com/prakhar2207/Vouch/actions/runs/47630337196). Its backend PostgreSQL job passed and frontend audit failed at the same step.

## Decision

**Do not merge or push to main.** The frontend CI gate fails, and the exact source code leaves the company-switch response race insufficiently verified. The five-file release does not meet the conditional authorization gates. No merge, push, deploy, or migration was performed.

The screenshot’s deployed browser requested the legacy path `/api/v1/upload/gstr1/1`, which is absent from the current source tree. Current main source uses `/api/v1/gst/portal/upload-gstr1/` and normalizes both YYYYMM and MMYYYY periods (commits `e41d51b` and `38109fb`). This path mismatch is consistent with an older frontend bundle. The screenshot therefore does not establish that the current source still has the month-format defect; refresh the deployed app and inspect the new request path before changing code.
