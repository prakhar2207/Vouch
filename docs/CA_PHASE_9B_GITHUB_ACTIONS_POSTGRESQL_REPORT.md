# CA Phase 9B — GitHub Actions PostgreSQL 16 Report

- **Workflow File:** [.github/workflows/ca-postgresql-certification.yml](file:///C:/Users/prakh/OneDrive/Desktop/projects/B2B-ca-phase1/.github/workflows/ca-postgresql-certification.yml)
- **Job Name:** `CA PostgreSQL 16 Certification`
- **Branch:** `feat/ca-practice-workspace-complete`
- **Workflow Run ID:** **NOT EXECUTED / BLOCKED** *(branch is local-only per non-push constraint; `gh` CLI is not installed locally)*
- **Key CI Configuration Verified:**
  - `services.postgres`: `image: postgres:16`, `POSTGRES_USER: srilekh_test`, `POSTGRES_DB: srilekh_ca_test`, health-checked via `pg_isready`.
  - **Silent SQLite Fallback Guard:** Inspecting `config/settings.py` (lines 213–231) revealed that `manage.py test` overrides `DATABASE_URL` to SQLite unless `TESTING_DATABASE_URL` or `USE_POSTGRES_TEST=1` is set. The workflow sets `DATABASE_URL`, `TESTING_DATABASE_URL`, AND `USE_POSTGRES_TEST='1'` plus a fail-fast assertion checking `connection.vendor == 'postgresql'`, `db_name == 'srilekh_ca_test'`, `SHOW server_version` starting with `16`, and non-Neon host.
  - **Skip-Guard:** Fails the CI job if any of the 6 `CAPhase9PostgreSQLConcurrencyTests` methods are skipped or missing.
