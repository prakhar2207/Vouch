import hashlib
import json
import uuid
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

from apps.accounts.models import User
from apps.companies.models import Company
from apps.ca_practice.models import CAPractice, CAPracticeMembership, CAProfile


VALID_DOCUMENT_CATEGORIES = (
    'SALES_INVOICE',
    'PURCHASE_INVOICE',
    'EXPENSE_BILL',
    'BANK_STATEMENT',
    'LOAN_STATEMENT',
    'SUPPORTING_DOCUMENT',
    'OTHER',
)


def generate_engagement_code():
    return f"ENG-{uuid.uuid4().hex[:8].upper()}"


class CAClientEngagement(models.Model):
    """
    Authorized professional engagement between a CA Practice and a SriLekh Company.
    Practice membership never implies client access; explicit client owner approval is required.
    """

    STATUS_CHOICES = (
        ('DRAFT', 'Draft'),
        ('INVITED', 'Invited'),
        ('PENDING_CLIENT_ACCEPTANCE', 'Pending Client Acceptance'),
        ('ACTIVE', 'Active'),
        ('SUSPENDED', 'Suspended'),
        ('EXPIRED', 'Expired'),
        ('REVOKED', 'Revoked'),
        ('REJECTED', 'Rejected'),
    )

    ENTITY_TYPE_CHOICES = (
        ('PROPRIETORSHIP', 'Proprietorship'),
        ('PARTNERSHIP', 'Partnership Firm'),
        ('LLP', 'Limited Liability Partnership (LLP)'),
        ('PRIVATE_LIMITED', 'Private Limited Company'),
        ('PUBLIC_LIMITED', 'Public Limited Company'),
        ('TRUST_NGO', 'Trust / Society / NGO'),
        ('OTHER', 'Other Entity'),
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    engagement_code = models.CharField(max_length=24, unique=True, default=generate_engagement_code)
    practice = models.ForeignKey(CAPractice, on_delete=models.CASCADE, related_name='client_engagements')
    initiating_ca = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='initiated_ca_engagements',
    )
    company = models.ForeignKey(
        Company,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='ca_engagements',
    )
    prospective_client_name = models.CharField(max_length=255, blank=True, default='')
    prospective_client_email = models.EmailField(blank=True, default='', db_index=True)
    client_entity_type = models.CharField(max_length=30, choices=ENTITY_TYPE_CHOICES, default='PRIVATE_LIMITED')
    client_pan_masked = models.CharField(max_length=10, blank=True, default='')

    status = models.CharField(max_length=32, choices=STATUS_CHOICES, default='PENDING_CLIENT_ACCEPTANCE', db_index=True)
    requested_at = models.DateTimeField(default=timezone.now)
    accepted_at = models.DateTimeField(null=True, blank=True)
    accepted_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='accepted_ca_engagements',
    )
    rejected_at = models.DateTimeField(null=True, blank=True)
    rejected_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='rejected_ca_engagements',
    )
    rejection_reason = models.TextField(blank=True, default='')

    suspended_at = models.DateTimeField(null=True, blank=True)
    suspended_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='suspended_ca_engagements',
    )
    suspension_reason = models.TextField(blank=True, default='')

    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='revoked_ca_engagements',
    )
    revocation_reason = models.TextField(blank=True, default='')

    valid_from = models.DateField(null=True, blank=True)
    valid_to = models.DateField(null=True, blank=True, db_index=True)
    last_accessed_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True, default='')

    created_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='created_ca_engagements',
    )
    updated_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='updated_ca_engagements',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at']
        constraints = [
            models.UniqueConstraint(
                fields=['practice', 'company'],
                condition=Q(
                    company__isnull=False,
                    status__in=['INVITED', 'PENDING_CLIENT_ACCEPTANCE', 'ACTIVE', 'SUSPENDED'],
                ),
                name='uniq_active_or_pending_practice_company_engagement',
            ),
        ]
        indexes = [
            models.Index(fields=['practice', 'status']),
            models.Index(fields=['company', 'status']),
            models.Index(fields=['prospective_client_email', 'status']),
        ]

    @property
    def is_currently_effective(self) -> bool:
        if self.status != 'ACTIVE' or not self.company_id:
            return False
        today = timezone.localdate()
        if self.valid_from and today < self.valid_from:
            return False
        if self.valid_to and today > self.valid_to:
            return False
        return True

    def __str__(self):
        target = self.company.name if self.company else (self.prospective_client_name or self.prospective_client_email)
        return f"{self.practice.name} <-> {target} ({self.status})"


class CAEngagementScope(models.Model):
    """
    Validated, least-privilege engagement permission scope.
    Does not allow arbitrary free-form permission injection or original-ledger mutation.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    engagement = models.OneToOneField(CAClientEngagement, on_delete=models.CASCADE, related_name='scope')
    version = models.PositiveIntegerField(default=1)

    # Read-only accounting & inventory
    can_view_accounting = models.BooleanField(default=True)
    can_view_inventory = models.BooleanField(default=True)

    # Separately scoped banking
    can_view_banking = models.BooleanField(default=False)

    # Separately scoped documents
    can_view_documents = models.BooleanField(default=False)
    can_download_documents = models.BooleanField(default=False)
    allowed_document_categories = models.JSONField(default=list, blank=True)

    # GST permissions (preparation strictly separated from submission)
    can_view_gst = models.BooleanField(default=False)
    can_prepare_gst_returns = models.BooleanField(default=False)
    can_submit_gst_returns = models.BooleanField(default=False)

    # Entity / GSTIN / Financial Year scoping
    restrict_gstins = models.BooleanField(default=False)
    allowed_gstins = models.JSONField(default=list, blank=True)
    restrict_financial_years = models.BooleanField(default=False)
    allowed_financial_years = models.JSONField(default=list, blank=True)

    # Phase 2 safety locks: CAs never get unrestricted accounting writes
    can_edit_vouchers = models.BooleanField(default=False)
    can_delete_records = models.BooleanField(default=False)

    updated_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='updated_ca_engagement_scopes',
    )
    updated_at = models.DateTimeField(auto_now=True)

    def clean(self):
        if self.can_edit_vouchers or self.can_delete_records:
            raise ValidationError("Phase 2 CA engagements are strictly read-only on original accounting records.")
        if self.can_download_documents and not self.can_view_documents:
            raise ValidationError("Document download permission requires document view permission.")
        if self.allowed_document_categories:
            invalid_cats = [c for c in self.allowed_document_categories if c not in VALID_DOCUMENT_CATEGORIES]
            if invalid_cats:
                raise ValidationError(f"Invalid document categories: {invalid_cats}")
        if self.allowed_gstins:
            self.allowed_gstins = [str(g).strip().upper() for g in self.allowed_gstins if str(g).strip()]
        if self.allowed_financial_years:
            self.allowed_financial_years = [str(fy).strip() for fy in self.allowed_financial_years if str(fy).strip()]

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)


class CAEngagementMemberAssignment(models.Model):
    """
    Explicit individual CA assignment to a client engagement.
    Practice membership alone NEVER grants access to a client engagement.
    """

    STATUS_CHOICES = (
        ('PENDING', 'Pending Client Authorization'),
        ('ACTIVE', 'Active'),
        ('SUSPENDED', 'Suspended'),
        ('EXPIRED', 'Expired'),
        ('REVOKED', 'Revoked'),
        ('REJECTED', 'Rejected'),
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    engagement = models.ForeignKey(CAClientEngagement, on_delete=models.CASCADE, related_name='member_assignments')
    practice_membership = models.ForeignKey(
        CAPracticeMembership,
        on_delete=models.CASCADE,
        related_name='engagement_assignments',
    )
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='ca_engagement_assignments')
    ca_profile = models.ForeignKey(CAProfile, on_delete=models.CASCADE, related_name='engagement_assignments')

    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='PENDING', db_index=True)
    is_lead_ca = models.BooleanField(default=False)

    assigned_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='ca_assignments_created',
    )
    client_approved_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='ca_assignments_approved',
    )
    client_approved_at = models.DateTimeField(null=True, blank=True)
    valid_to = models.DateField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='ca_assignments_revoked',
    )
    revocation_reason = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(
                fields=['engagement', 'user'],
                condition=Q(status__in=['PENDING', 'ACTIVE', 'SUSPENDED']),
                name='uniq_active_or_pending_ca_engagement_assignment',
            ),
        ]
        indexes = [
            models.Index(fields=['user', 'status']),
            models.Index(fields=['engagement', 'status']),
        ]


class CAEngagementInvitation(models.Model):
    """
    One-time, cryptographically hashed invitation token for a CA client engagement.
    Raw tokens are never persisted; sensitive company identifiers are never placed in URLs.
    """

    STATUS_CHOICES = (
        ('PENDING', 'Pending'),
        ('ACCEPTED', 'Accepted'),
        ('REJECTED', 'Rejected'),
        ('EXPIRED', 'Expired'),
        ('REVOKED', 'Revoked'),
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    engagement = models.ForeignKey(CAClientEngagement, on_delete=models.CASCADE, related_name='invitations')
    token_hash = models.CharField(max_length=64, unique=True, db_index=True)
    target_email = models.EmailField(db_index=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='PENDING', db_index=True)
    expires_at = models.DateTimeField(db_index=True)
    used_at = models.DateTimeField(null=True, blank=True)
    used_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='used_engagement_invitations',
    )
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='revoked_engagement_invitations',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    @staticmethod
    def hash_token(raw_token: str) -> str:
        return hashlib.sha256(raw_token.encode('utf-8')).hexdigest()


class CAEngagementAuditLog(models.Model):
    """
    Immutable, hash-chained audit trail for engagement lifecycle, scope changes,
    individual CA assignments, sensitive document access, and access denials.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    actor = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='ca_engagement_audit_actions',
    )
    actor_type = models.CharField(max_length=32, default='CA')  # CA, CLIENT_OWNER, SYSTEM
    practice = models.ForeignKey(CAPractice, on_delete=models.SET_NULL, null=True, blank=True, related_name='engagement_audit_logs')
    company = models.ForeignKey(Company, on_delete=models.SET_NULL, null=True, blank=True, related_name='ca_engagement_audit_logs')
    engagement = models.ForeignKey(CAClientEngagement, on_delete=models.SET_NULL, null=True, blank=True, related_name='audit_logs')
    action = models.CharField(max_length=60, db_index=True)
    scope_summary = models.JSONField(default=dict, blank=True)
    reason = models.TextField(blank=True, default='')
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    previous_hash = models.CharField(max_length=64, blank=True, default='')
    current_hash = models.CharField(max_length=64, blank=True, default='')
    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['engagement', 'created_at']),
            models.Index(fields=['company', 'created_at']),
            models.Index(fields=['practice', 'created_at']),
        ]

    def save(self, *args, **kwargs):
        if self.pk and CAEngagementAuditLog.objects.filter(pk=self.pk).exists():
            raise PermissionDenied("CAEngagementAuditLog is immutable and cannot be modified.")
        with transaction.atomic():
            last = CAEngagementAuditLog.objects.order_by('-created_at', '-id').first()
            self.previous_hash = last.current_hash if last and last.current_hash else '0' * 64
            payload = "|".join([
                self.previous_hash,
                str(self.id or ''),
                str(self.actor_id or 'SYSTEM'),
                self.actor_type,
                str(self.practice_id or ''),
                str(self.company_id or ''),
                str(self.engagement_id or ''),
                self.action,
                self.created_at.isoformat() if self.created_at else '',
                json.dumps(self.scope_summary or {}, sort_keys=True, separators=(',', ':')),
            ])
            self.current_hash = hashlib.sha256(payload.encode('utf-8')).hexdigest()
            super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionDenied("CAEngagementAuditLog is immutable and cannot be deleted.")
