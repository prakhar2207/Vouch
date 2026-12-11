# CA Performance Test Report

- **Test:** `CAPhase3To7CertificationTestSuite.test_5_portfolio_and_dashboard_performance_100_clients` ([test_phase3_to_7.py](file:///C:/Users/prakh/OneDrive/Desktop/projects/B2B-ca-phase1/apps/ca_practice/test_phase3_to_7.py))
- **Dataset:** `101` active `CAClientEngagement` records with scopes and individual CA assignments.
- **Measured Result:** `GET /api/v1/ca/clients/?page_size=20` + `GET /api/v1/ca/dashboard/` executed **`38` SQL queries in `60.8ms`** (SQLite test DB).
- **Note:** 500-client and 1,000-client PostgreSQL benchmarks have not yet been executed on live PostgreSQL.
