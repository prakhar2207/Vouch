# CA Identity & Verification Architecture (Phase 1)

## 1. Separation from Business Roles

In SriLekh, `UserCompany.role == 'CA'` grants company-level accounting permissions inside a single business tenant. Phase 1 introduces `CAProfile` (`OneToOneField` to `accounts.User`) as an independent, platform-level professional identity.

- Holding `UserCompany(role='CA')` does **not** grant verified CA workspace privileges.
- Holding a verified `CAProfile` does **not** grant access to any `Company` tenant.

## 2. Verification State Machine

`CAProfile.verification_status` is strictly read-only in `CAProfileSerializer` and can only transition via `CAVerificationService`:

- `PENDING_VERIFICATION` → `VERIFIED` (via `APPROVED` by `IsPlatformCAReviewer`)
- `PENDING_VERIFICATION` → `VERIFICATION_REJECTED` (via `REJECTED` with mandatory reason)
- `VERIFIED` → `SUSPENDED` (via `SUSPENDED` with mandatory reason)
- `SUSPENDED` → `VERIFIED` (via `REINSTATED`)
- `VERIFIED` → `VERIFICATION_EXPIRED` (via `EXPIRED` or when `reverification_due_at < now()`)

### Security Controls
- Self-approval is explicitly blocked (`reviewer.id == profile.user_id` raises `PermissionDenied`, even if the applicant has `is_staff=True`).
- Verification evidence files are stored privately and served only through authenticated endpoints (`/api/v1/ca/profile/evidence/` for the owner and `/api/v1/ca/admin/verifications/<profile_id>/evidence/` for `IsPlatformCAReviewer`).
- Every decision appends an immutable `CAVerificationRecord` and a hash-chained `CAActivityLog`.
