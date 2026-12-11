# SriLekh Razorpay Release — Round 3.1: Safe Release Preparation Plan

## 1. Exact Git State (Preserved Unmodified)
- **Branch**: `main`
- **Local HEAD**: `81aa9d73380865ac67c47d355b5b11990b56edaa` (`fix: classify health findings and improve notification delivery`)
- **Remote `origin/main`**: `3297ba6f075adef053aa44d07983597b84fcc1eb` (`feat(billing): implement Razorpay Subscriptions recurring billing platform`)
- **Tracking Status**: `## main...origin/main [ahead 1]`

### Existing Staged Files in Index (21 files — Preserved Untouched)
- `M  apps/accounting/services/edi_service.py`
- `M  apps/accounting/services/integrity_engine.py`
- `M  apps/gst/services/reconciliation_service.py`
- `A  apps/notifications/migrations/0005_tenant_identity_and_delivery.py`
- `A  apps/notifications/migrations/0006_push_delivery_sending_state.py`
- `M  apps/notifications/models.py`
- `M  apps/notifications/services.py`
- `M  apps/notifications/tasks.py`
- `A  apps/notifications/test_round2_reliability.py`
- `M  apps/notifications/urls.py`
- `M  apps/notifications/views.py`
- `M  apps/payments/services/payment_notification_service.py`
- `A  apps/protocol/handshake_api.py`
- `A  apps/protocol/migrations/0007_tenant_identity_and_delivery.py`
- `M  apps/protocol/models.py`
- `M  apps/protocol/qr_bootstrap.py`
- `A  apps/protocol/test_round2_security.py`
- `M  apps/protocol/urls.py`
- `M  apps/protocol/views.py`
- `M  config/settings.py`
- `M  frontend/src/components/NotificationBell.tsx`

### Existing Unstaged Modified Files (5 billing files — Approved Release Scope)
- ` M apps/billing/models.py`
- ` M apps/billing/services/invoice_service.py`
- ` M apps/billing/services/subscription_service.py`
- ` M apps/billing/tests_subscriptions.py`
- ` M apps/billing/views.py`

### Existing Untracked Files (12 files total)
- **Approved Release Scope (4 files)**:
  - `?? apps/billing/migrations/0005_invoicesequence.py`
  - `?? docs/RAZORPAY_SUBSCRIPTION_INDEPENDENT_AUDIT.md`
  - `?? docs/RAZORPAY_SUBSCRIPTION_REMEDIATION_REPORT.md`
  - `?? docs/RAZORPAY_SUBSCRIPTION_CERTIFICATION_REPORT.md`
  - *(Plus this Round 3.1 plan `docs/RAZORPAY_ROUND_3_1_RELEASE_SAFETY_PLAN.md` if included)*
- **Unrelated Untracked Files (Excluded — Preserved)**:
  - `?? config/round2_sqlite_migrations.py`
  - `?? docs/EDI_SECURITY_REMEDIATION_REPORT.md`
  - `?? docs/EDI_SESSION_AUTHORIZATION_MATRIX.md`
  - `?? docs/NOTIFICATIONS_IMPLEMENTATION_REPORT.md`
  - `?? docs/NOTIFICATIONS_RELIABILITY_ARCHITECTURE.md`
  - `?? docs/ROUND_2_SECURITY_AND_RELIABILITY_CERTIFICATION.md`

---

## 2. Commit Isolation & History Strategy

### Analysis of `81aa9d7`
- `81aa9d7` (`fix: classify health findings and improve notification delivery`) modifies 5 files (`apps/notifications/services.py`, `frontend/src/app/health/health-filters.test.ts`, `frontend/src/app/health/health-filters.ts`, `frontend/src/app/health/page.tsx`, `frontend/src/components/NotificationBell.tsx`). It is already committed on local `main` ahead of `origin/main` (`3297ba6`).

### Strategy Evaluation
1. **Option A (Recommended for Maximum Isolation): Separate `git worktree` + Release Branch off `origin/main` (`3297ba6`)**
   - Command: `git worktree add ../Vouch-razorpay-release -b release/razorpay-round3 3297ba6f075adef053aa44d07983597b84fcc1eb`
   - **Why it is safest**: Leaves local `main`, `81aa9d7`, the 21 staged unrelated files in the primary index, and all unrelated untracked files **100% untouched** without using `git reset`, `git restore --staged`, `git stash`, or `git clean`. Only the 9 approved files are copied into the worktree and committed on `release/razorpay-round3` (parent = `3297ba6`).
   - **Tradeoff**: Render staging (`render.yaml` `branch: main`) must either temporarily point to `release/razorpay-round3` or `release/razorpay-round3` must be fast-forwarded/merged into `origin/main` (which is clean because `3297ba6` is `origin/main`).
2. **Option B (`git commit --only` on `main` above `81aa9d7`)**
   - `git commit --only -- <9 files>` commits only those 9 files on top of `81aa9d7` while preserving the 21 staged unrelated entries in the index.
   - **Tradeoff**: Pushing `main` to `origin/main` will **also push `81aa9d7`** (Books Health & NotificationBell changes). Use Option B only if you explicitly approve releasing `81aa9d7` alongside the Razorpay billing remediation.

---

## 3. Deployment Hook Analysis & Proposed `build.sh` Patch

### Where `manage.py migrate` Is Invoked
1. `build.sh` (line 7): `python manage.py migrate` — **runs automatically on every Render build/deploy**.
2. `.github/workflows/stage-verification-ci.yml` (line 97): `python manage.py migrate --noinput` — CI workflow only.
3. `config/wsgi.py` and `render.yaml` (`startCommand: ... gunicorn config.wsgi:application ...`): **do NOT run `migrate` at startup**.

### Proposed Minimal `build.sh` Patch (Not Applied Yet)
```diff
 pip install -r requirements.txt
 python manage.py collectstatic --no-input
-python manage.py migrate
+if [ "${RUN_MIGRATIONS_ON_BUILD:-false}" = "true" ]; then
+  python manage.py migrate --noinput
+else
+  echo "Skipping automatic migrations during build (RUN_MIGRATIONS_ON_BUILD != true)."
+fi
```
- **Implications**:
  - `pip install` and `collectstatic` still run on every Render build.
  - Deployments never silently apply migrations to staging or production.
  - Startup (`gunicorn`) does not depend on `migrate` running in `build.sh`, provided approved migrations are run explicitly before traffic exercises new schema (`billing.0004` / `billing.0005`).
  - **Bootstrap note**: If `build.sh` is updated in the release commit, Render will use the updated `build.sh` on that deploy and skip `migrate` automatically!

---

## 4. Migration Recovery Readiness & PITR Status
- **Target Staging DB**: `neondb_staging` (`identity_fingerprint: "6f4741bdaaf4"`).
- **Production DB (Untouched)**: `neondb` (`identity_fingerprint: "1f2263fa6ab9"`).
- **PITR Verification Status**: **NOT VERIFIED** — Neither `NEON_API_KEY`, `neonctl`, nor `pg_dump` is available in this local environment. Before authorizing staging migrations, please verify/create a branch restore point or confirm PITR window in the **Neon Console** for `neondb_staging`.
- **Staging Migration Procedure (Once Approved)**:
  1. Confirm Neon Console snapshot/PITR for `neondb_staging` (`6f4741bdaaf4`).
  2. Run `.\venv\Scripts\python.exe manage.py migrate billing --noinput` (or via Render shell on `vouch-u3u7.onrender.com`).
  3. Verify `showmigrations billing` shows `0001`–`0005` all `[X]` and `InvoiceSequence` exists.
- **Rollback Procedure**:
  - Restore `neondb_staging` via Neon Console PITR/branch snapshot, or run `manage.py migrate billing 0003` only if no `0004`/`0005` rows were created (prefer Neon snapshot restore).

---

## 5. Exact Proposed Commands for Next Approved Round
*(Using Option A — isolated worktree off `origin/main` `3297ba6` + `build.sh` opt-in guard):*
1. `git worktree add ../Vouch-razorpay-release -b release/razorpay-round3 3297ba6f075adef053aa44d07983597b84fcc1eb`
2. Copy the 9 approved files (+ patched `build.sh` if approved) into `../Vouch-razorpay-release`, run `git diff --cached --check`, commit, and push `origin release/razorpay-round3`.
3. Deploy `release/razorpay-round3` to Render staging (`vouch-u3u7.onrender.com`) — `build.sh` skips `migrate` (`RUN_MIGRATIONS_ON_BUILD != true`).
4. Verify `/api/v1/health/environment/` shows the exact release SHA and `neondb_staging` (`6f4741bdaaf4`), with `billing.0004` & `0005` still pending.
5. Obtain separate human approval -> run `manage.py migrate billing --noinput` on `neondb_staging`.
