# CA Client Switching & Context Security (Phase 2)

## Client-Switching Workflow

```mermaid
sequenceDiagram
    participant CA as CA User
    participant UI as CALayout + CAClientWorkspacePage
    participant API as CADelegatedAccessService

    CA->>UI: Select Client B in Client Switcher
    UI->>UI: Clear overview, tabData, and error state immediately
    UI->>API: GET /api/v1/ca/clients/{eng_B_id}/overview/
    API->>API: Revalidate CAProfile, Practice, Membership, Engagement B, Assignment, Scope
    API-->>UI: Return Client B summary & approved scope
```

## Security Guarantees
- Client data for `/ca/clients/[engagementId]` is fetched online-only and never stored in the business PWA `offlineDb` outbox.
- Selecting a new engagement clears `overview`, `tabData`, and `error` synchronously before issuing the new API request.
- Switching or guessing an unauthorized `engagement_id` or `voucher_id` from another company returns `403 Forbidden` or `404 Not Found` and logs `ACCESS_DENIED`.
