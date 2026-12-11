# CA PostgreSQL Final Certification

- **Status:** **BLOCKED / NOT VERIFIED** on live PostgreSQL in this workstation environment.
- **Environment Check:**
  - `psql` / `pg_ctl`: Not installed locally.
  - `docker.exe`: Installed, but Docker Desktop daemon is not running (`npipe:////./pipe/dockerDesktopLinuxEngine` unavailable).
  - `neondb_staging`: Configured in `B2B/.env`, **intentionally not mutated** per safety directive.
  - `neondb` (Production): Strictly prohibited.
- **SQLite Execution Evidence:** All `29` `apps.ca_practice` tests (`tests.py`, `test_phase2_engagements.py`, `test_phase3_to_7.py`, `test_phase8_audit.py`) passed on SQLite (`Ran 29 tests in 99.487s — OK`, `System check identified no issues`).
- **Certification Gate:** PostgreSQL certification remains a **mandatory prerequisite** before any merge to `main`. Run `manage.py migrate ca_practice` and `manage.py test apps.ca_practice` against an isolated PostgreSQL 16 instance when Docker/PostgreSQL is available.
