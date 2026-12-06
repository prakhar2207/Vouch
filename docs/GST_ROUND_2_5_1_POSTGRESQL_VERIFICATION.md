# SriLekh GST — Round 2.5.1 PostgreSQL Verification

**Branch:** `feat/gst-unified-workspace`  
**Feature Commit (pre-docs):** `1504ec4315c890120a1e82e358f02d9bc400d170`  
**Baseline (`origin/main`):** `d0149d830881b17ecebe078691b6b6e63c62324d`  
**Date:** 2026-12-06  
**PostgreSQL Verification Status:** **NOT VERIFIED**

---

## 1. Repository State Verification (Phase 1 — PASS)

- `git fetch origin` completed.
- `HEAD` = `1504ec4315c890120a1e82e358f02d9bc400d170`.
- `origin/main` = `d0149d830881b17ecebe078691b6b6e63c62324d`.
- Working tree in `B2B-gst-unified` is clean; diff `origin/main..HEAD` touches 20 GST-only files (`apps/gst/*`, `docs/*`, `frontend/src/app/dashboard/page.tsx`, `frontend/src/app/gst/*`, `frontend/src/components/DashboardLayout.tsx`, `frontend/src/components/gst/*`, `frontend/src/lib/api/gst.ts`). Zero unrelated Razorpay, billing, Books Health, Notifications, or EDI changes.

---

## 2. PostgreSQL Environment Availability (Phase 2 — NOT VERIFIED)

An isolated PostgreSQL test database could **not** be provisioned or accessed in this local environment:

1. **Local PostgreSQL binaries/service:** `psql`, `pg_ctl`, `postgres`, and `pg_isready` are not installed (`where.exe` returned none; `Get-Service *postgres*` returned none; `C:\Program Files\PostgreSQL` does not exist).
2. **Docker Desktop:** `docker.exe` is installed, but `com.docker.service` and `docker-desktop` WSL2 are `Stopped`, and the Docker Linux engine named pipe (`//./pipe/dockerDesktopLinuxEngine`) could not start in this session.
3. **Environment `.env` check:** Only `DATABASE_URL` pointing to `ep-silent-feather-b34egg28-pooler.c-4.ap-southeast-1.aws.neon.tech/neondb_staging?sslmode=require` is present. No `TESTING_DATABASE_URL` / `TEST_DATABASE_URL` is configured, and running `manage.py test` or destructive concurrency/rollback tests against an unauthorized shared Neon staging database is prohibited.

Per Round 2.5.1 policy, SQLite test passes are **not** substituted for PostgreSQL verification.

---

## 3. Migrations & Schema Compatibility (Phase 3 — NOT VERIFIED)

- **PostgreSQL fresh migration run (`migrate` / `manage.py test` on PostgreSQL):** **NOT VERIFIED** (no PostgreSQL instance available).
- **PostgreSQL constraint, index, and `DateTimeField`/`JSONField` runtime compatibility:** **NOT VERIFIED**.

---

## 4. Draft Persistence, Reset & Isolation on PostgreSQL (Phase 5 — NOT VERIFIED)

- **PostgreSQL persistence across separate connections, Reset to Books, period/registration/company isolation, and actor-linked `GSTAuditLog` checks:** **NOT VERIFIED** on PostgreSQL.
- *(Historical note: All 12/12 tests in `apps.gst.tests_unified_workspace` passed on SQLite in-memory at commit `1504ec4`, which does not prove PostgreSQL row-level locking or PostgreSQL transaction behavior.)*
