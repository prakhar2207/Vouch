# CA PWA, Revocation & Isolation Audit

- **Role Resolution Fix:** [useRole.ts](file:///C:/Users/prakh/OneDrive/Desktop/projects/B2B-ca-phase1/frontend/src/hooks/useRole.ts) uses `useOptionalCompany()` from [CompanyContext.tsx](file:///C:/Users/prakh/OneDrive/Desktop/projects/B2B-ca-phase1/frontend/src/context/CompanyContext.tsx) so company-specific roles take precedence over global `user.role`.
- **Online-Only CA Workspace:** [clients/[engagementId]/page.tsx](file:///C:/Users/prakh/OneDrive/Desktop/projects/B2B-ca-phase1/frontend/src/app/ca/clients/%5BengagementId%5D/page.tsx) clears `overview`, `tabData`, and `error` synchronously on `engagementId` change and never persists CA client data or tax workpapers into `offlineDb`.
- **Frontend Verification:** `npx tsc --noEmit` (`0` errors) and `npm test` (`87/87` tests passed across `13` suites, including `offline-sync.test.ts` and `stage1_2_security.test.ts`).
