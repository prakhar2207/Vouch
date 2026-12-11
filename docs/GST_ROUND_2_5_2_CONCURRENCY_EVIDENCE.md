# SriLekh GST — Round 2.5.2 PostgreSQL Concurrency & Persistence Evidence

**Workflow Run ID:** `47660241387` | **Job ID:** `146115882942`  
**Commit SHA:** `9d0902264c1141ab66b2685f3f11fa5506f35181`  
**Test Suite:** `apps/gst/tests_round2_5_2_pg_concurrency.py` (`TransactionTestCase` + `threading.Barrier` + isolated per-thread DB connections)  
**PostgreSQL Backend:** `PostgreSQL 16.16` (`django.db.backends.postgresql`, `test_gst_ci_test`)

---

## Mandatory Scenarios A–F & Phase 5 Results

| Scenario / Check | Test Method | Observed CI Result on PG 16.16 |
|---|---|---|
| **Scenario A** — Simultaneous updates to one draft | `test_scenario_a_simultaneous_saves_one_succeeds_one_409` | **PASS** — One thread received HTTP `200`, the other received HTTP `409 Conflict` (`86.74ms` / `88.92ms`); final DB value matched winner with zero lost updates. |
| **Scenario B** — Concurrent first-time draft creation | `test_scenario_b_concurrent_first_time_draft_creation_no_duplicates` | **PASS** — Both threads synchronized at `threading.Barrier(2)`; `GSTReturnWorkspace` row count verified as `1` (no duplicate drafts). |
| **Scenario C** — Concurrent updates for different GST registrations | `test_scenario_c_concurrent_saves_different_registrations_isolated` | **PASS** — Both registrations (`reg1`, `reg2`) returned HTTP `200` and retained independent overrides (`111.0` vs `222.0`). |
| **Scenario D** — Concurrent updates for different companies | `test_scenario_d_concurrent_saves_different_companies_isolated` | **PASS** — Both companies returned HTTP `200` with complete tenant isolation (`333.0` vs `444.0`). |
| **Scenario E & F** — Transaction rollback & audit consistency | `test_scenario_e_and_f_rollback_leaves_no_mutation_and_no_audit_log` | **PASS** — Simulated failure during `ws.save()` returned HTTP `500`, rolled back draft mutation (`25.0` preserved), and left `GSTAuditLog` count unchanged. |
| **Phase 5** — Persistence across connections, Reset to Books, period/registration/company isolation, invalid overrides & actor audit logs | `test_phase5_persistence_reset_isolation_and_authz_on_postgres` | **PASS** — Fresh connection read (`200`), period isolation (`0.0` in `112026`), invalid override (`400`, no partial mutation), invalid registration (`404`), cross-company access (`403`), Reset to Books (`200`), and actor-linked `GSTR3B_DRAFT_SAVED` / `GSTR3B_DRAFT_RESET` logs verified. |
