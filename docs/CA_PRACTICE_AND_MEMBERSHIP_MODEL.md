# CA Practice & Membership Model (Phase 1)

## 1. `CAPractice`

Represents either an `INDIVIDUAL` practitioner workspace or a multi-member `CA_FIRM`.

- **Creation Gate:** Only an active, verified CA (`CAStatusService.is_verified_ca(user) == True`) can create a practice.
- **FRN Honesty:** Entering a Firm Registration Number (`firm_registration_number`) stores `frn_verification_status = 'UNVERIFIED'` unless verified through a formal process.
- **Lifecycle:** `DRAFT`, `ACTIVE`, `SUSPENDED`, `ARCHIVED`. Only `PRACTICE_OWNER` can archive a practice.

## 2. `CAPracticeMembership`

Links verified CAs to a `CAPractice` with roles:
- `PRACTICE_OWNER`
- `PRACTICE_ADMIN`
- `CA_MEMBER`

### Constraints & Safety
- Partial `UniqueConstraint` (`uniq_active_or_invited_ca_membership`) prevents duplicate `INVITED` or `ACTIVE` memberships for the same `(practice, user)` pair.
- Only users with an active verified `CAProfile` can be invited or accept an invitation.
- Invitation acceptance (`CAMembershipService.respond_to_invitation`) uses `select_for_update()` inside `transaction.atomic()` to prevent replay or race conditions.
