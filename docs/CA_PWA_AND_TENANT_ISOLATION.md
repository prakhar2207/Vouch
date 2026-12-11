# CA PWA & Tenant Isolation Report

- **Company-Specific Role Resolution:** Fixed `useRole.ts` + `CompanyContext.tsx` (`useOptionalCompany`) so company-specific roles take precedence over global `user.role`.
- **Online-Only CA Client Workspace:** `/ca/clients/[engagementId]` fetches authoritative data online via `/api/v1/ca/clients/<id>/...`, clears `overview`, `tabData`, and `error` synchronously on client switch, and never stores CA client records or restricted tax workpapers in `offlineDb`.
- **Business PWA Unchanged:** Existing `offlineDb` and `sync-worker` tests continue passing (`87/87` frontend tests passing).
