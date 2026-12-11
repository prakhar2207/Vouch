# CA Workspace Routing & Permission Design (Phase 1)

## 1. Backend API Surface (`/api/v1/ca/`)

| Endpoint | Permission | Purpose |
|---|---|---|
| `GET /api/v1/ca/context/` | `IsAuthenticated` | Returns CA profile, verification, practice count, and `recommended_route` |
| `GET/POST/PATCH /api/v1/ca/profile/` | `IsAuthenticated` | View or submit/update CA verification application |
| `GET /api/v1/ca/profile/evidence/` | `IsAuthenticated` | Authenticated download of own evidence file |
| `GET /api/v1/ca/verification-history/` | `IsAuthenticated` | Own immutable `CAVerificationRecord` list |
| `GET /api/v1/ca/admin/verifications/` | `IsPlatformCAReviewer` | Reviewer queue |
| `POST /api/v1/ca/admin/verifications/<id>/review/` | `IsPlatformCAReviewer` | Approve, reject, suspend, reinstate, or request info |
| `GET /api/v1/ca/admin/verifications/<id>/evidence/` | `IsPlatformCAReviewer` | Authenticated evidence download for reviewer |
| `GET/POST /api/v1/ca/practices/` | `IsVerifiedCA` | List active practices or create a new practice |
| `GET/PATCH /api/v1/ca/practices/<id>/` | `IsVerifiedCA` + Member/Admin | View or update practice details |
| `POST /api/v1/ca/practices/<id>/archive/` | `IsVerifiedCA` + `PRACTICE_OWNER` | Archive practice |
| `GET/POST /api/v1/ca/practices/<id>/members/` | `IsVerifiedCA` + Member/Admin | List members or invite verified CA |
| `DELETE /api/v1/ca/practices/<id>/members/<mid>/` | `IsVerifiedCA` + Admin/Owner | Remove member |
| `GET /api/v1/ca/invitations/` | `IsAuthenticated` | List pending invitations |
| `POST /api/v1/ca/invitations/<id>/respond/` | `IsAuthenticated` | Accept/decline invitation |
| `GET/PATCH /api/v1/ca/preferences/` | `IsVerifiedCA` | Manage `CAWorkspacePreference` |
| `GET /api/v1/ca/activity-logs/` | `IsVerifiedCA` | View immutable `CAActivityLog` |

## 2. Frontend Workspace (`/ca/*`)

Dedicated `CALayout` (`frontend/src/components/ca/CALayout.tsx`) is completely decoupled from `DashboardLayout` and does not require an active `Company` context.
