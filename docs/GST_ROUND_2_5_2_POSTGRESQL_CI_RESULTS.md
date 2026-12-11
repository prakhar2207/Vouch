# SriLekh GST — Round 2.5.2 Isolated PostgreSQL CI Results

**Repository:** `prakhar2207/Vouch`  
**Branch:** `feat/gst-unified-workspace`  
**Verified Commit SHA:** `9d0902264c1141ab66b2685f3f11fa5506f35181`  
**Baseline (`origin/main`):** `d0149d830881b17ecebe078691b6b6e63c62324d`  
**Workflow Name:** `Stage Verification CI (Security, PG18 DR, Redis/Celery & Android AAB)`  
**Workflow Run ID:** `47660241387`  
**PostgreSQL Job ID:** `146115882942` (`GST Unified Workspace & Concurrency (PG16)`) — **SUCCESS**

---

## 1. Isolated PostgreSQL CI Environment

- **Service Container:** `postgres:16-alpine` (`PostgreSQL 16.16 on x86_64-pc-linux-musl, compiled by gcc (Alpine 15.2.0) 15.2.0, 64-bit`)
- **CI Database & Credentials:** Ephemeral container DB `gst_ci_test` (`127.0.0.1:5432`) with ephemeral CI user `gst_ci_user` (never production or shared Neon staging).
- **Django Test Database:** `test_gst_ci_test` (`CI_TEST_DB_ENGINE: django.db.backends.postgresql`).
- **Non-SQLite Guard:** Both CI pre-flight (`assert "postgresql" in engine`) and `GSTRound252PostgresConcurrencyTests.setUp` (`REQUIRE_POSTGRES_CONCURRENCY_TESTS=1`) enforced `connection.vendor == "postgresql"`.

---

## 2. Migration & System Check Results (PostgreSQL 16.16)

- `python manage.py check`: `System check identified no issues (0 silenced).`
- `python manage.py makemigrations --check --dry-run`: `No changes detected`
- `python manage.py migrate --noinput`: All migrations across `accounting`, `accounts`, `admin`, `analytics`, `audit`, `auth`, `billing`, `companies`, `contenttypes`, `documents`, `gst` (`0001_initial` through `0026_protect_attribution_audit_log`), `inventory`, `ledgers`, `notifications`, `payments`, `protocol`, `sessions`, `token_blacklist` applied cleanly with zero errors or constraint conflicts.

---

## 3. GST Suite Execution on PostgreSQL 16.16

Command executed in CI job `146115882942`:
```bash
python manage.py test \
  apps.gst.tests_unified_workspace \
  apps.gst.tests_round2_4_7_gstr2b_sync \
  apps.gst.tests_round2_compliance \
  apps.gst.tests_round2_5_2_pg_concurrency \
  --verbosity=2
```

- **Total Tests Run:** **42**
- **Passed:** **42** (`Ran 42 tests in 33.438s — OK`)
- **Failed:** **0**
- **Errors:** **0**

### Sibling CI Jobs in Run `47660241387`
- `Backend Audit, PG18 Binary DR & Redis/Celery Worker` (`146115882636`): **SUCCESS**
- `Frontend Audit/Tests & Unsigned Android AAB/APK Compile` (`146115882968`): Failed at `npm audit --omit=dev` due to pre-existing transitive advisories in `package-lock.json` (`dompurify <=3.4.18`, `minimatch 11.0.6 - 11.0.9`), unrelated to GST Unified Workspace.
- *(Historical Round 2.5 frontend checks on GST changes: `npx tsc --noEmit` PASS, `npm test` `66/66` PASS, `npm run build` `61/61` pages PASS.)*

---

## 4. Integrity Suite Baseline Classification (Preserved from Round 2.5.1)

- `apps.gst.tests_round2_5_17_integrity` was compared between `d0149d8` (`origin/main`) and `1504ec4` (`feat/gst-unified-workspace`) in Round 2.5.1: identical `25/31` pass, `6` pre-existing failures on both commits, none caused or worsened by this branch.
