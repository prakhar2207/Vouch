# CA Phase 7: Security & Certification Report

- **P0 Findings Resolved:**
  1. Django 6.1 `CheckConstraint(condition=...)` boot blocker in `apps/notifications/models.py` fixed.
  2. Restricted tax workspace endpoints block business owners, accountants, `UserCompany(role='CA')`, unverified/suspended/expired CAs, unassigned practice CAs, and superusers without verified CA engagement (`403 Forbidden`).
  3. Immediate server-side revocation invalidates engagement, member assignments, and pending invitations atomically.
- **P1 Findings Resolved:**
  1. `useRole.ts` now resolves company-specific role via `useOptionalCompany()` before falling back to global `user.role`.
  2. `BreakGlassAccessRecord` added for audited, time-bounded platform administration.
  3. CA Client Workspace (`/ca/clients/[engagementId]`) clears previous client state synchronously on client switch and operates online-only (never writes CA data to `offlineDb`).
- **Remaining Gap:** Live PostgreSQL constraint/concurrency execution has not been run yet in this worktree session (SQLite tests only).
