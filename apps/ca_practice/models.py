import uuid
import hashlib
import json
from django.db import models, transaction
from django.db.models import Q
from django.core.validators import RegexValidator
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied
from apps.accounts.models import User


icai_number_validator = RegexValidator(
    regex=r'^\d{6}$',
    message='ICAI Membership Number must be a valid 6-digit number.'
)


class CAProfile(models.Model):
    """
    Individual Chartered Accountant professional identity, decoupled from company tenants.
    Verification status is strictly backend-controlled via CAVerificationService.
    """
    VERIFICATION_STATUS_CHOICES = (
        ('PENDING_VERIFICATION', 'Pending Verification'),
        ('VERIFIED', 'Verified'),
        ('VERIFICATION_REJECTED', 'Verification Rejected'),
        ('VERIFICATION_EXPIRED', 'Verification Expired'),
        ('SUSPENDED', 'Suspended'),
    )
    VERIFICATION_METHOD_CHOICES = (
        ('NOT_VERIFIED', 'Not Verified'),
        ('MANUAL_EVIDENCE_REVIEW', 'Manual Evidence Review'),
    )
    MEMBERSHIP_CATEGORY_CHOICES = (
        ('ACA', 'Associate Chartered Accountant (ACA)'),
        ('FCA', 'Fellow Chartered Accountant (FCA)'),
    )
    COP_STATUS_CHOICES = (
        ('NONE', 'No Certificate of Practice'),
        ('ACTIVE', 'Active Certificate of Practice'),
        ('EXPIRED', 'Expired / Inactive CoP'),
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='ca_profile')
    professional_name = models.CharField(max_length=200)
    icai_membership_number = models.CharField(
        max_length=6,
        unique=True,
        validators=[icai_number_validator],
        db_index=True,
    )
    membership_category = models.CharField(max_length=10, choices=MEMBERSHIP_CATEGORY_CHOICES, default='ACA')
    cop_number = models.CharField(max_length=40, blank=True, default='')
    cop_status = models.CharField(max_length=15, choices=COP_STATUS_CHOICES, default='NONE')

    contact_email = models.EmailField(blank=True, default='')
    contact_phone = models.CharField(max_length=20, blank=True, default='')
    city = models.CharField(max_length=100, blank=True, default='')
    state = models.CharField(max_length=100, blank=True, default='')
    bio = models.TextField(blank=True, default='')

    # Controlled verification fields (never directly editable by applicant)
    verification_status = models.CharField(
        max_length=30,
        choices=VERIFICATION_STATUS_CHOICES,
        default='PENDING_VERIFICATION',
        db_index=True,
    )
    verification_method = models.CharField(
        max_length=30,
        choices=VERIFICATION_METHOD_CHOICES,
        default='NOT_VERIFIED',
    )
    verification_date = models.DateTimeField(null=True, blank=True)
    verified_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='verified_ca_profiles',
    )
    evidence_file = models.FileField(upload_to='ca_verification_evidence/', null=True, blank=True)
    evidence_reference = models.CharField(max_length=255, blank=True, default='')
    last_verification_check = models.DateTimeField(null=True, blank=True)
    reverification_due_at = models.DateTimeField(null=True, blank=True, db_index=True)
    rejection_reason = models.TextField(blank=True, default='')
    suspension_reason = models.TextField(blank=True, default='')

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['verification_status', 'reverification_due_at']),
        ]

    @property
    def is_verified_and_active(self) -> bool:
        if self.verification_status != 'VERIFIED':
            return False
        if self.reverification_due_at and timezone.now() > self.reverification_due_at:
            return False
        return bool(self.user and self.user.is_active)

    def __str__(self):
        return f"{self.professional_name} (ICAI: {self.icai_membership_number}, {self.verification_status})"


class CAVerificationRecord(models.Model):
    """
    Append-only historical record of every CA verification decision and evidence submission.
    """
    ACTION_CHOICES = (
        ('APPLICATION_SUBMITTED', 'Application Submitted'),
        ('EVIDENCE_UPDATED', 'Evidence Updated'),
        ('MORE_INFO_REQUESTED', 'More Information Requested'),
        ('APPROVED', 'Approved'),
        ('REJECTED', 'Rejected'),
        ('SUSPENDED', 'Suspended'),
        ('REINSTATED', 'Reinstated'),
        ('EXPIRED', 'Marked Expired'),
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    ca_profile = models.ForeignKey(CAProfile, on_delete=models.CASCADE, related_name='verification_records')
    ca_user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='ca_verification_events')
    action = models.CharField(max_length=30, choices=ACTION_CHOICES, db_index=True)
    previous_status = models.CharField(max_length=30, blank=True, default='')
    new_status = models.CharField(max_length=30)
    reviewer = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='ca_reviews_conducted',
    )
    verification_method = models.CharField(max_length=30, default='MANUAL_EVIDENCE_REVIEW')
    evidence_reference = models.CharField(max_length=255, blank=True, default='')
    reason = models.TextField(blank=True, default='')
    reverification_due_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['ca_profile', 'created_at']),
        ]

    def save(self, *args, **kwargs):
        if self.pk and CAVerificationRecord.objects.filter(pk=self.pk).exists():
            raise PermissionDenied("CAVerificationRecord is immutable and cannot be modified.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionDenied("CAVerificationRecord is immutable and cannot be deleted.")


class CAPractice(models.Model):
    """
    CA Practice or CA Firm workspace, completely separate from business accounting tenants.
    """
    PRACTICE_TYPE_CHOICES = (
        ('INDIVIDUAL', 'Individual Practitioner'),
        ('CA_FIRM', 'CA Firm'),
    )
    STATUS_CHOICES = (
        ('DRAFT', 'Draft'),
        ('ACTIVE', 'Active'),
        ('SUSPENDED', 'Suspended'),
        ('ARCHIVED', 'Archived'),
    )
    FRN_STATUS_CHOICES = (
        ('NOT_APPLICABLE', 'Not Applicable'),
        ('UNVERIFIED', 'Unverified'),
        ('MANUALLY_VERIFIED', 'Manually Verified'),
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=255)
    practice_code = models.CharField(max_length=40, unique=True, db_index=True)
    practice_type = models.CharField(max_length=20, choices=PRACTICE_TYPE_CHOICES, default='INDIVIDUAL')
    owner = models.ForeignKey(User, on_delete=models.PROTECT, related_name='owned_ca_practices')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='DRAFT', db_index=True)

    firm_registration_number = models.CharField(max_length=20, blank=True, default='')
    frn_verification_status = models.CharField(max_length=25, choices=FRN_STATUS_CHOICES, default='NOT_APPLICABLE')
    frn_evidence_reference = models.CharField(max_length=255, blank=True, default='')

    contact_email = models.EmailField(blank=True, default='')
    contact_phone = models.CharField(max_length=20, blank=True, default='')
    address = models.TextField(blank=True, default='')
    city = models.CharField(max_length=100, blank=True, default='')
    state = models.CharField(max_length=100, blank=True, default='')
    timezone = models.CharField(max_length=64, default='Asia/Kolkata')
    default_settings = models.JSONField(default=dict, blank=True)

    archived_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(
                fields=['owner'],
                condition=Q(practice_type='INDIVIDUAL') & ~Q(status='ARCHIVED'),
                name='uniq_active_individual_practice_per_owner',
            ),
        ]
        indexes = [
            models.Index(fields=['owner', 'status']),
            models.Index(fields=['practice_type', 'status']),
        ]

    def __str__(self):
        return f"{self.name} ({self.practice_type}, {self.status})"


class CAPracticeMembership(models.Model):
    """
    Association between a verified CA and a CAPractice.
    Practice membership grants practice-level capabilities only—never client company access.
    """
    ROLE_CHOICES = (
        ('PRACTICE_OWNER', 'Practice Owner'),
        ('PRACTICE_ADMIN', 'Practice Admin'),
        ('CA_MEMBER', 'CA Member'),
    )
    STATUS_CHOICES = (
        ('INVITED', 'Invited'),
        ('ACTIVE', 'Active'),
        ('REJECTED', 'Rejected'),
        ('REMOVED', 'Removed'),
        ('SUSPENDED', 'Suspended'),
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    practice = models.ForeignKey(CAPractice, on_delete=models.CASCADE, related_name='memberships')
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='ca_practice_memberships')
    ca_profile = models.ForeignKey(CAProfile, on_delete=models.CASCADE, related_name='practice_memberships')
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default='CA_MEMBER')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='INVITED', db_index=True)

    invitation_token = models.UUIDField(default=uuid.uuid4, unique=True, db_index=True)
    invited_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='sent_ca_practice_invitations',
    )
    invited_at = models.DateTimeField(default=timezone.now)
    accepted_at = models.DateTimeField(null=True, blank=True)
    rejected_at = models.DateTimeField(null=True, blank=True)
    removed_at = models.DateTimeField(null=True, blank=True)
    removal_reason = models.TextField(blank=True, default='')

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(
                fields=['practice', 'user'],
                condition=Q(status__in=['INVITED', 'ACTIVE']),
                name='uniq_active_or_invited_ca_membership',
            ),
        ]
        indexes = [
            models.Index(fields=['user', 'status']),
            models.Index(fields=['practice', 'status']),
        ]

    def __str__(self):
        return f"{self.user.email} -> {self.practice.name} ({self.role}, {self.status})"


class CAWorkspacePreference(models.Model):
    """
    Personal CA workspace configuration, separate from company settings.
    """
    LANDING_CHOICES = (
        ('PRACTICE_OVERVIEW', 'Practice Overview'),
        ('PROFILE', 'My Profile'),
        ('MEMBERS', 'Practice Members'),
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='ca_workspace_preference')
    default_practice = models.ForeignKey(
        CAPractice,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='default_for_users',
    )
    landing_page = models.CharField(max_length=30, choices=LANDING_CHOICES, default='PRACTICE_OVERVIEW')
    preferred_timezone = models.CharField(max_length=64, default='Asia/Kolkata')
    notification_preferences = models.JSONField(default=dict, blank=True)
    display_preferences = models.JSONField(default=dict, blank=True)
    updated_at = models.DateTimeField(auto_now=True)


class CAActivityLog(models.Model):
    """
    Immutable, hash-chained audit trail for CA identity, verification, practice, and membership events.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    actor = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='ca_actions_performed')
    target_ca_profile = models.ForeignKey(CAProfile, on_delete=models.SET_NULL, null=True, blank=True, related_name='activity_logs')
    practice = models.ForeignKey(CAPractice, on_delete=models.SET_NULL, null=True, blank=True, related_name='activity_logs')
    action = models.CharField(max_length=60, db_index=True)
    status_before = models.CharField(max_length=40, blank=True, default='')
    status_after = models.CharField(max_length=40, blank=True, default='')
    reason = models.TextField(blank=True, default='')
    evidence_reference = models.CharField(max_length=255, blank=True, default='')
    metadata = models.JSONField(default=dict, blank=True)
    previous_hash = models.CharField(max_length=64, blank=True, default='')
    current_hash = models.CharField(max_length=64, blank=True, default='')
    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['practice', 'created_at']),
            models.Index(fields=['target_ca_profile', 'created_at']),
        ]

    def save(self, *args, **kwargs):
        if self.pk and CAActivityLog.objects.filter(pk=self.pk).exists():
            raise PermissionDenied("CAActivityLog is immutable and cannot be modified.")
        with transaction.atomic():
            last = CAActivityLog.objects.order_by('-created_at', '-id').first()
            self.previous_hash = last.current_hash if last and last.current_hash else '0' * 64
            payload = "|".join([
                self.previous_hash,
                str(self.id or ''),
                str(self.actor_id or 'SYSTEM'),
                str(self.target_ca_profile_id or ''),
                str(self.practice_id or ''),
                self.action,
                self.status_before,
                self.status_after,
                self.created_at.isoformat() if self.created_at else '',
                json.dumps(self.metadata or {}, sort_keys=True, separators=(',', ':')),
            ])
            self.current_hash = hashlib.sha256(payload.encode('utf-8')).hexdigest()
            super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionDenied("CAActivityLog is immutable and cannot be deleted.")


from apps.ca_practice.engagement_models import (  # noqa: E402, F401
    CAClientEngagement,
    CAEngagementAuditLog,
    CAEngagementInvitation,
    CAEngagementMemberAssignment,
    CAEngagementScope,
)
from apps.ca_practice.compliance_models import (  # noqa: E402, F401
    BreakGlassAccessRecord,
    ComplianceDeadlineExtension,
    ComplianceObligation,
    ComplianceRule,
    ComplianceRuleVersion,
)
from apps.ca_practice.tax_models import (  # noqa: E402, F401
    FilingSubmissionRecord,
    TaxAdjustment,
    TaxApproval,
    TaxWorkspace,
    TaxWorkpaper,
    TaxpayerActionRecord,
)
from apps.ca_practice.workflow_models import (  # noqa: E402, F401
    CAClientDocumentRequest,
    CAClientGroup,
    CAReminderPreference,
    CAWorkItem,
)
