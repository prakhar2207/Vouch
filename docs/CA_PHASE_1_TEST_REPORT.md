# CA Phase 1 Test Report

## 1. Backend Test Execution (`apps.ca_practice` & `apps.accounts`)

- **Command:** `manage.py test apps.ca_practice apps.accounts --verbosity=1` (isolated SQLite test DB)
- **Result:** `Ran 52 tests in 59.351s — OK (skipped=1)`
  - `apps.ca_practice`: **15/15 passed** (0 failures, 0 errors, 0 skipped)
  - `apps.accounts`: **36/37 passed, 1 skipped** (0 failures, 0 errors)
- **System Check:** `System check identified no issues (0 silenced).`

### Phase 1 Test Coverage (`apps/ca_practice/tests.py`)
- Unauthenticated access blocked (`401`) on CA endpoints.
- Client-supplied `verification_status: 'VERIFIED'` spoof ignored (`PENDING_VERIFICATION` enforced).
- ICAI 6-digit format validation and uniqueness enforcement.
- Multipart evidence upload + authenticated download.
- Self-approval blocked (`403`) even if applicant has `is_staff=True`.
- Rejection requires reason and creates immutable `CAVerificationRecord`.
- Suspension and `reverification_due_at` expiry immediately revoke `IsVerifiedCA` access.
- Pending CA blocked (`403`) from creating practices.
- Verified CA can create `INDIVIDUAL` and `CA_FIRM` practices; FRN defaults to `UNVERIFIED`.
- Only `PRACTICE_OWNER` can archive a practice (`PRACTICE_ADMIN` blocked with `403`).
- Non-CA/unverified users cannot be invited to practices.
- Invitation acceptance is replay-safe and cross-user protected.
- `CAActivityLog` immutability enforced (`PermissionDenied` on update/delete).
- Existing business owner (`Company` / `UserCompany`) workflows unaffected; verified CA has zero access to unrelated companies.

## 2. Frontend TypeScript & Unit Tests

- **TypeScript (`npx tsc --noEmit`):** Exited with code `0` (0 errors).
- **Frontend Test Suite (`npm test`):** **87/87 tests passed**, 13 suites, 0 failures, 0 skipped.
