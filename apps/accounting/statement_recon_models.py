import uuid
from decimal import Decimal
from django.db import models
from apps.accounts.models import User
from apps.companies.models import Company
from apps.ledgers.models import Ledger


class StatementMappingTemplate(models.Model):
    """Reusable column & perspective mapping template for counterparty statements."""
    RECON_TYPE_CHOICES = (
        ('SUPPLIER', 'Supplier Statement'),
        ('CUSTOMER', 'Customer Statement'),
        ('ANY', 'Any Counterparty'),
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='statement_mapping_templates')
    party_ledger = models.ForeignKey(
        Ledger, on_delete=models.SET_NULL, null=True, blank=True, related_name='statement_mapping_templates'
    )
    name = models.CharField(max_length=150)
    reconciliation_type = models.CharField(max_length=20, choices=RECON_TYPE_CHOICES, default='ANY')
    column_mapping = models.JSONField(default=dict, blank=True)
    perspective_mode = models.CharField(max_length=40, default='AUTO_COUNTERPARTY_INVERTED')
    date_format_hint = models.CharField(max_length=40, blank=True, default='')
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='created_statement_templates')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at']
        indexes = [
            models.Index(fields=['company', 'party_ledger']),
        ]

    def __str__(self):
        return f"{self.name} ({self.reconciliation_type})"


class StatementReconciliation(models.Model):
    """Master Counterparty Statement Reconciliation run (versioned & tenant-isolated)."""
    RECON_TYPE_CHOICES = (
        ('SUPPLIER', 'Supplier Statement Reconciliation'),
        ('CUSTOMER', 'Customer Statement Reconciliation'),
    )

    STATUS_CHOICES = (
        ('DRAFT', 'Draft'),
        ('FILE_UPLOADED', 'File Uploaded'),
        ('PARSING', 'Parsing'),
        ('AWAITING_REVIEW', 'Awaiting Review'),
        ('READY_TO_MATCH', 'Ready to Match'),
        ('MATCHING', 'Matching'),
        ('MATCHES_GENERATED', 'Matches Generated'),
        ('UNDER_REVIEW', 'Under Review'),
        ('PARTIALLY_RECONCILED', 'Partially Reconciled'),
        ('RECONCILED', 'Reconciled'),
        ('FINALIZED', 'Finalized'),
        ('FAILED', 'Failed'),
        ('CANCELLED', 'Cancelled'),
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='statement_reconciliations')
    party_ledger = models.ForeignKey(Ledger, on_delete=models.PROTECT, related_name='statement_reconciliations')
    reconciliation_type = models.CharField(max_length=20, choices=RECON_TYPE_CHOICES, db_index=True)

    version = models.PositiveIntegerField(default=1)
    parent_reconciliation = models.ForeignKey(
        'self', on_delete=models.SET_NULL, null=True, blank=True, related_name='revisions'
    )

    period_start = models.DateField(db_index=True)
    period_end = models.DateField(db_index=True)
    statement_date = models.DateField(null=True, blank=True)
    financial_year = models.ForeignKey(
        'accounting.FinancialYear', on_delete=models.SET_NULL, null=True, blank=True, related_name='statement_reconciliations'
    )
    currency = models.CharField(max_length=10, default='INR')

    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default='DRAFT', db_index=True)

    # Canonical perspective: + = receivable by us, - = payable by us
    external_opening_balance = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'))
    internal_opening_balance = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'))
    external_closing_balance = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'))
    internal_closing_balance = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'))
    unresolved_difference = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'))

    external_balance_valid = models.BooleanField(default=True)
    internal_balance_valid = models.BooleanField(default=True)
    balance_warnings = models.JSONField(default=list, blank=True)

    normalization_config = models.JSONField(default=dict, blank=True)
    summary_metrics = models.JSONField(default=dict, blank=True)
    notes = models.TextField(blank=True, default='')

    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='created_statement_reconciliations')
    assigned_to = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='assigned_statement_reconciliations')
    reviewed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='reviewed_statement_reconciliations')
    finalized_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='finalized_statement_reconciliations')
    finalized_at = models.DateTimeField(null=True, blank=True)
    reopened_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='reopened_statement_reconciliations')
    reopened_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['company', 'reconciliation_type', 'status']),
            models.Index(fields=['company', 'party_ledger', '-created_at']),
            models.Index(fields=['company', 'period_start', 'period_end']),
        ]

    def __str__(self):
        return f"{self.reconciliation_type} Recon v{self.version} - {self.party_ledger.name} ({self.status})"


class StatementImportBatch(models.Model):
    """Tracks uploaded counterparty statement files, SHA-256 fingerprint, and column mapping."""
    FILE_TYPE_CHOICES = (
        ('PDF', 'PDF Statement'),
        ('XLSX', 'Excel (XLSX)'),
        ('CSV', 'CSV Statement'),
        ('IMAGE', 'Statement Image (OCR)'),
        ('MANUAL', 'Manual Entry'),
    )
    IMPORT_STATUS_CHOICES = (
        ('UPLOADED', 'Uploaded'),
        ('PARSED', 'Parsed'),
        ('CONFIRMED', 'Confirmed'),
        ('FAILED', 'Failed'),
    )
    PARSING_STATUS_CHOICES = (
        ('PENDING', 'Pending'),
        ('PARSED', 'Parsed'),
        ('NEEDS_MAPPING', 'Needs Column Mapping'),
        ('FAILED', 'Failed'),
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    reconciliation = models.ForeignKey(StatementReconciliation, on_delete=models.CASCADE, related_name='import_batches')
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='statement_import_batches')

    original_filename = models.CharField(max_length=255)
    file_type = models.CharField(max_length=20, choices=FILE_TYPE_CHOICES)
    content_type = models.CharField(max_length=120, blank=True, default='')
    file_size = models.PositiveIntegerField(default=0)
    file_hash = models.CharField(max_length=64, db_index=True)
    storage_backend = models.CharField(max_length=30, default='LOCAL_EPHEMERAL', db_index=True)
    storage_key = models.CharField(max_length=500, blank=True, default='')
    storage_path = models.CharField(max_length=500, blank=True, default='')
    file_availability = models.CharField(max_length=25, default='AVAILABLE', db_index=True)
    migrated_from_backend = models.CharField(max_length=30, blank=True, default='')
    migrated_at = models.DateTimeField(null=True, blank=True)
    last_verified_at = models.DateTimeField(null=True, blank=True)

    import_status = models.CharField(max_length=20, choices=IMPORT_STATUS_CHOICES, default='UPLOADED')
    parsing_status = models.CharField(max_length=20, choices=PARSING_STATUS_CHOICES, default='PENDING')
    parser_version = models.CharField(max_length=32, default='1.0.0')
    worksheet_name = models.CharField(max_length=150, blank=True, default='')
    available_worksheets = models.JSONField(default=list, blank=True)
    page_selection = models.CharField(max_length=100, blank=True, default='')

    raw_headers = models.JSONField(default=list, blank=True)
    raw_rows_preview = models.JSONField(default=list, blank=True)
    column_mapping = models.JSONField(default=dict, blank=True)
    duplicate_file_warning = models.BooleanField(default=False)
    parsing_warnings = models.JSONField(default=list, blank=True)

    imported_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='statement_import_batches')
    imported_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-imported_at']
        indexes = [
            models.Index(fields=['company', 'file_hash']),
            models.Index(fields=['reconciliation', '-imported_at']),
        ]


class StatementLine(models.Model):
    """Normalized external counterparty statement transaction line."""
    DOC_TYPE_CHOICES = (
        ('INVOICE', 'Invoice'),
        ('PAYMENT', 'Payment'),
        ('RECEIPT', 'Receipt'),
        ('CREDIT_NOTE', 'Credit Note'),
        ('DEBIT_NOTE', 'Debit Note'),
        ('JOURNAL', 'Journal Adjustment'),
        ('OPENING', 'Opening Balance'),
        ('OTHER', 'Other'),
    )
    VALIDATION_CHOICES = (
        ('VALID', 'Valid'),
        ('EXCLUDED', 'Excluded'),
        ('HEADER_FOOTER', 'Header / Footer'),
        ('NEEDS_REVIEW', 'Needs Review'),
        ('DUPLICATE_SUSPECT', 'Duplicate Suspect'),
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    reconciliation = models.ForeignKey(StatementReconciliation, on_delete=models.CASCADE, related_name='external_lines')
    import_batch = models.ForeignKey(StatementImportBatch, on_delete=models.CASCADE, related_name='lines')
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='statement_lines')

    row_number = models.PositiveIntegerField(default=1)
    page_number = models.PositiveIntegerField(null=True, blank=True)
    raw_data = models.JSONField(default=dict, blank=True)

    transaction_date = models.DateField(null=True, blank=True, db_index=True)
    raw_date_str = models.CharField(max_length=64, blank=True, default='')
    external_reference = models.CharField(max_length=120, blank=True, default='')
    normalized_reference = models.CharField(max_length=120, blank=True, default='', db_index=True)
    description = models.TextField(blank=True, default='')
    document_type = models.CharField(max_length=20, choices=DOC_TYPE_CHOICES, default='OTHER')

    raw_debit = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'))
    raw_credit = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'))
    raw_amount = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'))
    raw_dr_cr = models.CharField(max_length=4, blank=True, default='')

    # Canonical perspective: + = increases receivable / reduces payable, - = decreases receivable / increases payable
    canonical_signed_amount = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'), db_index=True)
    running_balance = models.DecimalField(max_digits=15, decimal_places=2, null=True, blank=True)
    tax_amount = models.DecimalField(max_digits=15, decimal_places=2, null=True, blank=True)
    tds_amount = models.DecimalField(max_digits=15, decimal_places=2, null=True, blank=True)

    validation_status = models.CharField(max_length=25, choices=VALIDATION_CHOICES, default='VALID', db_index=True)
    is_excluded = models.BooleanField(default=False, db_index=True)
    parsed_metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ['row_number', 'transaction_date']
        indexes = [
            models.Index(fields=['reconciliation', 'is_excluded', 'transaction_date']),
            models.Index(fields=['reconciliation', 'normalized_reference']),
            models.Index(fields=['reconciliation', 'canonical_signed_amount']),
        ]


class InternalStatementSnapshot(models.Model):
    """Non-mutating transaction-level snapshot of internal SriLekh ledger records for a reconciliation run."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    reconciliation = models.ForeignKey(StatementReconciliation, on_delete=models.CASCADE, related_name='internal_lines')
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='internal_statement_snapshots')

    voucher = models.ForeignKey(
        'accounting.Voucher', on_delete=models.SET_NULL, null=True, blank=True, related_name='statement_snapshots'
    )
    voucher_id_ref = models.UUIDField(db_index=True)
    voucher_number = models.CharField(max_length=100, blank=True, default='')
    external_invoice_number = models.CharField(max_length=100, blank=True, default='')
    reference_number = models.CharField(max_length=100, blank=True, default='')
    normalized_reference = models.CharField(max_length=120, blank=True, default='', db_index=True)

    transaction_date = models.DateField(db_index=True)
    voucher_type = models.CharField(max_length=30, db_index=True)
    narration = models.TextField(blank=True, default='')

    debit_amount = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'))
    credit_amount = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'))
    canonical_signed_amount = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'), db_index=True)
    running_balance = models.DecimalField(max_digits=15, decimal_places=2, null=True, blank=True)

    taxable_amount = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'))
    cgst_amount = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'))
    sgst_amount = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'))
    igst_amount = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'))
    gst_total = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'))
    tds_amount = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'))

    allocated_amount = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'))
    unallocated_amount = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'))
    allocation_refs = models.JSONField(default=list, blank=True)

    is_out_of_period = models.BooleanField(default=False)
    snapshot_metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ['transaction_date', 'voucher_number']
        indexes = [
            models.Index(fields=['reconciliation', 'transaction_date']),
            models.Index(fields=['reconciliation', 'normalized_reference']),
            models.Index(fields=['reconciliation', 'canonical_signed_amount']),
        ]


class StatementMatch(models.Model):
    """Represents a match group (1:1, 1:N, N:1, partial, or manual) between external & internal lines."""
    MATCH_TYPE_CHOICES = (
        ('ONE_TO_ONE', 'One-to-One'),
        ('ONE_TO_MANY', 'One-to-Many'),
        ('MANY_TO_ONE', 'Many-to-One'),
        ('PARTIAL', 'Partial Settlement'),
        ('MANUAL', 'Manual Match'),
    )
    METHOD_CHOICES = (
        ('EXACT', 'Exact Match'),
        ('STRONG_REFERENCE', 'Strong Reference Match'),
        ('AMOUNT_DATE', 'Amount & Date Match'),
        ('SPLIT_ALLOCATION', 'Split / Multi-Line Allocation'),
        ('FUZZY', 'Fuzzy Suggestion'),
        ('MANUAL', 'Manual'),
    )
    CONFIDENCE_CHOICES = (
        ('EXACT', 'Exact'),
        ('HIGH', 'High Confidence'),
        ('MEDIUM', 'Medium Confidence'),
        ('LOW', 'Low Confidence'),
        ('AMBIGUOUS', 'Ambiguous'),
    )
    CONFIRMATION_CHOICES = (
        ('SUGGESTED', 'Suggested'),
        ('CONFIRMED', 'Confirmed'),
        ('REJECTED', 'Rejected'),
        ('DISPUTED', 'Disputed'),
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    reconciliation = models.ForeignKey(StatementReconciliation, on_delete=models.CASCADE, related_name='matches')
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='statement_matches')

    match_type = models.CharField(max_length=20, choices=MATCH_TYPE_CHOICES, default='ONE_TO_ONE')
    matching_method = models.CharField(max_length=30, choices=METHOD_CHOICES, default='EXACT')
    confidence_category = models.CharField(max_length=20, choices=CONFIDENCE_CHOICES, default='EXACT', db_index=True)
    match_score = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal('100.00'))

    match_reasons = models.JSONField(default=list, blank=True)
    match_explanation = models.TextField(blank=True, default='')
    evidence_refs = models.JSONField(default=dict, blank=True)

    external_total = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'))
    internal_total = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'))
    amount_difference = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'))
    date_difference_days = models.IntegerField(null=True, blank=True)

    confirmation_status = models.CharField(max_length=20, choices=CONFIRMATION_CHOICES, default='SUGGESTED', db_index=True)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='created_statement_matches')
    confirmed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='confirmed_statement_matches')
    confirmed_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-match_score', '-created_at']
        indexes = [
            models.Index(fields=['reconciliation', 'confirmation_status', 'confidence_category']),
        ]


class StatementMatchLine(models.Model):
    """Links individual external StatementLine or internal InternalStatementSnapshot records into a StatementMatch."""
    SIDE_CHOICES = (
        ('EXTERNAL', 'External'),
        ('INTERNAL', 'Internal'),
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    match = models.ForeignKey(StatementMatch, on_delete=models.CASCADE, related_name='lines')
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='statement_match_lines')
    side = models.CharField(max_length=10, choices=SIDE_CHOICES)
    external_line = models.ForeignKey(
        StatementLine, on_delete=models.CASCADE, null=True, blank=True, related_name='match_lines'
    )
    internal_line = models.ForeignKey(
        InternalStatementSnapshot, on_delete=models.CASCADE, null=True, blank=True, related_name='match_lines'
    )
    allocated_amount = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'))


class StatementDiscrepancy(models.Model):
    """Structured discrepancy record explaining every difference between counterparty & internal books."""
    DISCREPANCY_TYPE_CHOICES = (
        ('MISSING_IN_OUR_BOOKS', 'Missing in Our Books'),
        ('MISSING_IN_COUNTERPARTY_BOOKS', 'Missing in Counterparty Books'),
        ('AMOUNT_MISMATCH', 'Amount Mismatch'),
        ('DATE_MISMATCH', 'Date Mismatch'),
        ('REFERENCE_MISMATCH', 'Reference Mismatch'),
        ('DUPLICATE_EXTERNAL_ENTRY', 'Duplicate External Entry'),
        ('DUPLICATE_INTERNAL_ENTRY', 'Duplicate Internal Entry'),
        ('PARTIAL_SETTLEMENT', 'Partial Settlement'),
        ('ALLOCATION_MISMATCH', 'Allocation Mismatch'),
        ('CREDIT_NOTE_MISSING', 'Credit Note Missing'),
        ('DEBIT_NOTE_MISSING', 'Debit Note Missing'),
        ('GST_DIFFERENCE', 'GST Difference'),
        ('TDS_DIFFERENCE', 'TDS Difference'),
        ('OPENING_BALANCE_MISMATCH', 'Opening Balance Mismatch'),
        ('CLOSING_BALANCE_MISMATCH', 'Closing Balance Mismatch'),
        ('TIMING_DIFFERENCE', 'Timing Difference'),
        ('UNCLASSIFIED_DIFFERENCE', 'Unclassified Difference'),
    )
    STATUS_CHOICES = (
        ('OPEN', 'Open'),
        ('TIMING_DIFFERENCE', 'Marked Timing Difference'),
        ('ALREADY_ADJUSTED', 'Marked Already Adjusted'),
        ('DISPUTED', 'Disputed'),
        ('DUPLICATE_CONFIRMED', 'Duplicate Confirmed'),
        ('RESOLVED', 'Resolved'),
        ('CARRIED_FORWARD', 'Carried Forward'),
        ('DRAFT_VOUCHER_CREATED', 'Draft Correction Voucher Created'),
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    reconciliation = models.ForeignKey(StatementReconciliation, on_delete=models.CASCADE, related_name='discrepancies')
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='statement_discrepancies')

    discrepancy_type = models.CharField(max_length=40, choices=DISCREPANCY_TYPE_CHOICES, db_index=True)
    external_line = models.ForeignKey(
        StatementLine, on_delete=models.SET_NULL, null=True, blank=True, related_name='discrepancies'
    )
    internal_line = models.ForeignKey(
        InternalStatementSnapshot, on_delete=models.SET_NULL, null=True, blank=True, related_name='discrepancies'
    )
    match = models.ForeignKey(
        StatementMatch, on_delete=models.SET_NULL, null=True, blank=True, related_name='discrepancies'
    )

    difference_amount = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'))
    difference_days = models.IntegerField(null=True, blank=True)
    explanation = models.TextField()
    evidence = models.JSONField(default=dict, blank=True)

    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default='OPEN', db_index=True)
    resolution_notes = models.TextField(blank=True, default='')
    proposed_action = models.JSONField(default=dict, blank=True)
    draft_voucher = models.ForeignKey(
        'accounting.Voucher', on_delete=models.SET_NULL, null=True, blank=True, related_name='reconciliation_drafts'
    )

    resolved_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='resolved_statement_discrepancies')
    resolved_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['reconciliation', 'status', 'discrepancy_type']),
            models.Index(fields=['company', 'status']),
        ]


class StatementReconciliationAuditLog(models.Model):
    """Immutable audit log for all counterparty statement reconciliation actions."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    reconciliation = models.ForeignKey(StatementReconciliation, on_delete=models.CASCADE, related_name='audit_logs')
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='statement_reconciliation_audit_logs')
    actor = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='statement_reconciliation_actions')
    action = models.CharField(max_length=80, db_index=True)
    details = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['reconciliation', '-created_at']),
        ]
