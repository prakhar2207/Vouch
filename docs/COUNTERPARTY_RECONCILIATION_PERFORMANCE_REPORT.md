# Counterparty Reconciliation Performance Report

**Test Method:** `CounterpartyStatementEndToEndTests.test_matching_performance_100_1000_5000_rows` (`CaptureQueriesContext` + `time.perf_counter()`).

## Measured Matching Engine Results (SQLite In-Memory)
| Dataset Size (Ext + Int) | Matched Groups | Wall-Clock Runtime | SQL Queries Executed |
|---|---|---|---|
| 100 + 100 transactions | 100 | **0.1358 s** | **17** |
| 1,000 + 1,000 transactions | 1,000 | **1.6812 s** | **19** |
| 5,000 + 5,000 transactions | 5,000 | **8.9031 s** | **35** |

## Observations
- Query count scales in `O(1)` batches (`bulk_create` with `batch_size=500`/`1000` and pre-indexed `defaultdict` lookups in Python) with zero N+1 queries.
- Database indexes created on `(reconciliation, normalized_reference)`, `(reconciliation, canonical_signed_amount)`, `(reconciliation, is_excluded, transaction_date)`, and `(company, file_hash)`.
