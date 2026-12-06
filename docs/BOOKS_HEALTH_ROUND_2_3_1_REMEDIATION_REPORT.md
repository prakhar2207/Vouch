# Round 2.3.1 Dependency Remediation Report

**Status:** CONDITIONAL PASS — local checks pass; exact-head CI and a new Draft PR remain outstanding.
**Branch:** `codex/books-health-round2-3`
**Baseline head:** `b021b34309538be45794081685b800e922eff81f`
**Base branch SHA observed:** `origin/main = 4dbac9d82c5b66b95d44f10de8d7667ea4400ccb`
**Review date:** 2026-12-06

## Change

Resolved the reported HIGH `tar@7.5.24` finding with a package-scoped npm override to `tar@8.1.3` under `@capacitor/cli`. The official advisory [GHSA-72fp-85cc-g945 / CVE-2026-140241](https://github.com/advisories/GHSA-72fp-85cc-g945) lists versions `>=7.5.22 <8.0.0` as affected and `8.0.0` as patched. The override goes to `8.1.3`, has no tar runtime dependencies, and requires Node 22+, matching the project CI's Node 22 setup. Capacitor CLI's actual template extraction call (`await tar.extract({file, cwd})`) completed successfully via `npx cap sync android`.

This only touches frontend dependency metadata/lockfile plus the requested reports. No Books Health/Notifications application code, backend, database settings, migrations, GST, billing/Razorpay, EDI, or unrelated files were changed.

## Verification performed on the candidate tree

- `npm ci`: PASS; reproducible clean install, 558 packages, zero reported vulnerabilities.
- `npm ls tar --all` and `npm explain tar`: PASS; one resolved `tar@8.1.3` via `@capacitor/cli@8.6.3`.
- `npm audit --json`: PASS, all severity counts zero.
- `npm audit --omit=dev`: PASS, zero vulnerabilities; this matches the CI audit command.
- `npm run test`: PASS, 76 tests / 11 suites.
- `npx tsc --noEmit`: PASS.
- `npm run build`: PASS; Next.js production build completed and generated all 61 static pages.
- `npx cap sync android`: PASS; assets copied and five Android plugins updated.
- Android Gradle APK/AAB compile: NOT RUN locally; Java is unavailable in this Windows environment. Existing CI uses JDK 21 and must run again on the new SHA.
- `git diff --check`: PASS.
- Books Health category classification, duplicate overlays, company-scope generation guards, and notification poll deduplication tests are included in the 76-test run and passed.

## CI and PostgreSQL

The original exact head `b021b34309538be45794081685b800e922eff81f` had a green GitHub Actions run [47662986454](https://github.com/prakhar2207/Vouch/actions/runs/47662986454), including backend PostgreSQL 18 backup/restore, Redis/Celery roundtrip, frontend tests/build, and Android compile. That run predates this dependency change and is **not** a CI pass for the new SHA.

This remediation changes only frontend dependency metadata and documentation; backend code, migrations, database configuration, and PostgreSQL CI configuration are unchanged. The prior PostgreSQL verification remains relevant to unchanged backend behavior under the prompt's phase 6 rule, but the exact-head workflow still must be green before the branch is cleared.

## GitHub and release state

During this work, a fetch showed `origin/main` advanced from `41e5b206` to `4dbac9d`; the latter is a merge commit for PR #1. That merge happened remotely; this task did not merge or modify `main`. The original branch head `b021b34` is now an ancestor of current `main`. A new follow-up PR will therefore compare only the new remediation/docs commit(s) against current `main`.

The previous GitHub connector attempt to create/convert PR #1 returned HTTP 403 (`Resource not accessible by integration`). PR #1 is now merged; this task has not created a new PR. The configured CI workflow runs on PRs to `main`, but its push filter does not include `codex/**`. Exact-head CI therefore requires opening a new Draft PR (or an authorized workflow dispatch). Do not treat the older run as satisfying this gate.

**Release decision:** NOT VERIFIED. Local dependency, frontend, and Capacitor checks pass, but the final pushed SHA has no Actions result yet. This report does not clear the branch for merge or release.
