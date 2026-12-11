# SriLekh GST — Round 2.5.1 Concurrency Test Evidence

**Branch:** `feat/gst-unified-workspace`  
**Feature Commit (pre-docs):** `1504ec4315c890120a1e82e358f02d9bc400d170`  
**PostgreSQL Concurrency Verification Status:** **NOT VERIFIED**

---

## Summary

`GSTR3BDraftSaveAPIView` (`apps/gst/views.py`) uses `transaction.atomic()`, `GSTReturnWorkspace.objects.select_for_update()`, and `expected_updated_at` (`HTTP 409 Conflict`) alongside `GSTAuditService.log_action`.

Because no isolated PostgreSQL test server is available locally (`psql`/`postgres` absent, Docker Linux engine stopped, and no `TESTING_DATABASE_URL` configured), real multi-connection PostgreSQL concurrency testing could **not** be executed.

---

## Mandatory Concurrency Scenarios Status

| Scenario | Description | PostgreSQL Status | Notes |
|---|---|---|---|
| **Scenario A** | Two simultaneous saves with `select_for_update()` & `expected_updated_at` (`409 Conflict`) | **NOT VERIFIED** | Requires real PostgreSQL separate connections/transactions. (Single-connection OCC check passed on SQLite in `test_optimistic_concurrency_conflict_409`.) |
| **Scenario B** | Concurrent first-time draft creation (`get_or_create_workspace`) | **NOT VERIFIED** | Requires PostgreSQL `UniqueConstraint` + concurrent `READ COMMITTED` race testing. |
| **Scenario C** | Concurrent saves for different registrations in same company | **NOT VERIFIED** | Requires PostgreSQL row-level lock isolation verification. |
| **Scenario D** | Concurrent saves for different companies | **NOT VERIFIED** | Requires PostgreSQL multi-connection verification. |
| **Scenario E** | Forced exception rollback after draft update starts | **NOT VERIFIED** | Requires PostgreSQL transaction rollback verification. |
| **Scenario F** | Audit integrity (`GSTR3B_DRAFT_SAVED` / `GSTR3B_DRAFT_RESET` absent on rollback) | **NOT VERIFIED** | Requires PostgreSQL rollback verification. |
