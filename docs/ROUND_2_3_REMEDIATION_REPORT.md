# Round 2.3 Books Health & Notifications Remediation Report

**Verdict: NOT VERIFIED — GitHub Actions pending**
**Repository:** `prakhar2207/Vouch`
**Base SHA:** `d0149d830881b17ecebe078691b6b6e63c62324d` (`origin/main`)
**Reviewed source SHA:** `81aa9d73380865ac67c47d355b5b11990b56edaa` (`fix/books-health`)
**Merge base:** `3297ba6f075adef053aa44d07983597b84fcc1eb`
**Remediation branch:** `codex/books-health-round2-3`
**Code candidate SHA:** `86cb0494057c48d9ecce67532cc7ae21057ed29f`

## Baseline and isolation

Before remediation, the local primary checkout was on `main` at `2eb2fcbd171cb18d24a03b903bb08d4cd267646f` and contained unrelated unstaged and untracked work, including billing/Razorpay and EDI changes. It was left untouched. There were no staged changes; the pre-existing untracked reports were read before being copied into this isolated worktree for update. The reviewed reports remain in the primary checkout unchanged. No migrations, production data, deployment, or main push occurred.

GitHub's current main ref was `d0149d8`; `fix/books-health` was `81aa9d7`, one commit ahead and ten behind, with merge base `3297ba6`. The source commit was confirmed present and was cherry-picked onto a dedicated worktree based on latest main. Main advanced with ten unrelated intervening commits; those commits are included only as the base, not in the remediation diff.

## Dependency audit

The source-commit workflow run [47617876662](https://github.com/prakhar2207/Vouch/actions/runs/47617876662) failed in the frontend job at `npm audit --omit=dev`, before TypeScript, tests, Next build, or Android build. Reproduction against the candidate's starting lockfile found:

| Dependency | Before | Path and environment | Advisory | After |
|---|---:|---|---|---:|
| DOMPurify | 3.4.17 | `jspdf` optional dependency; production audit tree | GHSA-qm7q-q8h9-jg8q, GHSA-hrxw-jjj6-2g2j (high) | 3.5.1 |
| minimatch | 11.0.8 | `@serwist/next` → `@serwist/build` → `glob`; nested path included by production audit | GHSA-3924-r96c-gp9w (high) | 11.0.10 |

The first advisory concerns template-mode sanitization followed by reparsing; source search found no direct DOMPurify call and no jsPDF HTML-rendering use in the app. The minimatch package is used through Serwist's build file scanning, not a user-facing request path. Both dependencies were still updated because CI audits them. A normal semver-compatible lockfile repair was used; no `--force`, suppressions, exclusions, package-range changes, or disabled checks were used. `npm ci` completed. The exact `npm audit --omit=dev` now returns `found 0 vulnerabilities`.

The dev-inclusive audit still has one high `tar` advisory. It is `tar@7.5.24` beneath dev-only `@capacitor/cli@8.6.3`, whose declared range is `^7.5.3`; the patched major is 8. Normal non-forced `npm audit fix` did not remove this finding. It is not in the production install or in the CI's `--omit=dev` audit; no major override was attempted without an explicit CLI compatibility assessment.

## Response race analysis and fixes

| Area | Trigger and old risk | Remediation |
|---|---|---|
| Books Health report | Company A audit can complete after company B's report and overwrite report/error/loading state. Aborting alone does not reject a response already completing. | Per-audit generation token, active-company identity check, and abort controller. Latest request alone owns loading/error state. |
| Company list | Overlapping refreshes, offline fallback, or an old request completing after a manual company switch could restore stale active company state. | Request generation around API, local cache, and IndexedDB paths; explicit company switch/logout invalidates pending lookup; async switch completion also checks its token. |
| Diagnostic and preview | Read response or failure could update dialog state/toasts after switching companies or unmounting. | Separate request generations and AbortControllers; response, error, and loading updates require matching token and company. |
| Fix mutation | A POST already accepted by the backend cannot be cancelled by aborting the UI. | Captures company and finding at submit time and sends explicit `X-Company-ID` and `company_id`. The backend operation may finish for that original company; late UI result never refreshes the newly active company's report. |
| Notification polling | Poll for A could replace B's list/count or toast after a company/auth switch; overlapping polling could duplicate toasts; interval could outlive component. | Company-bound header, request generation, AbortController, company-tagged displayed state, logout clearing, auth listeners and poll timer cleanup, seen-ID deduplication reset per company. |

The notification backend authorization, persistence-before-push behavior, and data model were not modified by the remediation. Web Push remains best effort; durable retry/outbox is still outside scope. No live user/company integration or real taxpayer credentials were used.

## Verification

| Check | Result |
|---|---|
| Baseline `npm audit --omit=dev` | FAIL reproduced |
| Candidate `npm ci` | PASS, lockfile consistent |
| Candidate `npm audit --omit=dev` | PASS, zero vulnerabilities |
| Focused health/notification tests | PASS, 22 tests |
| Full frontend test suite | PASS, 76 tests |
| TypeScript | PASS, `npx tsc --noEmit --incremental false` |
| Production Next build | PASS, with staging API URL; 61 static pages generated |
| Backend notification security/persistence tests | NOT RERUN; backend authorization/persistence source unchanged in remediation commits |
| PostgreSQL CI for final candidate | NOT VERIFIED yet |
| Vercel status on pushed head `0d1dc8c7f4ac104529714d0b7ce04f2d01f58840` | PASS: [deployment check](https://vercel.com/trail-blazer/vouch/AvrcBWjajomFxRp6J6iCZ1s1B4sE) |
| GitHub Actions for final PR head | NOT VERIFIED; no run started because draft PR creation is pending |

The previous source run's backend PostgreSQL job passed, but that is not evidence for the final candidate. GitHub Actions including the PostgreSQL job must pass on the final PR head before merge. No production deployment, migration, or main update is authorized until those required checks are observed green.

## Final decision

**NOT VERIFIED — keep on the dedicated remediation branch; do not merge or push to main.** Local gates are green; remote CI, Vercel, and PostgreSQL verification on the final candidate remain outstanding. The remaining dev-only high `tar` advisory is documented and was not forced across a major package boundary.
