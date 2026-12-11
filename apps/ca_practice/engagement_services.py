import secrets
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Dict, List, Optional

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.accounts.models import User
from apps.accounts.permissions import user_has_company_roles
from apps.companies.models import Company
from apps.ca_practice.engagement_models import (
    CAClientEngagement,
    CAEngagementAuditLog,
    CAEngagementInvitation,
    CAEngagementMemberAssignment,
    CAEngagementScope,
)
from apps.ca_practice.models import CAPractice, CAPracticeMembership, CAProfile
from apps.ca_practice.services import CAStatusService


@dataclass(frozen=True)
class CADelegatedContext:
    actor: User
    ca_profile: CAProfile
    practice: CAPractice
    practice_membership: CAPracticeMembership
    engagement: CAClientEngagement
    assignment: CAEngagementMemberAssignment
    company: Company
    scope: CAEngagementScope


def _mask_pan(pan: str) -> str:
    clean = (pan or '').strip().upper()
    if len(clean) == 10:
        return f"{clean[:4]}*****{clean[-1]}"
    return ''


class CADelegatedAccessService:
    """
    Centralized 14-step delegated authorization barrier for CA access to client companies.
    Never creates UserCompany records, never impersonates owners, and never allows original-ledger writes.
    """

    @staticmethod
    def _deny(
        *,
        actor: Optional[User],
        message: str,
        engagement: Optional[CAClientEngagement] = None,
        company: Optional[Company] = None,
        practice: Optional[CAPractice] = None,
        ip_address: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ):
        CAEngagementAuditLog.objects.create(
            actor=actor if (actor and getattr(actor, 'is_authenticated', False)) else None,
            actor_type='CA',
            practice=practice,
            company=company,
            engagement=engagement,
            action='ACCESS_DENIED',
            scope_summary=metadata or {},
            reason=message,
            ip_address=ip_address,
        )
        raise PermissionDenied(message)

    @classmethod
    def resolve_context(
        cls,
        user: User,
        engagement_id,
        *,
        required_module: Optional[str] = None,
        required_action: str = 'READ',
        gstin: Optional[str] = None,
        financial_year: Optional[str] = None,
        document_category: Optional[str] = None,
        ip_address: Optional[str] = None,
    ) -> CADelegatedContext:
        if not user or not user.is_authenticated:
            raise PermissionDenied("Authentication credentials are required.")

        if required_action in ('WRITE_VOUCHER', 'DELETE_RECORD', 'REVERSE_VOUCHER'):
            cls._deny(actor=user, message="CA delegated access is strictly read-only on original accounting records.", ip_address=ip_address)

        ca_profile = CAStatusService.get_profile(user)
        if not ca_profile or not CAStatusService.is_verified_ca(user):
            cls._deny(actor=user, message="An active, verified CA profile is required.", ip_address=ip_address)

        engagement = (
            CAClientEngagement.objects.select_related('practice', 'company', 'scope')
            .filter(id=engagement_id)
            .first()
        )
        if not engagement:
            cls._deny(actor=user, message="Client engagement not found or access denied.", ip_address=ip_address)

        practice = engagement.practice
        company = engagement.company

        if practice.status != 'ACTIVE':
            cls._deny(
                actor=user,
                message="The CA practice for this engagement is not active.",
                engagement=engagement,
                company=company,
                practice=practice,
                ip_address=ip_address,
            )

        membership = CAPracticeMembership.objects.filter(
            practice=practice,
            user=user,
            status='ACTIVE',
        ).first()
        if not membership:
            cls._deny(
                actor=user,
                message="You are not an active member of the practice owning this engagement.",
                engagement=engagement,
                company=company,
                practice=practice,
                ip_address=ip_address,
            )

        if not engagement.is_currently_effective:
            cls._deny(
                actor=user,
                message=f"Engagement is not active (status: {engagement.status}).",
                engagement=engagement,
                company=company,
                practice=practice,
                ip_address=ip_address,
            )

        if not company or not company.is_active:
            cls._deny(
                actor=user,
                message="Target client company is inactive or not yet linked.",
                engagement=engagement,
                company=company,
                practice=practice,
                ip_address=ip_address,
            )

        today = timezone.localdate()
        assignment = CAEngagementMemberAssignment.objects.filter(
            engagement=engagement,
            user=user,
            status='ACTIVE',
        ).first()
        if not assignment or (assignment.valid_to and today > assignment.valid_to):
            cls._deny(
                actor=user,
                message="You are not individually assigned as an active CA on this engagement.",
                engagement=engagement,
                company=company,
                practice=practice,
                ip_address=ip_address,
            )

        scope = getattr(engagement, 'scope', None)
        if not scope:
            cls._deny(
                actor=user,
                message="Engagement scope is not configured.",
                engagement=engagement,
                company=company,
                practice=practice,
                ip_address=ip_address,
            )

        module_checks = {
            'ACCOUNTING': scope.can_view_accounting,
            'INVENTORY': scope.can_view_inventory,
            'BANKING': scope.can_view_banking,
            'DOCUMENTS_VIEW': scope.can_view_documents,
            'DOCUMENTS_DOWNLOAD': scope.can_view_documents and scope.can_download_documents,
            'GST_VIEW': scope.can_view_gst,
            'GST_PREPARE': scope.can_prepare_gst_returns,
            'GST_SUBMIT': scope.can_submit_gst_returns,
        }
        if required_module:
            if required_module not in module_checks or not module_checks[required_module]:
                cls._deny(
                    actor=user,
                    message=f"Engagement scope does not authorize module: {required_module}.",
                    engagement=engagement,
                    company=company,
                    practice=practice,
                    ip_address=ip_address,
                    metadata={'required_module': required_module},
                )

        if document_category and scope.allowed_document_categories:
            if document_category not in scope.allowed_document_categories:
                cls._deny(
                    actor=user,
                    message=f"Document category '{document_category}' is outside approved engagement scope.",
                    engagement=engagement,
                    company=company,
                    practice=practice,
                    ip_address=ip_address,
                    metadata={'document_category': document_category},
                )

        if gstin and scope.restrict_gstins:
            clean_gstin = gstin.strip().upper()
            if clean_gstin not in (scope.allowed_gstins or []):
                cls._deny(
                    actor=user,
                    message="Requested GSTIN is outside approved engagement scope.",
                    engagement=engagement,
                    company=company,
                    practice=practice,
                    ip_address=ip_address,
                    metadata={'gstin': clean_gstin},
                )

        if financial_year and scope.restrict_financial_years:
            if financial_year.strip() not in (scope.allowed_financial_years or []):
                cls._deny(
                    actor=user,
                    message=f"Financial year '{financial_year}' is outside approved engagement scope.",
                    engagement=engagement,
                    company=company,
                    practice=practice,
                    ip_address=ip_address,
                    metadata={'financial_year': financial_year},
                )

        return CADelegatedContext(
            actor=user,
            ca_profile=ca_profile,
            practice=practice,
            practice_membership=membership,
            engagement=engagement,
            assignment=assignment,
            company=company,
            scope=scope,
        )

    @classmethod
    def get_authorized_engagements_queryset(cls, user: User):
        if not user or not user.is_authenticated or not CAStatusService.is_verified_ca(user):
            return CAClientEngagement.objects.none()

        today = timezone.localdate()
        return (
            CAClientEngagement.objects.filter(
                status='ACTIVE',
                company__isnull=False,
                company__is_active=True,
                practice__status='ACTIVE',
                practice__memberships__user=user,
                practice__memberships__status='ACTIVE',
                member_assignments__user=user,
                member_assignments__status='ACTIVE',
            )
            .filter(Q(valid_from__isnull=True) | Q(valid_from__lte=today))
            .filter(Q(valid_to__isnull=True) | Q(valid_to__gte=today))
            .filter(
                Q(member_assignments__valid_to__isnull=True)
                | Q(member_assignments__valid_to__gte=today)
            )
            .select_related('practice', 'company', 'scope')
            .distinct()
        )


class CAEngagementLifecycleService:
    """
    Transactional lifecycle management for CA client engagements, invitations,
    scopes, individual CA assignments, suspension, and immediate revocation.
    """

    @staticmethod
    @transaction.atomic
    def request_engagement(
        actor: User,
        practice: CAPractice,
        data: Dict[str, Any],
        *,
        ip_address: Optional[str] = None,
    ) -> Dict[str, Any]:
        if not CAStatusService.is_verified_ca(actor):
            raise PermissionDenied("Only an active, verified CA can request a client engagement.")
        if practice.status != 'ACTIVE':
            raise PermissionDenied("Practice must be ACTIVE to request a client engagement.")
        membership = CAPracticeMembership.objects.filter(practice=practice, user=actor, status='ACTIVE').first()
        if not membership:
            raise PermissionDenied("You must be an active member of this practice.")
        ca_profile = CAStatusService.get_profile(actor)

        company = None
        company_id = data.get('company_id')
        target_gstin = (data.get('gstin') or '').strip().upper()
        target_email = (data.get('client_email') or '').strip().lower()

        if company_id:
            company = Company.objects.filter(id=company_id, is_active=True).first()
            if not company:
                raise ValidationError("Target company not found or inactive.")
        elif target_gstin:
            company = Company.objects.filter(gstin__iexact=target_gstin, is_active=True).first()

        if company:
            existing = CAClientEngagement.objects.filter(
                practice=practice,
                company=company,
                status__in=['INVITED', 'PENDING_CLIENT_ACCEPTANCE', 'ACTIVE', 'SUSPENDED'],
            ).first()
            if existing:
                raise ValidationError("An active or pending engagement already exists between this practice and company.")
            if not target_email:
                owner_uc = company.users.filter(role='OWNER').select_related('user').first()
                target_email = owner_uc.user.email if owner_uc else (company.email or '')
        else:
            if not target_email:
                raise ValidationError("Provide an existing company_id/GSTIN or a prospective client_email.")

        engagement = CAClientEngagement.objects.create(
            practice=practice,
            initiating_ca=actor,
            company=company,
            prospective_client_name=(data.get('prospective_client_name') or (company.name if company else '')).strip(),
            prospective_client_email=target_email,
            client_entity_type=data.get('client_entity_type', 'PRIVATE_LIMITED'),
            client_pan_masked=_mask_pan(company.pan if company else data.get('pan', '')),
            status='PENDING_CLIENT_ACCEPTANCE' if company else 'INVITED',
            valid_from=data.get('valid_from'),
            valid_to=data.get('valid_to'),
            notes=data.get('notes', ''),
            created_by=actor,
            updated_by=actor,
        )

        scope_data = data.get('scope') or {}
        scope = CAEngagementScope.objects.create(
            engagement=engagement,
            can_view_accounting=bool(scope_data.get('can_view_accounting', True)),
            can_view_inventory=bool(scope_data.get('can_view_inventory', True)),
            can_view_banking=bool(scope_data.get('can_view_banking', False)),
            can_view_documents=bool(scope_data.get('can_view_documents', False)),
            can_download_documents=bool(scope_data.get('can_download_documents', False)),
            allowed_document_categories=scope_data.get('allowed_document_categories', []),
            can_view_gst=bool(scope_data.get('can_view_gst', False)),
            can_prepare_gst_returns=bool(scope_data.get('can_prepare_gst_returns', False)),
            can_submit_gst_returns=bool(scope_data.get('can_submit_gst_returns', False)),
            restrict_gstins=bool(scope_data.get('restrict_gstins', False)),
            allowed_gstins=scope_data.get('allowed_gstins', []),
            restrict_financial_years=bool(scope_data.get('restrict_financial_years', False)),
            allowed_financial_years=scope_data.get('allowed_financial_years', []),
            updated_by=actor,
        )

        CAEngagementMemberAssignment.objects.create(
            engagement=engagement,
            practice_membership=membership,
            user=actor,
            ca_profile=ca_profile,
            status='PENDING',
            is_lead_ca=True,
            assigned_by=actor,
        )

        raw_token = secrets.token_urlsafe(32)
        invitation = CAEngagementInvitation.objects.create(
            engagement=engagement,
            token_hash=CAEngagementInvitation.hash_token(raw_token),
            target_email=target_email or 'owner@pending-registration.local',
            expires_at=timezone.now() + timedelta(days=14),
        )

        CAEngagementAuditLog.objects.create(
            actor=actor,
            actor_type='CA',
            practice=practice,
            company=company,
            engagement=engagement,
            action='ENGAGEMENT_REQUESTED',
            scope_summary={
                'can_view_accounting': scope.can_view_accounting,
                'can_view_banking': scope.can_view_banking,
                'can_view_documents': scope.can_view_documents,
                'can_view_gst': scope.can_view_gst,
                'can_prepare_gst_returns': scope.can_prepare_gst_returns,
                'can_submit_gst_returns': scope.can_submit_gst_returns,
            },
            ip_address=ip_address,
        )

        return {
            'engagement': engagement,
            'invitation': invitation,
            'raw_token': raw_token,
        }

    @staticmethod
    def _assert_company_owner_or_admin(user: User, company: Company):
        if not company:
            raise ValidationError("A registered company is required before accepting a CA engagement.")
        if not user_has_company_roles(user, company, ['OWNER', 'ADMIN']):
            raise PermissionDenied("Only an authorized Company Owner or Admin can manage CA engagements.")

    @classmethod
    @transaction.atomic
    def respond_to_engagement(
        cls,
        user: User,
        engagement_id,
        *,
        accept: bool,
        scope_overrides: Optional[Dict[str, Any]] = None,
        reason: str = '',
        raw_token: Optional[str] = None,
        ip_address: Optional[str] = None,
    ) -> CAClientEngagement:
        engagement = (
            CAClientEngagement.objects.select_for_update()
            .select_related('practice', 'company', 'scope')
            .get(id=engagement_id)
        )
        cls._assert_company_owner_or_admin(user, engagement.company)

        if engagement.status not in ('PENDING_CLIENT_ACCEPTANCE', 'INVITED'):
            raise ValidationError(f"Engagement cannot be responded to in status '{engagement.status}'.")

        if raw_token:
            token_hash = CAEngagementInvitation.hash_token(raw_token)
            inv = (
                CAEngagementInvitation.objects.select_for_update()
                .filter(engagement=engagement, token_hash=token_hash)
                .first()
            )
            if not inv:
                raise ValidationError("Invalid engagement invitation token.")
            if inv.status != 'PENDING':
                raise ValidationError(f"Invitation token already {inv.status.lower()}.")
            if timezone.now() > inv.expires_at:
                inv.status = 'EXPIRED'
                inv.save(update_fields=['status'])
                raise ValidationError("Invitation token has expired.")
            inv.status = 'ACCEPTED' if accept else 'REJECTED'
            inv.used_at = timezone.now()
            inv.used_by = user
            inv.save(update_fields=['status', 'used_at', 'used_by'])
        else:
            # Close any pending invitations on direct dashboard approval/rejection
            CAEngagementInvitation.objects.filter(engagement=engagement, status='PENDING').update(
                status='ACCEPTED' if accept else 'REJECTED',
                used_at=timezone.now(),
                used_by=user,
            )

        now = timezone.now()
        if accept:
            if scope_overrides:
                scope = engagement.scope
                for field in (
                    'can_view_accounting',
                    'can_view_inventory',
                    'can_view_banking',
                    'can_view_documents',
                    'can_download_documents',
                    'allowed_document_categories',
                    'can_view_gst',
                    'can_prepare_gst_returns',
                    'can_submit_gst_returns',
                    'restrict_gstins',
                    'allowed_gstins',
                    'restrict_financial_years',
                    'allowed_financial_years',
                ):
                    if field in scope_overrides:
                        setattr(scope, field, scope_overrides[field])
                if scope_overrides.get('can_edit_vouchers') or scope_overrides.get('can_delete_records'):
                    raise ValidationError("Original accounting records cannot be made editable via CA engagement scope.")
                scope.version += 1
                scope.updated_by = user
                scope.save()

            engagement.status = 'ACTIVE'
            engagement.accepted_at = now
            engagement.accepted_by = user
            engagement.updated_by = user
            engagement.save()

            # Activate initiating/pending lead CA assignment included in this approval
            CAEngagementMemberAssignment.objects.filter(
                engagement=engagement,
                status='PENDING',
                is_lead_ca=True,
            ).update(
                status='ACTIVE',
                client_approved_by=user,
                client_approved_at=now,
            )

            CAEngagementAuditLog.objects.create(
                actor=user,
                actor_type='CLIENT_OWNER',
                practice=engagement.practice,
                company=engagement.company,
                engagement=engagement,
                action='ENGAGEMENT_ACCEPTED',
                reason=reason,
                ip_address=ip_address,
            )
        else:
            engagement.status = 'REJECTED'
            engagement.rejected_at = now
            engagement.rejected_by = user
            engagement.rejection_reason = reason or 'Rejected by company owner.'
            engagement.updated_by = user
            engagement.save()

            CAEngagementMemberAssignment.objects.filter(
                engagement=engagement,
                status__in=['PENDING', 'ACTIVE'],
            ).update(
                status='REJECTED',
                revoked_at=now,
                revoked_by=user,
                revocation_reason=engagement.rejection_reason,
            )

            CAEngagementAuditLog.objects.create(
                actor=user,
                actor_type='CLIENT_OWNER',
                practice=engagement.practice,
                company=engagement.company,
                engagement=engagement,
                action='ENGAGEMENT_REJECTED',
                reason=engagement.rejection_reason,
                ip_address=ip_address,
            )

        return engagement

    @classmethod
    @transaction.atomic
    def update_scope(
        cls,
        owner_user: User,
        engagement_id,
        scope_data: Dict[str, Any],
        *,
        ip_address: Optional[str] = None,
    ) -> CAEngagementScope:
        engagement = CAClientEngagement.objects.select_for_update().select_related('company', 'practice', 'scope').get(id=engagement_id)
        cls._assert_company_owner_or_admin(owner_user, engagement.company)
        if engagement.status != 'ACTIVE':
            raise ValidationError("Only ACTIVE engagement scopes can be modified.")

        if scope_data.get('can_edit_vouchers') or scope_data.get('can_delete_records'):
            raise ValidationError("CA engagements cannot grant voucher editing or deletion.")

        scope = engagement.scope
        for field in (
            'can_view_accounting',
            'can_view_inventory',
            'can_view_banking',
            'can_view_documents',
            'can_download_documents',
            'allowed_document_categories',
            'can_view_gst',
            'can_prepare_gst_returns',
            'can_submit_gst_returns',
            'restrict_gstins',
            'allowed_gstins',
            'restrict_financial_years',
            'allowed_financial_years',
        ):
            if field in scope_data:
                setattr(scope, field, scope_data[field])
        scope.version += 1
        scope.updated_by = owner_user
        scope.save()

        CAEngagementAuditLog.objects.create(
            actor=owner_user,
            actor_type='CLIENT_OWNER',
            practice=engagement.practice,
            company=engagement.company,
            engagement=engagement,
            action='SCOPE_UPDATED',
            scope_summary={'version': scope.version},
            ip_address=ip_address,
        )
        return scope

    @classmethod
    @transaction.atomic
    def request_member_assignment(
        cls,
        actor_ca: User,
        engagement_id,
        target_user_id,
        *,
        is_lead_ca: bool = False,
        valid_to=None,
        ip_address: Optional[str] = None,
    ) -> CAEngagementMemberAssignment:
        engagement = CAClientEngagement.objects.select_related('practice', 'company').get(id=engagement_id)
        role = CAStatusService.get_practice_role(actor_ca, engagement.practice)
        if role not in ('PRACTICE_OWNER', 'PRACTICE_ADMIN'):
            raise PermissionDenied("Only Practice Owners or Admins can assign CAs to an engagement.")

        target_user = User.objects.get(id=target_user_id)
        if not CAStatusService.is_verified_ca(target_user):
            raise ValidationError("Assigned user must have an active, verified CA profile.")
        membership = CAPracticeMembership.objects.filter(
            practice=engagement.practice,
            user=target_user,
            status='ACTIVE',
        ).first()
        if not membership:
            raise ValidationError("Assigned user must be an active member of this practice.")

        if CAEngagementMemberAssignment.objects.filter(
            engagement=engagement,
            user=target_user,
            status__in=['PENDING', 'ACTIVE', 'SUSPENDED'],
        ).exists():
            raise ValidationError("This CA already has an active or pending assignment on this engagement.")

        assignment = CAEngagementMemberAssignment.objects.create(
            engagement=engagement,
            practice_membership=membership,
            user=target_user,
            ca_profile=CAStatusService.get_profile(target_user),
            status='PENDING',  # Safe default: requires client owner authorization
            is_lead_ca=is_lead_ca,
            assigned_by=actor_ca,
            valid_to=valid_to,
        )

        CAEngagementAuditLog.objects.create(
            actor=actor_ca,
            actor_type='CA',
            practice=engagement.practice,
            company=engagement.company,
            engagement=engagement,
            action='MEMBER_ASSIGNED',
            scope_summary={'assigned_user_email': target_user.email, 'status': 'PENDING'},
            ip_address=ip_address,
        )
        return assignment

    @classmethod
    @transaction.atomic
    def approve_or_reject_member_assignment(
        cls,
        owner_user: User,
        engagement_id,
        assignment_id,
        *,
        approve: bool,
        ip_address: Optional[str] = None,
    ) -> CAEngagementMemberAssignment:
        engagement = CAClientEngagement.objects.select_related('practice', 'company').get(id=engagement_id)
        cls._assert_company_owner_or_admin(owner_user, engagement.company)
        assignment = CAEngagementMemberAssignment.objects.select_for_update().get(id=assignment_id, engagement=engagement)
        if assignment.status != 'PENDING':
            raise ValidationError(f"Assignment is already {assignment.status}.")

        now = timezone.now()
        if approve:
            assignment.status = 'ACTIVE'
            assignment.client_approved_by = owner_user
            assignment.client_approved_at = now
        else:
            assignment.status = 'REJECTED'
            assignment.revoked_at = now
            assignment.revoked_by = owner_user
        assignment.save()

        CAEngagementAuditLog.objects.create(
            actor=owner_user,
            actor_type='CLIENT_OWNER',
            practice=engagement.practice,
            company=engagement.company,
            engagement=engagement,
            action='MEMBER_APPROVED' if approve else 'MEMBER_REMOVED',
            scope_summary={'assigned_user_email': assignment.user.email},
            ip_address=ip_address,
        )
        return assignment

    @classmethod
    @transaction.atomic
    def revoke_member_assignment(
        cls,
        actor: User,
        engagement_id,
        assignment_id,
        *,
        reason: str = '',
        ip_address: Optional[str] = None,
    ) -> CAEngagementMemberAssignment:
        engagement = CAClientEngagement.objects.select_related('practice', 'company').get(id=engagement_id)
        is_owner = engagement.company and user_has_company_roles(actor, engagement.company, ['OWNER', 'ADMIN'])
        is_practice_admin = CAStatusService.get_practice_role(actor, engagement.practice) in ('PRACTICE_OWNER', 'PRACTICE_ADMIN')
        if not (is_owner or is_practice_admin):
            raise PermissionDenied("Only the Company Owner/Admin or Practice Owner/Admin can revoke an assignment.")

        assignment = CAEngagementMemberAssignment.objects.select_for_update().get(id=assignment_id, engagement=engagement)
        assignment.status = 'REVOKED'
        assignment.revoked_at = timezone.now()
        assignment.revoked_by = actor
        assignment.revocation_reason = reason
        assignment.save()

        CAEngagementAuditLog.objects.create(
            actor=actor,
            actor_type='CLIENT_OWNER' if is_owner else 'CA',
            practice=engagement.practice,
            company=engagement.company,
            engagement=engagement,
            action='MEMBER_REMOVED',
            reason=reason,
            scope_summary={'assigned_user_email': assignment.user.email},
            ip_address=ip_address,
        )
        return assignment

    @classmethod
    @transaction.atomic
    def change_engagement_status(
        cls,
        owner_user: User,
        engagement_id,
        *,
        new_status: str,
        reason: str = '',
        ip_address: Optional[str] = None,
    ) -> CAClientEngagement:
        engagement = CAClientEngagement.objects.select_for_update().select_related('practice', 'company').get(id=engagement_id)
        cls._assert_company_owner_or_admin(owner_user, engagement.company)

        now = timezone.now()
        if new_status == 'SUSPENDED':
            if engagement.status != 'ACTIVE':
                raise ValidationError("Only ACTIVE engagements can be suspended.")
            engagement.status = 'SUSPENDED'
            engagement.suspended_at = now
            engagement.suspended_by = owner_user
            engagement.suspension_reason = reason
            action = 'ENGAGEMENT_SUSPENDED'
        elif new_status == 'ACTIVE':
            if engagement.status != 'SUSPENDED':
                raise ValidationError("Only SUSPENDED engagements can be reactivated.")
            engagement.status = 'ACTIVE'
            action = 'ENGAGEMENT_REACTIVATED'
        elif new_status == 'REVOKED':
            if engagement.status == 'REVOKED':
                raise ValidationError("Engagement is already revoked.")
            engagement.status = 'REVOKED'
            engagement.revoked_at = now
            engagement.revoked_by = owner_user
            engagement.revocation_reason = reason or 'Revoked by company owner.'
            CAEngagementMemberAssignment.objects.filter(
                engagement=engagement,
                status__in=['PENDING', 'ACTIVE', 'SUSPENDED'],
            ).update(
                status='REVOKED',
                revoked_at=now,
                revoked_by=owner_user,
                revocation_reason=engagement.revocation_reason,
            )
            CAEngagementInvitation.objects.filter(engagement=engagement, status='PENDING').update(
                status='REVOKED',
                revoked_at=now,
                revoked_by=owner_user,
            )
            action = 'ENGAGEMENT_REVOKED'
        else:
            raise ValidationError(f"Unsupported status transition: {new_status}")

        engagement.updated_by = owner_user
        engagement.save()

        CAEngagementAuditLog.objects.create(
            actor=owner_user,
            actor_type='CLIENT_OWNER',
            practice=engagement.practice,
            company=engagement.company,
            engagement=engagement,
            action=action,
            reason=reason,
            ip_address=ip_address,
        )
        return engagement
