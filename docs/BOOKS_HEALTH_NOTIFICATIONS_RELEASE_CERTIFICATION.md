# Books Health & Notifications Release Certification — Round 2.3.1

**Decision:** NOT VERIFIED — local dependency and frontend checks pass; exact-head GitHub Actions remains pending.
**Branch:** `codex/books-health-round2-3`
**Baseline feature SHA:** `b021b34309538be45794081685b800e922eff81f`
**Current base SHA observed:** `origin/main = 4dbac9d82c5b66b95d44f10de8d7667ea4400ccb`
**Dependency fix commit:** `9dff7abe9a970368c8e3527ba065bbea2a795ac8`
**Main sync merge commit:** `d10dd0f366e6826fdabcc039584022b480f3e561`
**Review date:** 2026-12-06

## Scope and branch state

The original Round 2.3 feature head `b021b34` is now an ancestor of `origin/main`. The remote advanced to `4dbac9d` through a merge of PR #1 while this work was in progress; this task did not merge or modify `main`. The follow-up candidate is limited to a scoped frontend dependency override/lockfile update and four Round 2.3.1 reports. No GST, EVC/return filing, Razorpay/billing, EDI 2.2, or unrelated application changes are part of the remediation.

The original feature's category rules, request-generation protections, notification polling safeguards, and regression tests remain unchanged. Local frontend regression tests still pass with the tar override.

## Dependency security

The prior audit reported one HIGH finding on `tar@7.5.24`, resolved transitively by dev-only `@capacitor/cli@8.6.3` (`tar ^7.5.3`). The matching official high advisory is [GHSA-72fp-85cc-g945 / CVE-2026-140241](https://github.com/advisories/GHSA-72fp-85cc-g945), affecting `>=7.5.22 <8.0.0`, fixed starting `8.0.0`. A package-scoped override selects `tar@8.1.3`. The CLI's `extract({file, cwd})` use is compatible with the upstream promise extraction API and is exercised by successful Android Capacitor sync.

- `npm ci`: PASS; 558 packages installed, zero npm-reported vulnerabilities.
- `npm ls tar --all` / `npm explain tar`: PASS; exactly one tar, `8.1.3`, only under Capacitor CLI.
- `npm audit --json`: PASS, zero vulnerabilities at all severities.
- `npm audit --omit=dev`: PASS, zero production vulnerabilities.
- No audit was disabled and no advisory was suppressed.

See [dependency audit](BOOKS_HEALTH_ROUND_2_3_1_DEPENDENCY_AUDIT.md).

## Books Health and Notifications verification

The candidate retains backend-authoritative Books Health categories, separate duplicate overlays, visible-count filtering, and company-scoped response generation ownership. Notification behavior retains company-aware response protection, poll cleanup, unread consistency, and foreground toast deduplication.

The complete frontend suite passed **76/76 tests in 11 suites**, including category/count/filter tests, late-company-response guard tests, error/loading ownership coverage, and notification poll deduplication. TypeScript and the Next production build also passed. Android Capacitor sync passed.

## CI and PostgreSQL

Original feature SHA `b021b34309538be45794081685b800e922eff81f` passed run [47662986454](https://github.com/prakhar2207/Vouch/actions/runs/47662986454) before this dependency-only remediation. Backend job `146124516959` and frontend/Android job `146124517231` succeeded, including PostgreSQL 18 verification and Android compile. That run does not certify the remediation SHA.

Backend source, migrations, test settings, database configuration, and the PostgreSQL workflow are unchanged by this patch, so the prior PostgreSQL evidence remains applicable to the unchanged backend as scoped by the request. A new workflow run is still mandatory for the final SHA, including dependency audit, tests, TypeScript, Next build, PostgreSQL, and Android tasks.

The workflow's push filters exclude `codex/**`; a Draft PR to `main` triggers the checks. The connected GitHub API previously returned HTTP 403 when asked to create/convert a PR. PR #1 has since been merged remotely. The user declined creating a new PR. The current compare URL is https://github.com/prakhar2207/Vouch/compare/main...codex/books-health-round2-3. Exact-head Actions remains outstanding.

See [CI evidence](BOOKS_HEALTH_ROUND_2_3_1_CI_EVIDENCE.md).

## Verification snapshot

| Gate | Result |
|---|---|
| Dependency remediation and local full audit | PASS |
| Frontend tests (76) | PASS |
| TypeScript | PASS |
| Next production build | PASS |
| Capacitor Android sync | PASS |
| Android Gradle compile on this Windows host | NOT VERIFIED (JDK unavailable) |
| PostgreSQL for unchanged backend | PASS on prior exact feature head |
| GitHub Actions on remediation SHA | NOT VERIFIED |
| New Draft PR | NOT CREATED — user declined |
| Merge/deploy/migration | NOT PERFORMED by this task |

**Release status:** NOT VERIFIED. The branch is not yet cleared as READY FOR DRAFT PR REVIEW because exact-head GitHub Actions is outstanding. No merge, deployment, or production migration was performed.
