# Round 2.3.1 Exact-Head CI Evidence

**Status:** NOT VERIFIED — awaiting a GitHub Actions run for the final remediation commit.
**Previous head:** `b021b34309538be45794081685b800e922eff81f`
**Previous exact-head run:** [47662986454](https://github.com/prakhar2207/Vouch/actions/runs/47662986454), green before the `tar` override.
**Current main observed:** `4dbac9d82c5b66b95d44f10de8d7667ea4400ccb`
**Dependency fix commit:** `9dff7abe9a970368c8e3527ba065bbea2a795ac8`.
**Main sync merge commit:** `d10dd0f366e6826fdabcc039584022b480f3e561`.
**Review date:** 2026-12-06

## Previous head evidence (historical only)

Run `47662986454` was for exactly `b021b34309538be45794081685b800e922eff81f`. Its backend job (ID `146124516959`) and frontend/Android job (ID `146124517231`) succeeded. The frontend job ran the production audit, TypeScript check, tests, Next build, Capacitor sync, and Android compile. The backend job completed the configured tests, PostgreSQL 18 backup/restore, and Redis/Celery task roundtrip.

This is useful evidence for the unchanged Round 2.3 application code and PostgreSQL configuration, but it predates the tar override and is not accepted as a pass for a later SHA.

## Local candidate checks

| Gate | Result |
|---|---|
| Clean dependency install (`npm ci`) | PASS |
| Full dependency audit | PASS, zero findings |
| CI production audit (`npm audit --omit=dev`) | PASS, zero findings |
| Frontend tests | PASS, 76/76 |
| TypeScript (`npx tsc --noEmit`) | PASS |
| Next production build | PASS |
| Capacitor Android sync | PASS |
| Android Gradle APK/AAB compile | NOT VERIFIED locally (JDK unavailable) |
| GitHub Actions for remediation SHA | NOT VERIFIED; no run yet; no PR was opened at the user's direction; no PR was opened at the user's direction. |

## Required exact-head run

The repository workflow `.github/workflows/stage-verification-ci.yml` has a PR trigger targeting `main` and a push filter for `main`, `feat/**`, `fix/**`, and `audit/**`. The remediation branch uses `codex/**`, so pushing alone does not trigger the workflow. The new follow-up Draft PR is needed to run the full backend/PostgreSQL and frontend/Android jobs. The GitHub connector's earlier PR write returned HTTP 403; no new PR has been created in this task.

Record the new workflow run ID, exact head SHA, each job ID, and results here after GitHub confirms the new run. Until then the exact-head gate is **NOT VERIFIED** and the release decision remains **NOT VERIFIED**.
