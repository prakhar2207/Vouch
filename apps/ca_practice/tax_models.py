import re
import uuid
from decimal import Decimal
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from apps.accounts.models import User
from apps.companies.models import Company
from apps.ca_practice.engagement_models import CAClientEngagement


class TaxWorkspace(models.Model):
    """
    CA-exclusive restricted tax preparation workspace (Form 26, Legacy 3CA/3CB/3CD, ITR, TDS/TCS).
    Inaccessible to business owners and ordinary accountants for preparation/editing.
    """

    FORM_CHOICES = (
        ('FORM_26', 'Form No. 26 (ITA 2025 Sec 63 / Rule 47)'),
        ('FORM_3CA_3CD', 'Legacy Forms 3CA + 3CD (ITA 1961)'),
        ('FORM_3CB_3CD', 'Legacy Forms 3CB + 3CD (ITA 1961)'),
        ('ITR', 'Income Tax Return & Computation'),
        ('TDS_24Q', 'TDS Statement Form 24Q'),
        ('TDS_26Q', 'TDS Statement Form 26Q'),
        ('TDS_27Q', 'TDS Statement Form 27Q'),
        ('TCS_27EQ', 'TCS Statement Form 27EQ'),
    )

    REGIME_CHOICES = (
        ('ITA_2025', 'Income-tax Act, 2025 & Rules, 2026'),
        ('ITA_1961', 'Income-tax Act, 1961 (Historical)'),
    )

    PERIOD_REGIME_CHOICES = (
        ('NEW_ACT_TAX_YEAR', 'Income-tax Act, 2025 — Tax Year (2026-27 onwards)'),
        ('OLD_ACT_ASSESSMENT_YEAR', 'Income-tax Act, 1961 — Assessment Year (up to AY 2026-27 / FY 2025-26)'),
    )

    STATUS_CHOICES = (
        ('DRAFT', 'Draft Saved'),
        ('PREPARED', 'Prepared'),
        ('CA_REVIEWED', 'CA Reviewed'),
        ('CA_FINALIZED', 'CA Finalized'),
        ('AWAITING_TAXPAYER_ACTION', 'Awaiting Taxpayer Action'),
        ('TAXPAYER_ACCEPTED', 'Taxpayer Accepted'),
        ('SUBMISSION_INITIATED', 'Submission Initiated'),
        ('FILED_CONFIRMED', 'Filed Confirmed'),
        ('REJECTED', 'Rejected'),
        ('REQUIRES_CORRECTION', 'Requires Correction'),
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    engagement = models.ForeignKey(CAClientEngagement, on_delete=models.CASCADE, related_name='tax_workspaces')
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='ca_tax_workspaces')
    financial_year = models.CharField(max_length=15, db_index=True)
    tax_year = models.CharField(max_length=15, db_index=True)
    period_regime = models.CharField(max_length=32, choices=PERIOD_REGIME_CHOICES, default='NEW_ACT_TAX_YEAR', db_index=True)
    legal_regime = models.CharField(max_length=20, choices=REGIME_CHOICES, default='ITA_2025')
    form_code = models.CharField(max_length=24, choices=FORM_CHOICES, db_index=True)
    schema_version = models.CharField(max_length=32, default='2026.1-PROVISIONAL')
    status = models.CharField(max_length=32, choices=STATUS_CHOICES, default='DRAFT', db_index=True)

    prepared_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='prepared_tax_workspaces')
    reviewed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='reviewed_tax_workspaces')
    current_version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('engagement', 'tax_year', 'period_regime', 'form_code')
        ordering = ['-updated_at']


class TaxWorkpaper(models.Model):
    """Versioned tax schedule & source-mapped workpaper data with CA override provenance."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(TaxWorkspace, on_delete=models.CASCADE, related_name='workpapers')
    version_number = models.PositiveIntegerField(default=1)
    schedule_data = models.JSONField(default=dict, blank=True)
    source_mappings = models.JSONField(default=list, blank=True)
    ca_overrides = models.JSONField(default=dict, blank=True)
    missing_disclosures = models.JSONField(default=list, blank=True)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('workspace', 'version_number')
        ordering = ['-version_number']


class TaxAdjustment(models.Model):
    """
    Separate CA tax adjustment layer (Section 43B, depreciation, disallowances, etc.).
    Never mutates original company Vouchers or Ledgers.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(TaxWorkspace, on_delete=models.CASCADE, related_name='adjustments')
    clause_code = models.CharField(max_length=40)
    description = models.CharField(max_length=255)
    original_value = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'))
    adjustment_amount = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'))
    adjusted_value = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'))
    legal_basis = models.CharField(max_length=255)
    reason = models.TextField()
    author = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='authored_tax_adjustments')
    reviewer = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='reviewed_tax_adjustments')
    created_at = models.DateTimeField(auto_now_add=True)


class TaxApproval(models.Model):
    """CA professional sign-off record with UDIN format validation (never fabricated)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(TaxWorkspace, on_delete=models.CASCADE, related_name='ca_approvals')
    signed_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name='ca_tax_approvals')
    icai_membership_number = models.CharField(max_length=10)
    cop_number = models.CharField(max_length=20, blank=True, default='')
    firm_registration_number = models.CharField(max_length=20, blank=True, default='')
    udin = models.CharField(max_length=18, blank=True, default='')
    udin_status = models.CharField(max_length=24, default='PENDING_UDIN')  # PENDING_UDIN, RECORDED_UNVERIFIED
    notes = models.TextField(blank=True, default='')
    signed_at = models.DateTimeField(default=timezone.now)

    def clean(self):
        if self.udin and not re.match(r'^\d{18}$', self.udin.strip()):
            raise ValidationError("UDIN must be an 18-digit numeric identifier.")

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)


class TaxpayerActionRecord(models.Model):
    """Separate taxpayer (company owner) acceptance/declaration record; never allows editing CA report."""

    DECISION_CHOICES = (
        ('ACCEPTED', 'Accepted by Taxpayer'),
        ('REJECTED', 'Rejected / Clarification Requested'),
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(TaxWorkspace, on_delete=models.CASCADE, related_name='taxpayer_actions')
    acted_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name='taxpayer_actions')
    decision = models.CharField(max_length=20, choices=DECISION_CHOICES)
    declaration_text = models.TextField(blank=True, default='')
    comment = models.TextField(blank=True, default='')
    acted_at = models.DateTimeField(default=timezone.now)


class FilingSubmissionRecord(models.Model):
    """Honest external filing status tracker (never fabricates ARN or HTTP-200 filing confirmation)."""

    MODE_CHOICES = (
        ('LIVE_NOT_CONFIGURED', 'Live Portal API Not Configured'),
        ('MANUAL_OFFLINE_JSON', 'Offline JSON / Utility Export'),
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(TaxWorkspace, on_delete=models.CASCADE, related_name='filing_records')
    submission_mode = models.CharField(max_length=32, choices=MODE_CHOICES, default='LIVE_NOT_CONFIGURED')
    status = models.CharField(max_length=32, default='NOT_SUBMITTED')
    acknowledgement_number = models.CharField(max_length=64, blank=True, default='')
    initiated_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    notes = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
