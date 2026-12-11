import uuid
from django.db import models
from django.utils import timezone

from apps.accounts.models import User
from apps.companies.models import Company
from apps.ca_practice.engagement_models import CAClientEngagement


class BreakGlassAccessRecord(models.Model):
    """
    Audited, time-bounded, narrow break-glass access grant for platform administration.
    Never grants CA professional signing or restricted tax preparation privileges.
    """

    STATUS_CHOICES = (
        ('ACTIVE', 'Active'),
        ('EXPIRED', 'Expired'),
        ('REVOKED', 'Revoked'),
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    actor = models.ForeignKey(User, on_delete=models.CASCADE, related_name='break_glass_grants')
    company = models.ForeignKey(Company, on_delete=models.CASCADE, null=True, blank=True, related_name='break_glass_grants')
    purpose = models.CharField(max_length=255)
    allowed_scope = models.CharField(max_length=64, default='SUPPORT_DIAGNOSTIC_READ')
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default='ACTIVE', db_index=True)
    valid_from = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField(db_index=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='break_glass_revocations')
    created_at = models.DateTimeField(auto_now_add=True)

    @property
    def is_effective(self) -> bool:
        now = timezone.now()
        return self.status == 'ACTIVE' and self.valid_from <= now <= self.expires_at


class ComplianceRule(models.Model):
    """Master regulatory compliance rule definition (e.g., GSTR1_MONTHLY, FORM_26_TAX_AUDIT)."""

    CATEGORY_CHOICES = (
        ('GST', 'GST Compliance'),
        ('INCOME_TAX', 'Income Tax'),
        ('TAX_AUDIT', 'Tax Audit'),
        ('TDS_TCS', 'TDS / TCS'),
    )

    PERIODICITY_CHOICES = (
        ('MONTHLY', 'Monthly'),
        ('QUARTERLY', 'Quarterly'),
        ('ANNUAL', 'Annual'),
        ('EVENT', 'Event-Based'),
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    rule_code = models.CharField(max_length=64, unique=True, db_index=True)
    title = models.CharField(max_length=255)
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES, db_index=True)
    periodicity = models.CharField(max_length=20, choices=PERIODICITY_CHOICES)
    jurisdiction = models.CharField(max_length=32, default='INDIA')
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.rule_code} ({self.category})"


class ComplianceRuleVersion(models.Model):
    """Versioned statutory rule with official source, effective window, and verification status."""

    VERIFICATION_CHOICES = (
        ('VERIFIED', 'Verified from Official Source'),
        ('UNVERIFIED', 'Unverified — Requires Review'),
        ('REQUIRES_LEGAL_REVIEW', 'Requires Legal / Schema Confirmation'),
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    rule = models.ForeignKey(ComplianceRule, on_delete=models.CASCADE, related_name='versions')
    version_number = models.PositiveIntegerField(default=1)
    effective_from = models.DateField(db_index=True)
    effective_to = models.DateField(null=True, blank=True)
    applicable_tax_years = models.JSONField(default=list, blank=True)
    applicability_conditions = models.JSONField(default=dict, blank=True)
    due_date_rule = models.JSONField(default=dict, blank=True)
    official_source = models.CharField(max_length=500)
    notification_identifier = models.CharField(max_length=120, blank=True, default='')
    publication_date = models.DateField(null=True, blank=True)
    verification_status = models.CharField(max_length=32, choices=VERIFICATION_CHOICES, default='VERIFIED')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('rule', 'version_number')
        ordering = ['-version_number']


class ComplianceObligation(models.Model):
    """Concrete client compliance obligation generated from a versioned regulatory rule."""

    APPLICABILITY_CHOICES = (
        ('APPLICABLE', 'Applicable'),
        ('NOT_APPLICABLE', 'Not Applicable'),
        ('NEEDS_REVIEW', 'Needs CA Review'),
    )

    TASK_STATUS_CHOICES = (
        ('NOT_STARTED', 'Not Started'),
        ('IN_PROGRESS', 'In Progress'),
        ('UNDER_REVIEW', 'Under CA Review'),
        ('READY_FOR_FILING', 'Ready for Filing'),
        ('COMPLETED', 'Completed'),
    )

    FILING_STATUS_CHOICES = (
        ('NOT_FILED', 'Not Filed'),
        ('SUBMISSION_INITIATED', 'Submission Initiated'),
        ('FILED_CONFIRMED', 'Filed Confirmed'),
        ('REJECTED', 'Rejected'),
        ('NOT_SUPPORTED', 'Electronic Filing Not Configured'),
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    engagement = models.ForeignKey(CAClientEngagement, on_delete=models.CASCADE, related_name='compliance_obligations')
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='ca_compliance_obligations')
    rule_version = models.ForeignKey(ComplianceRuleVersion, on_delete=models.PROTECT, related_name='obligations')
    compliance_code = models.CharField(max_length=64, db_index=True)
    title = models.CharField(max_length=255)
    gstin = models.CharField(max_length=15, blank=True, default='', db_index=True)
    financial_year = models.CharField(max_length=15, db_index=True)
    tax_year = models.CharField(max_length=15, blank=True, default='', db_index=True)
    reporting_period = models.CharField(max_length=32, db_index=True)  # e.g., 2026-04, Q1-2026-27, FY-2026-27

    applicability = models.CharField(max_length=20, choices=APPLICABILITY_CHOICES, default='APPLICABLE')
    applicability_reasoning = models.JSONField(default=dict, blank=True)
    ca_reviewed_applicability = models.BooleanField(default=False)

    original_due_date = models.DateField(null=True, blank=True)
    current_effective_due_date = models.DateField(null=True, blank=True, db_index=True)
    internal_target_date = models.DateField(null=True, blank=True)
    official_source = models.CharField(max_length=500, blank=True, default='')

    assigned_ca = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='assigned_obligations')
    task_status = models.CharField(max_length=24, choices=TASK_STATUS_CHOICES, default='NOT_STARTED', db_index=True)
    filing_status = models.CharField(max_length=24, choices=FILING_STATUS_CHOICES, default='NOT_FILED')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('engagement', 'compliance_code', 'gstin', 'reporting_period')
        indexes = [
            models.Index(fields=['company', 'financial_year']),
            models.Index(fields=['current_effective_due_date', 'task_status']),
        ]


class ComplianceDeadlineExtension(models.Model):
    """Immutable audit record of statutory deadline extensions preserving the original due date."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    obligation = models.ForeignKey(ComplianceObligation, on_delete=models.CASCADE, related_name='extensions')
    previous_due_date = models.DateField()
    new_effective_due_date = models.DateField()
    notification_reference = models.CharField(max_length=120)
    official_source = models.CharField(max_length=500)
    publication_date = models.DateField(null=True, blank=True)
    effective_date = models.DateField(null=True, blank=True)
    recorded_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
