import uuid
from django.db import models

from apps.accounts.models import User
from apps.companies.models import Company
from apps.ca_practice.compliance_models import ComplianceObligation
from apps.ca_practice.engagement_models import CAClientEngagement
from apps.ca_practice.models import CAPractice


class CAClientGroup(models.Model):
    """Configurable practice client groups (e.g., Monthly GST, Tax Audit, High Priority)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    practice = models.ForeignKey(CAPractice, on_delete=models.CASCADE, related_name='client_groups')
    name = models.CharField(max_length=120)
    description = models.CharField(max_length=255, blank=True, default='')
    engagements = models.ManyToManyField(CAClientEngagement, blank=True, related_name='client_groups')
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('practice', 'name')


class CAWorkItem(models.Model):
    """Operational CA work item linked to an engagement and optional compliance obligation."""

    STATUS_CHOICES = (
        ('NOT_STARTED', 'Not Started'),
        ('DOCUMENTS_REQUESTED', 'Documents Requested'),
        ('WAITING_FOR_CLIENT', 'Waiting for Client'),
        ('DOCUMENTS_RECEIVED', 'Documents Received'),
        ('IN_PREPARATION', 'In Preparation'),
        ('UNDER_REVIEW', 'Under Review'),
        ('CA_APPROVED', 'CA Approved'),
        ('AWAITING_TAXPAYER_ACTION', 'Awaiting Taxpayer Action'),
        ('READY_FOR_SUBMISSION', 'Ready for Submission'),
        ('SUBMISSION_IN_PROGRESS', 'Submission in Progress'),
        ('SUBMITTED', 'Submitted'),
        ('FILED_CONFIRMED', 'Filed Confirmed'),
        ('REJECTED', 'Rejected'),
        ('REQUIRES_CORRECTION', 'Requires Correction'),
        ('COMPLETED', 'Completed'),
        ('CANCELLED', 'Cancelled'),
    )

    PRIORITY_CHOICES = (('LOW', 'Low'), ('NORMAL', 'Normal'), ('HIGH', 'High'), ('URGENT', 'Urgent'))

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    practice = models.ForeignKey(CAPractice, on_delete=models.CASCADE, related_name='work_items')
    engagement = models.ForeignKey(CAClientEngagement, on_delete=models.CASCADE, related_name='work_items')
    obligation = models.ForeignKey(ComplianceObligation, on_delete=models.SET_NULL, null=True, blank=True, related_name='work_items')
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True, default='')
    status = models.CharField(max_length=32, choices=STATUS_CHOICES, default='NOT_STARTED', db_index=True)
    priority = models.CharField(max_length=16, choices=PRIORITY_CHOICES, default='NORMAL')
    assigned_to = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='ca_work_items')
    statutory_due_date = models.DateField(null=True, blank=True)
    internal_target_date = models.DateField(null=True, blank=True, db_index=True)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='created_ca_work_items')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


class CAClientDocumentRequest(models.Model):
    """CA request for missing client evidence; business owners/accountants can upload without gaining tax access."""

    STATUS_CHOICES = (
        ('REQUESTED', 'Requested'),
        ('UPLOADED', 'Uploaded by Client'),
        ('RECEIVED', 'Received'),
        ('ACCEPTED', 'Accepted by CA'),
        ('REJECTED', 'Rejected'),
        ('RE_REQUESTED', 'Re-requested'),
    )

    CATEGORY_CHOICES = (
        ('BANK_STATEMENT', 'Bank Statement'),
        ('SALES_INVOICE', 'Sales Invoices'),
        ('PURCHASE_INVOICE', 'Purchase Invoices'),
        ('EXPENSE_BILL', 'Expense Bills'),
        ('LOAN_STATEMENT', 'Loan Statement'),
        ('FIXED_ASSET_REGISTER', 'Fixed Asset Register'),
        ('TAX_DOCUMENT', 'Tax Supporting Document'),
        ('OTHER', 'Other Supporting Evidence'),
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    engagement = models.ForeignKey(CAClientEngagement, on_delete=models.CASCADE, related_name='document_requests')
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='ca_document_requests')
    work_item = models.ForeignKey(CAWorkItem, on_delete=models.SET_NULL, null=True, blank=True, related_name='document_requests')
    title = models.CharField(max_length=255)
    category = models.CharField(max_length=32, choices=CATEGORY_CHOICES, default='OTHER')
    financial_year = models.CharField(max_length=15, blank=True, default='')
    instructions = models.TextField(blank=True, default='')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='REQUESTED', db_index=True)
    requested_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='ca_doc_requests_sent')
    uploaded_file = models.FileField(upload_to='ca_requested_docs/', null=True, blank=True)
    uploaded_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='ca_doc_requests_uploaded')
    uploaded_at = models.DateTimeField(null=True, blank=True)
    review_note = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


class CAReminderPreference(models.Model):
    """Configurable reminder offsets (30, 15, 7, 3, 1, 0 days) per CA or practice."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='ca_reminder_preference')
    reminder_days_before = models.JSONField(default=list, blank=True)  # e.g., [30, 15, 7, 3, 1, 0]
    overdue_followup_enabled = models.BooleanField(default=True)
    notify_on_document_upload = models.BooleanField(default=True)
    notify_on_deadline_extension = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)
