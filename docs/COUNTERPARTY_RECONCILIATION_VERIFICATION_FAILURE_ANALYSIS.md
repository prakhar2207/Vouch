# Counterparty Reconciliation — Verification Failure Analysis

Analysis of the three prior exit-code-1 tasks from Phase 1.3:

1. **Git HEAD, Remote & GitHub Actions Inspection (`task-68682` — Exit Code `1`)**
   - **Command:** `git branch -a; ...; gh run list --branch feat/counterparty-statement-reconciliation --limit 5`
   - **Cause:** `gh` CLI is not installed on the local Windows host (`gh : The term 'gh' is not recognized`). Git branch/HEAD/worktree inspection succeeded; only the trailing `gh` invocation exited `1`.
   - **Resolution:** Replaced with direct GitHub REST API calls (`Invoke-RestMethod`), verified clean (`task-68938` exit code `0`).

2. **Statement Reconciliation + Upload Security Tests (`task-68908` — Exit Code `1`)**
   - **Command:** `python manage.py test apps.accounting.tests_statement_reconciliation apps.accounting.tests_upload_security --keepdb -v 2 2>&1 | Select-Object -Last 35`
   - **Cause:** All 7 tests in `tests_statement_reconciliation` passed; 1 pre-existing test in `apps.accounting.tests_upload_security` (`test_gstr2b_excel_and_universal_xlsx_happy_paths_and_malformed_error_sanitization`) failed with `AssertionError: 403 != 400` on `/api/v1/gst/itc/upload-2b/` due to pre-existing subscription entitlement gating on `origin/main`.

3. **Migration Check & Final Statement Reconciliation Suite (`task-68925` — Exit Code `1`)**
   - **Command:** `python manage.py makemigrations --check --dry-run; ...; python manage.py test apps.accounting.tests_statement_reconciliation --keepdb -v 2 2>&1 | Select-Object -Last 20`
   - **Cause:** Both `makemigrations --check --dry-run` (`No changes detected`) and `tests_statement_reconciliation` (`Ran 7 tests in 17.130s — OK`) actually succeeded, but PowerShell 5.1's `2>&1 | Select-Object -Last 20` converted Python stderr warnings into PowerShell `NativeCommandError` records, causing a non-zero wrapper exit code.
   - **Resolution:** Re-ran both commands without `2>&1 | Select-Object` (`task-68949`: `MAKEMIGRATIONS_EXIT=0`; `task-68965`: `FINAL_TEST_EXIT=0`; and PG18 CI `151574760020`: `conclusion=success`).
