# CA Performance Final Verification

- **Measured Test (`CAPhase3To7CertificationTestSuite.test_5_portfolio_and_dashboard_performance_100_clients`):**
  - **Dataset:** `101` active `CAClientEngagement` records with `CAEngagementScope` and `CAEngagementMemberAssignment`.
  - **Endpoints:** `GET /api/v1/ca/clients/?page_size=20` + `GET /api/v1/ca/dashboard/`
  - **Latest Measured Output (SQLite test DB):** `38` SQL queries in `103.3ms` (`60.8ms` on prior run).
- **Limitations:** 500-client / 1,000-client PostgreSQL benchmarks are **NOT VERIFIED** because no live PostgreSQL instance/Docker daemon is running in this workstation environment.
