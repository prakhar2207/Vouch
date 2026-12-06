# SriLekh GST — Round 2.5.1 Baseline vs. Feature Integrity-Suite Comparison

**Suite:** `apps.gst.tests_round2_5_17_integrity` (31 tests)  
**Test DB Engine:** SQLite in-memory (`file:memorydb_default?mode=memory&cache=shared`) — used solely for deterministic baseline vs. feature diffing.  
**Baseline Commit (`origin/main`):** `d0149d830881b17ecebe078691b6b6e63c62324d` (isolated worktree `B2B-baseline-check`)  
**Feature Commit (`feat/gst-unified-workspace`):** `1504ec4315c890120a1e82e358f02d9bc400d170` (`B2B-gst-unified`)

---

## 1. Execution Summary

| Commit | Tests Run | Passed | Failed | Errors | Duration |
|---|---|---|---|---|---|
| `d0149d8` (`origin/main` baseline) | 31 | 25 | 6 | 0 | 17.291s |
| `1504ec4` (`feat/gst-unified-workspace`) | 31 | 25 | 6 | 0 | 16.450s |

---

## 2. Side-by-Side Comparison of the 6 Failing Tests

Every failing test, line number, and assertion error on `feat/gst-unified-workspace` (`1504ec4`) is **100% identical** to `origin/main` (`d0149d8`):

| # | Test Case (`GSTRound2517IntegrityTests`) | Baseline `d0149d8` Output | Feature `1504ec4` Output | Caused/Worsened by Feature Branch? |
|---|---|---|---|---|
| 1 | `test_filing_prevents_duplicate_filing_when_already_filed` (`line 584`) | `AssertionError: 'SUBMISSION_REJECTED' != 'ALREADY_FILED'` | `AssertionError: 'SUBMISSION_REJECTED' != 'ALREADY_FILED'` | **No** (pre-existing) |
| 2 | `test_filing_rejects_synthetic_arn_and_requires_genuine_arn` (`line 464`) | `AssertionError: unexpectedly None` (`record` is `None`) | `AssertionError: unexpectedly None` (`record` is `None`) | **No** (pre-existing) |
| 3 | `test_filing_status_failed_on_provider_rejection` (`line 493`) | `AssertionError: unexpectedly None` (`record` is `None`) | `AssertionError: unexpectedly None` (`record` is `None`) | **No** (pre-existing) |
| 4 | `test_filing_status_reconciliation_required_on_timeout` (`line 523`) | `AssertionError: unexpectedly None` (`record` is `None`) | `AssertionError: unexpectedly None` (`record` is `None`) | **No** (pre-existing) |
| 5 | `test_filing_success_persists_genuine_government_arn` (`line 557`) | `AssertionError: unexpectedly None` (`record` is `None`) | `AssertionError: unexpectedly None` (`record` is `None`) | **No** (pre-existing) |
| 6 | `test_preflight_gateway_configured_false_when_invalid_url` (`line 648`) | `AssertionError: True is not false` (`pf["gateway_configured"]`) | `AssertionError: True is not false` (`pf["gateway_configured"]`) | **No** (pre-existing) |

---

## 3. Conclusion

The 6 failures in `apps.gst.tests_round2_5_17_integrity` are **genuinely pre-existing baseline failures** already present in `origin/main` (`d0149d8`). None of them were introduced or worsened by `feat/gst-unified-workspace`.
