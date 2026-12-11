import re
import uuid
from datetime import timedelta
from typing import Optional, Dict, Any
from django.db import transaction, IntegrityError
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError, NotFound

from apps.accounts.models import User
from apps.companies.models import UserCompany
from apps.ca_practice.models import (
    CAProfile,
    CAVerificationRecord,
    CAPractice,
    CAPracticeMembership,
    CAWorkspacePreference,
    CAActivityLog,
)


def _log_ca_activity(
    *,
    actor: Optional[User],
    action: str,
    target_ca_profile: Optional[CAProfile] = None,
    practice: Optional[CAPractice] = None,
    status_before: str = "",
    status_after: str = "",
    reason: str = "",
    evidence_reference: str = "",
    metadata: Optional[Dict[str, Any]] = None,
):
    CAActivityLog.objects.create(
        actor=actor,
        target_ca_profile=target_ca_profile,
        practice=practice,
        action=action,
        status_before=status_before or "",
        status_after=status_after or "",
        reason=reason or "",
        evidence_reference=evidence_reference or "",
        metadata=metadata or {},
    )


class CAStatusService:
    """
    Centralized CA eligibility, practice status, and membership status service.
    Future phases (engagements, compliance, Form 26) must call this service rather than
    implementing disconnected role checks.
    """

    @classmethod
    def get_profile(cls, user: Optional[User]) -> Optional[CAProfile]:
        if not user or not user.is_authenticated:
            return None
        return CAProfile.objects.filter(user=user).select_related('verified_by').first()

    @classmethod
    def is_verified_ca(cls, user: Optional[User]) -> bool:
        profile = cls.get_profile(user)
        return bool(profile and profile.is_verified_and_active)

    @classmethod
    def get_active_memberships(cls, user: Optional[User]):
        if not cls.is_verified_ca(user):
            return CAPracticeMembership.objects.none()
        return (
            CAPracticeMembership.objects.filter(
                user=user,
                status='ACTIVE',
                practice__status='ACTIVE',
            )
            .select_related('practice', 'ca_profile')
            .order_by('-created_at')
        )

    @classmethod
    def is_active_practice_member(cls, user: Optional[User], practice: CAPractice) -> bool:
        if not cls.is_verified_ca(user) or not practice or practice.status != 'ACTIVE':
            return False
        return CAPracticeMembership.objects.filter(
            practice=practice,
            user=user,
            status='ACTIVE',
        ).exists()

    @classmethod
    def get_practice_role(cls, user: Optional[User], practice: CAPractice) -> Optional[str]:
        if not cls.is_verified_ca(user) or not practice:
            return None
        m = CAPracticeMembership.objects.filter(
            practice=practice,
            user=user,
            status='ACTIVE',
        ).first()
        return m.role if m else None

    @classmethod
    def get_ca_context(cls, user: User) -> Dict[str, Any]:
        profile = cls.get_profile(user)
        verified = bool(profile and profile.is_verified_and_active)
        active_memberships = list(cls.get_active_memberships(user)) if verified else []
        pending_invitations_count = (
            CAPracticeMembership.objects.filter(user=user, status='INVITED', practice__status='ACTIVE').count()
            if verified
            else 0
        )
        has_business_access = UserCompany.objects.filter(user=user, company__is_active=True).exists()

        if not profile:
            recommended_route = '/ca/onboarding'
        elif profile.verification_status in ('PENDING_VERIFICATION', 'VERIFICATION_REJECTED', 'VERIFICATION_EXPIRED', 'SUSPENDED'):
            recommended_route = '/ca/onboarding'
        elif verified and not active_memberships:
            recommended_route = '/ca/practice/new'
        else:
            recommended_route = '/ca'

        return {
            'has_ca_profile': bool(profile),
            'is_verified_ca': verified,
            'verification_status': profile.verification_status if profile else 'NOT_APPLIED',
            'active_practices_count': len(active_memberships),
            'pending_invitations_count': pending_invitations_count,
            'has_business_access': has_business_access,
            'recommended_route': recommended_route,
        }


class CAVerificationService:
    """
    Controls CA onboarding applications and platform-reviewer verification transitions.
    Users can NEVER approve or set their own verification status.
    """

    @classmethod
    def submit_application(cls, user: User, data: Dict[str, Any], evidence_file=None) -> CAProfile:
        icai_num = (data.get('icai_membership_number') or '').strip()
        if not re.fullmatch(r'\d{6}', icai_num):
            raise ValidationError({'icai_membership_number': 'ICAI Membership Number must be a 6-digit number.'})

        professional_name = (data.get('professional_name') or '').strip()
        if not professional_name:
            raise ValidationError({'professional_name': 'Professional name is required.'})

        with transaction.atomic():
            existing = CAProfile.objects.select_for_update().filter(user=user).first()
            if existing:
                if existing.verification_status == 'VERIFIED':
                    raise ValidationError('Your CA profile is already verified. Use profile update for contact details.')
                prev_status = existing.verification_status
                existing.professional_name = professional_name
                existing.icai_membership_number = icai_num
                existing.membership_category = data.get('membership_category', existing.membership_category)
                existing.cop_number = (data.get('cop_number') or '').strip()
                existing.cop_status = data.get('cop_status', existing.cop_status)
                existing.contact_email = (data.get('contact_email') or user.email).strip()
                existing.contact_phone = (data.get('contact_phone') or '').strip()
                existing.city = (data.get('city') or '').strip()
                existing.state = (data.get('state') or '').strip()
                existing.bio = (data.get('bio') or '').strip()
                existing.evidence_reference = (data.get('evidence_reference') or existing.evidence_reference).strip()
                if evidence_file is not None:
                    existing.evidence_file = evidence_file
                existing.verification_status = 'PENDING_VERIFICATION'
                existing.rejection_reason = ''
                existing.save()
                profile = existing
                action = 'EVIDENCE_UPDATED' if prev_status == 'PENDING_VERIFICATION' else 'APPLICATION_SUBMITTED'
            else:
                if CAProfile.objects.filter(icai_membership_number=icai_num).exists():
                    raise ValidationError({'icai_membership_number': 'This ICAI membership number is already registered.'})
                prev_status = ''
                profile = CAProfile.objects.create(
                    user=user,
                    professional_name=professional_name,
                    icai_membership_number=icai_num,
                    membership_category=data.get('membership_category', 'ACA'),
                    cop_number=(data.get('cop_number') or '').strip(),
                    cop_status=data.get('cop_status', 'NONE'),
                    contact_email=(data.get('contact_email') or user.email).strip(),
                    contact_phone=(data.get('contact_phone') or '').strip(),
                    city=(data.get('city') or '').strip(),
                    state=(data.get('state') or '').strip(),
                    bio=(data.get('bio') or '').strip(),
                    evidence_file=evidence_file,
                    evidence_reference=(data.get('evidence_reference') or '').strip(),
                    verification_status='PENDING_VERIFICATION',
                    verification_method='NOT_VERIFIED',
                )
                action = 'APPLICATION_SUBMITTED'

            CAVerificationRecord.objects.create(
                ca_profile=profile,
                ca_user=user,
                action=action,
                previous_status=prev_status,
                new_status=profile.verification_status,
                verification_method='MANUAL_EVIDENCE_REVIEW',
                evidence_reference=profile.evidence_reference or (profile.evidence_file.name if profile.evidence_file else ''),
                reason='CA verification application submitted for review.',
            )
            _log_ca_activity(
                actor=user,
                target_ca_profile=profile,
                action=action,
                status_before=prev_status,
                status_after=profile.verification_status,
                evidence_reference=profile.evidence_reference,
            )
            return profile

    @classmethod
    def review_application(
        cls,
        *,
        reviewer: User,
        profile_id,
        decision: str,
        reason: str = '',
        reverification_days: int = 365,
    ) -> CAProfile:
        if not reviewer or not (reviewer.is_staff or reviewer.is_superuser):
            raise PermissionDenied('Only authorized platform verification reviewers can review CA applications.')

        decision_upper = (decision or '').strip().upper()
        decision_map = {
            'APPROVED': 'VERIFIED',
            'REJECTED': 'VERIFICATION_REJECTED',
            'SUSPENDED': 'SUSPENDED',
            'REINSTATED': 'VERIFIED',
            'EXPIRED': 'VERIFICATION_EXPIRED',
            'MORE_INFO_REQUESTED': 'PENDING_VERIFICATION',
        }
        if decision_upper not in decision_map:
            raise ValidationError(f"Unsupported review decision: '{decision}'.")

        if decision_upper in ('REJECTED', 'SUSPENDED', 'MORE_INFO_REQUESTED') and not (reason or '').strip():
            raise ValidationError('A documented reason is required for rejection, suspension, or info requests.')

        with transaction.atomic():
            profile = CAProfile.objects.select_for_update().filter(id=profile_id).select_related('user').first()
            if not profile:
                raise NotFound('CA profile not found.')

            if profile.user_id == reviewer.id:
                raise PermissionDenied('Self-approval or self-review of CA verification is strictly prohibited.')

            prev_status = profile.verification_status
            new_status = decision_map[decision_upper]
            now = timezone.now()

            profile.verification_status = new_status
            profile.last_verification_check = now
            if decision_upper in ('APPROVED', 'REINSTATED'):
                profile.verification_method = 'MANUAL_EVIDENCE_REVIEW'
                profile.verification_date = now
                profile.verified_by = reviewer
                profile.reverification_due_at = now + timedelta(days=max(30, int(reverification_days or 365)))
                profile.rejection_reason = ''
                profile.suspension_reason = ''
            elif decision_upper == 'REJECTED':
                profile.rejection_reason = reason.strip()
            elif decision_upper == 'SUSPENDED':
                profile.suspension_reason = reason.strip()

            profile.save()

            CAVerificationRecord.objects.create(
                ca_profile=profile,
                ca_user=profile.user,
                action=decision_upper,
                previous_status=prev_status,
                new_status=new_status,
                reviewer=reviewer,
                verification_method='MANUAL_EVIDENCE_REVIEW',
                evidence_reference=profile.evidence_reference or (profile.evidence_file.name if profile.evidence_file else ''),
                reason=(reason or '').strip(),
                reverification_due_at=profile.reverification_due_at,
            )
            _log_ca_activity(
                actor=reviewer,
                target_ca_profile=profile,
                action=f'VERIFICATION_{decision_upper}',
                status_before=prev_status,
                status_after=new_status,
                reason=(reason or '').strip(),
                evidence_reference=profile.evidence_reference,
            )
            return profile


class CAPracticeService:
    """
    Manages CAPractice creation, updates, and archival for verified CAs.
    """

    @classmethod
    def _generate_practice_code(cls, name: str) -> str:
        slug = re.sub(r'[^A-Z0-9]+', '-', (name or 'CA').upper()).strip('-')[:16] or 'CA'
        for _ in range(10):
            candidate = f"PRAC-{slug}-{uuid.uuid4().hex[:5].upper()}"
            if not CAPractice.objects.filter(practice_code=candidate).exists():
                return candidate
        return f"PRAC-{uuid.uuid4().hex[:10].upper()}"

    @classmethod
    def create_practice(cls, user: User, data: Dict[str, Any]) -> CAPractice:
        profile = CAStatusService.get_profile(user)
        if not profile or not profile.is_verified_and_active:
            raise PermissionDenied('Only a verified, active CA can create and activate a CA practice.')

        name = (data.get('name') or '').strip()
        if not name:
            raise ValidationError({'name': 'Practice name is required.'})

        practice_type = (data.get('practice_type') or 'INDIVIDUAL').strip().upper()
        if practice_type not in ('INDIVIDUAL', 'CA_FIRM'):
            raise ValidationError({'practice_type': 'Practice type must be INDIVIDUAL or CA_FIRM.'})

        frn = (data.get('firm_registration_number') or '').strip()
        frn_status = 'UNVERIFIED' if frn else 'NOT_APPLICABLE'

        with transaction.atomic():
            if practice_type == 'INDIVIDUAL':
                if CAPractice.objects.select_for_update().filter(
                    owner=user, practice_type='INDIVIDUAL'
                ).exclude(status='ARCHIVED').exists():
                    raise ValidationError('You already have an active individual CA practice.')

            try:
                practice = CAPractice.objects.create(
                    name=name,
                    practice_code=cls._generate_practice_code(name),
                    practice_type=practice_type,
                    owner=user,
                    status='ACTIVE',
                    firm_registration_number=frn,
                    frn_verification_status=frn_status,
                    frn_evidence_reference=(data.get('frn_evidence_reference') or '').strip(),
                    contact_email=(data.get('contact_email') or profile.contact_email or user.email).strip(),
                    contact_phone=(data.get('contact_phone') or profile.contact_phone or '').strip(),
                    address=(data.get('address') or '').strip(),
                    city=(data.get('city') or profile.city or '').strip(),
                    state=(data.get('state') or profile.state or '').strip(),
                    timezone=(data.get('timezone') or 'Asia/Kolkata').strip(),
                )
            except IntegrityError as exc:
                raise ValidationError('Unable to create practice due to duplicate active individual practice constraint.') from exc

            CAPracticeMembership.objects.create(
                practice=practice,
                user=user,
                ca_profile=profile,
                role='PRACTICE_OWNER',
                status='ACTIVE',
                invited_by=user,
                accepted_at=timezone.now(),
            )
            CAWorkspacePreference.objects.get_or_create(
                user=user,
                defaults={'default_practice': practice},
            )
            _log_ca_activity(
                actor=user,
                target_ca_profile=profile,
                practice=practice,
                action='PRACTICE_CREATED',
                status_after='ACTIVE',
                metadata={'practice_type': practice_type},
            )
            return practice

    @classmethod
    def archive_practice(cls, user: User, practice: CAPractice) -> CAPractice:
        if not CAStatusService.is_verified_ca(user):
            raise PermissionDenied('Verified CA status required.')
        if practice.owner_id != user.id:
            raise PermissionDenied('Only the practice owner can archive a CA practice.')
        if practice.status == 'ARCHIVED':
            return practice

        with transaction.atomic():
            locked = CAPractice.objects.select_for_update().get(id=practice.id)
            prev_status = locked.status
            locked.status = 'ARCHIVED'
            locked.archived_at = timezone.now()
            locked.save(update_fields=['status', 'archived_at', 'updated_at'])
            _log_ca_activity(
                actor=user,
                target_ca_profile=CAStatusService.get_profile(user),
                practice=locked,
                action='PRACTICE_ARCHIVED',
                status_before=prev_status,
                status_after='ARCHIVED',
            )
            return locked


class CAMembershipService:
    """
    Transaction-safe CA practice membership invitations, acceptance, and removal.
    """

    @classmethod
    def invite_member(cls, actor: User, practice: CAPractice, email: str, role: str = 'CA_MEMBER') -> CAPracticeMembership:
        if not CAStatusService.is_verified_ca(actor):
            raise PermissionDenied('Verified CA status required.')
        if practice.status != 'ACTIVE':
            raise ValidationError('Cannot invite members to an inactive or archived practice.')
        if practice.practice_type != 'CA_FIRM':
            raise ValidationError('Only CA Firm practices can invite additional CA members.')

        actor_role = CAStatusService.get_practice_role(actor, practice)
        if actor_role not in ('PRACTICE_OWNER', 'PRACTICE_ADMIN'):
            raise PermissionDenied('Only Practice Owners or Practice Admins can invite members.')

        clean_role = (role or 'CA_MEMBER').strip().upper()
        if clean_role not in ('PRACTICE_ADMIN', 'CA_MEMBER'):
            raise ValidationError('Invited role must be PRACTICE_ADMIN or CA_MEMBER.')

        clean_email = (email or '').strip().lower()
        target_user = User.objects.filter(email__iexact=clean_email).first()
        if not target_user:
            raise ValidationError('No SriLekh user found with this email. The CA must register and complete verification first.')

        target_profile = CAStatusService.get_profile(target_user)
        if not target_profile or not target_profile.is_verified_and_active:
            raise ValidationError('Only a verified, active CA can be invited as a CA practice member.')

        with transaction.atomic():
            existing = CAPracticeMembership.objects.select_for_update().filter(
                practice=practice,
                user=target_user,
                status__in=['INVITED', 'ACTIVE'],
            ).first()
            if existing:
                raise ValidationError('This CA already has an active or pending membership in this practice.')

            membership = CAPracticeMembership.objects.create(
                practice=practice,
                user=target_user,
                ca_profile=target_profile,
                role=clean_role,
                status='INVITED',
                invited_by=actor,
            )
            _log_ca_activity(
                actor=actor,
                target_ca_profile=target_profile,
                practice=practice,
                action='MEMBER_INVITED',
                status_after='INVITED',
                metadata={'role': clean_role},
            )
            return membership

    @classmethod
    def respond_to_invitation(cls, user: User, invitation_id, accept: bool) -> CAPracticeMembership:
        if not CAStatusService.is_verified_ca(user):
            raise PermissionDenied('Your CA profile must be verified and active to accept practice invitations.')

        with transaction.atomic():
            membership = (
                CAPracticeMembership.objects.select_for_update()
                .select_related('practice', 'ca_profile')
                .filter(id=invitation_id, user=user)
                .first()
            )
            if not membership:
                raise NotFound('Practice invitation not found.')
            if membership.status != 'INVITED':
                raise ValidationError('This invitation has already been processed and cannot be replayed.')
            if membership.practice.status != 'ACTIVE':
                raise ValidationError('This CA practice is no longer active.')

            now = timezone.now()
            if accept:
                membership.status = 'ACTIVE'
                membership.accepted_at = now
                action = 'INVITATION_ACCEPTED'
            else:
                membership.status = 'REJECTED'
                membership.rejected_at = now
                action = 'INVITATION_REJECTED'
            membership.save()

            _log_ca_activity(
                actor=user,
                target_ca_profile=membership.ca_profile,
                practice=membership.practice,
                action=action,
                status_before='INVITED',
                status_after=membership.status,
            )
            return membership

    @classmethod
    def remove_member(cls, actor: User, practice: CAPractice, membership_id, reason: str = '') -> CAPracticeMembership:
        if not CAStatusService.is_verified_ca(actor):
            raise PermissionDenied('Verified CA status required.')
        actor_role = CAStatusService.get_practice_role(actor, practice)
        if actor_role not in ('PRACTICE_OWNER', 'PRACTICE_ADMIN'):
            raise PermissionDenied('Only Practice Owners or Practice Admins can remove members.')

        with transaction.atomic():
            membership = (
                CAPracticeMembership.objects.select_for_update()
                .select_related('ca_profile')
                .filter(id=membership_id, practice=practice)
                .first()
            )
            if not membership:
                raise NotFound('Membership not found in this practice.')
            if membership.role == 'PRACTICE_OWNER':
                raise ValidationError('The Practice Owner cannot be removed.')
            if membership.status in ('REMOVED', 'REJECTED'):
                return membership

            prev = membership.status
            membership.status = 'REMOVED'
            membership.removed_at = timezone.now()
            membership.removal_reason = (reason or '').strip()
            membership.save()

            _log_ca_activity(
                actor=actor,
                target_ca_profile=membership.ca_profile,
                practice=practice,
                action='MEMBER_REMOVED',
                status_before=prev,
                status_after='REMOVED',
                reason=membership.removal_reason,
            )
            return membership
