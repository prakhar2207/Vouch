import uuid
from decimal import Decimal
from django.db import models
from django.db.models import Q
from django.core.exceptions import ValidationError
from django.db.models.signals import pre_delete
from django.dispatch import receiver
from apps.companies.models import Company
from apps.accounts.models import User
from apps.ledgers.models import Ledger
from apps.inventory.models import Product


class ProtectedVoucherQuerySet(models.QuerySet):
    """Guarantees QuerySet.delete() cannot delete posted or historical accounting vouchers."""
    def delete(self):
        for obj in self:
            if obj.status in ['POSTED', 'EXPORTED', 'FILED', 'CANCELLED']:
                raise ValidationError(
                    f"Statutory Accounting Invariant Violation: Cannot bulk-delete voucher '{obj.voucher_number}' "
                    f"in '{obj.status}' status. Accounting vouchers must be reversed via credit/debit notes or "
                    f"reversal journals, never hard-deleted."
                )
        return super().delete()


class ProtectedVoucherItemQuerySet(models.QuerySet):
    """Guarantees QuerySet.delete() cannot delete line items of posted or historical vouchers."""
    def delete(self):
        for item in self:
            if item.voucher and item.voucher.status in ['POSTED', 'EXPORTED', 'FILED', 'CANCELLED']:
                raise ValidationError(
                    f"Statutory Accounting Invariant Violation: Cannot delete line item of voucher '{item.voucher.voucher_number}' "
                    f"in '{item.voucher.status}' status."
                )
        return super().delete()


class ProtectedLedgerEntryQuerySet(models.QuerySet):
    """Guarantees QuerySet.delete() cannot delete ledger entries of posted or historical vouchers."""
    def delete(self):
        for entry in self:
            if entry.voucher and entry.voucher.status in ['POSTED', 'EXPORTED', 'FILED', 'CANCELLED']:
                raise ValidationError(
                    f"Statutory Accounting Invariant Violation: Cannot delete ledger entry of voucher '{entry.voucher.voucher_number}' "
                    f"in '{entry.voucher.status}' status."
                )
        return super().delete()

class FinancialYear(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='financial_years')
    name = models.CharField(max_length=50)  # e.g. "1-Apr-2026 to 31-Mar-2027" or "FY 2026-27"
    code = models.CharField(max_length=10)  # e.g. "26-27"
    start_date = models.DateField()         # e.g. 2026-04-01
    end_date = models.DateField()           # e.g. 2027-03-31
    is_closed = models.BooleanField(default=False)
    is_split_archived = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('company', 'code')
        ordering = ['start_date']

    def __str__(self):
        return f"{self.name} ({self.company.name})"


class VoucherSequence(models.Model):
    VOUCHER_TYPE_CHOICES = (
        ('SALES', 'Sales'),
        ('PURCHASE', 'Purchase'),
        ('PAYMENT', 'Payment'),
        ('RECEIPT', 'Receipt'),
        ('CONTRA', 'Contra'),
        ('JOURNAL', 'Journal'),
        ('CREDIT_NOTE', 'Credit Note'),
        ('DEBIT_NOTE', 'Debit Note'),
        ('OPENING', 'Opening Balance'),
        ('OPENING_INVOICE', 'Opening Invoice'),
        ('OPENING_BILL', 'Opening Bill'),
        ('PROFORMA', 'Proforma Invoice'),
        ('QUOTATION', 'Quotation / Estimate'),
    )

    METHOD_CHOICES = (
        ('AUTOMATIC', 'Automatic (Sequential)'),
        ('MANUAL', 'Manual Override'),
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='voucher_sequences')
    financial_year = models.ForeignKey(FinancialYear, on_delete=models.CASCADE, related_name='sequences')
    voucher_type = models.CharField(max_length=20, choices=VOUCHER_TYPE_CHOICES)
    method = models.CharField(max_length=20, choices=METHOD_CHOICES, default='AUTOMATIC')
    prefix = models.CharField(max_length=10, default='INV')
    suffix = models.CharField(max_length=10, blank=True, default="")
    starting_number = models.PositiveIntegerField(default=1)
    last_number = models.PositiveIntegerField(default=0)
    width = models.PositiveIntegerField(default=4)  # Zero-padding width (e.g. 0001)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('company', 'financial_year', 'voucher_type')

    def __str__(self):
        return f"{self.company.name} | {self.financial_year.code} | {self.voucher_type} -> {self.last_number}"


class LedgerBalance(models.Model):
    TYPE_CHOICES = (
        ('DR', 'Debit'),
        ('CR', 'Credit'),
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    ledger = models.ForeignKey(Ledger, on_delete=models.CASCADE, related_name='year_balances')
    financial_year = models.ForeignKey(FinancialYear, on_delete=models.CASCADE, related_name='ledger_balances')
    opening_balance = models.DecimalField(max_digits=15, decimal_places=2, default=0.00)
    opening_type = models.CharField(max_length=2, choices=TYPE_CHOICES, default='DR')
    closing_balance = models.DecimalField(max_digits=15, decimal_places=2, default=0.00)
    closing_type = models.CharField(max_length=2, choices=TYPE_CHOICES, default='DR')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('ledger', 'financial_year')

    def __str__(self):
        return f"{self.ledger.name} | {self.financial_year.code} | Op: {self.opening_type} {self.opening_balance} | Cl: {self.closing_type} {self.closing_balance}"


class Voucher(models.Model):
    VOUCHER_TYPE_CHOICES = (
        ('CONTRA', 'Contra'),
        ('PAYMENT', 'Payment'),
        ('RECEIPT', 'Receipt'),
        ('JOURNAL', 'Journal'),
        ('SALES', 'Sales'),
        ('PURCHASE', 'Purchase'),
        ('CREDIT_NOTE', 'Credit Note'),
        ('DEBIT_NOTE', 'Debit Note'),
        ('OPENING', 'Opening Balance'),
        ('OPENING_INVOICE', 'Opening Invoice'),
        ('OPENING_BILL', 'Opening Bill'),
    )
    
    STATUS_CHOICES = (
        ('DRAFT', 'Draft'),
        ('VALIDATING', 'Validating'),
        ('POSTED', 'Posted'),
        ('CANCELLED', 'Cancelled'),
        ('SUPERSEDED', 'Superseded'),
        ('REVERSED', 'Reversed'),
        ('CORRECTED', 'Corrected'),
    )

    CORRECTION_TYPE_CHOICES = (
        ('CLERICAL', 'Clerical / Typo'),
        ('QUANTITY', 'Wrong Quantity'),
        ('RATE', 'Wrong Price / Rate'),
        ('PRODUCT', 'Wrong Product'),
        ('CUSTOMER', 'Wrong Customer Details'),
        ('GST', 'Wrong GST'),
        ('DATE', 'Wrong Date'),
        ('PAYMENT', 'Payment Adjustment'),
        ('OTHER', 'Other'),
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='vouchers')
    financial_year = models.ForeignKey(FinancialYear, on_delete=models.PROTECT, null=True, blank=True, related_name='vouchers')
    voucher_type = models.CharField(max_length=20, choices=VOUCHER_TYPE_CHOICES)
    voucher_number = models.CharField(max_length=100)
    external_invoice_number = models.CharField(max_length=100, null=True, blank=True, db_index=True)
    reversal_voucher = models.ForeignKey('self', on_delete=models.SET_NULL, null=True, blank=True, related_name='reverses_vouchers')
    corrects_voucher = models.ForeignKey('self', on_delete=models.SET_NULL, null=True, blank=True, related_name='corrected_by_vouchers')
    original_invoice = models.ForeignKey('self', on_delete=models.SET_NULL, null=True, blank=True, related_name='credit_debit_notes', help_text="Original invoice referenced by Credit/Debit Note")
    is_reverse_charge = models.BooleanField(default=False, db_default=False, db_index=True, help_text="Reverse Charge Mechanism (RCM) applicable under GST Section 9(3) or 9(4)")
    tds_section = models.CharField(max_length=20, null=True, blank=True, help_text="TDS section applied (e.g. 194C, 194J, 194Q)")
    tds_rate = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True, help_text="TDS rate percentage applied")
    tds_amount = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'), db_default=Decimal('0.00'), help_text="Total TDS deducted on this voucher")
    tds_ledger = models.ForeignKey('ledgers.Ledger', on_delete=models.SET_NULL, null=True, blank=True, related_name='tds_vouchers', help_text="Ledger tracking TDS Payable for this voucher")
    
    # Statutory Advance Receipt & GST Adjustment Fields (GST Section 31(3)(d) & GSTR-1 Table 11)
    is_advance = models.BooleanField(default=False, db_default=False, db_index=True, help_text="True if this receipt/payment represents an Advance subject to GST advance rules")
    advance_tax_rate = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal('0.00'), db_default=Decimal('0.00'), null=True, blank=True, help_text="GST rate applicable on the advance")
    advance_tax_amount = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'), db_default=Decimal('0.00'), help_text="Total GST tax component included in advance")
    advance_cgst = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'), db_default=Decimal('0.00'))
    advance_sgst = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'), db_default=Decimal('0.00'))
    advance_igst = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'), db_default=Decimal('0.00'))
    advance_adjusted_amount = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'), db_default=Decimal('0.00'), help_text="Cumulative advance knocked off against tax invoices")
    
    # Revision / History relationships (P0 & P1)
    revision_of = models.ForeignKey('self', on_delete=models.SET_NULL, null=True, blank=True, related_name='revisions')
    superseded_by = models.ForeignKey('self', on_delete=models.SET_NULL, null=True, blank=True, related_name='supersedes')
    revision_number = models.PositiveIntegerField(default=1)
    correction_reason = models.TextField(null=True, blank=True)
    correction_type = models.CharField(max_length=30, choices=CORRECTION_TYPE_CHOICES, null=True, blank=True)
    corrected_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='voucher_corrections')
    corrected_at = models.DateTimeField(null=True, blank=True)
    voucher_date = models.DateField()
    due_date = models.DateField(null=True, blank=True)
    reference_number = models.CharField(max_length=100, null=True, blank=True)
    party_ledger = models.ForeignKey(Ledger, on_delete=models.PROTECT, null=True, blank=True, related_name='party_vouchers')
    
    # Ad-hoc Buyer Details for Cash / Counter Sales (decoupled from Sundry Debtors)
    buyer_name = models.CharField(max_length=255, null=True, blank=True)
    buyer_address = models.TextField(null=True, blank=True)
    buyer_gstin = models.CharField(max_length=15, null=True, blank=True)
    buyer_state_code = models.CharField(max_length=10, null=True, blank=True)
    buyer_phone = models.CharField(max_length=20, null=True, blank=True)
    buyer_email = models.EmailField(max_length=255, null=True, blank=True)

    # Vendor ITC Risk Shield Fields
    ITC_MATCH_CHOICES = (
        ('UNCHECKED', 'Unchecked'),
        ('DATA_UNAVAILABLE', 'Statement Data Unavailable'),
        ('UNMAPPED_GSTIN', 'Unmapped GSTIN'),
        ('MATCHED', 'Matched in 2B'),
        ('MISMATCHED', 'Mismatch with 2B'),
        ('MISSING_IN_2B', 'Missing in 2B'),
        ('REVIEW_REQUIRED', 'Review Required'),
        ('LATER_PERIOD_MATCH', 'Matched in Later Period'),
        ('AMENDED', 'Amended in Later Period'),
        ('NOT_YET_REFLECTED', 'Not Yet Reflected in 2B'),
    )
    itc_match_status = models.CharField(max_length=30, choices=ITC_MATCH_CHOICES, default='UNCHECKED', null=True, blank=True)
    itc_held_amount = models.DecimalField(max_digits=15, decimal_places=2, default=0.00, null=True, blank=True)
    itc_notes = models.TextField(null=True, blank=True)
    itc_gstin_attributed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='itc_attributed_vouchers')
    itc_gstin_attributed_at = models.DateTimeField(null=True, blank=True)
    itc_gstin_attribution_source = models.CharField(max_length=50, null=True, blank=True)
    
    narration = models.TextField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='DRAFT')
    total_amount = models.DecimalField(max_digits=15, decimal_places=2, default=0.00)
    attachment_data = models.TextField(null=True, blank=True)
    attachment_mime = models.CharField(max_length=100, null=True, blank=True)
    created_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name='created_vouchers')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    version = models.PositiveIntegerField(default=1, db_default=1, db_index=True, help_text="Optimistic Concurrency Control monotonic counter")

    class Meta:
        unique_together = ('company', 'financial_year', 'voucher_number')
        indexes = [
            models.Index(fields=['company', 'financial_year', 'voucher_number']),
            models.Index(fields=['company', 'voucher_date']),
            models.Index(fields=['company', 'status', 'voucher_date']),
            models.Index(fields=['company', 'status']),
            models.Index(fields=['company', 'party_ledger', 'voucher_date']),
            models.Index(fields=['company', 'party_ledger', 'status']),
            models.Index(fields=['company', 'voucher_type', 'voucher_date']),
            models.Index(fields=['company', 'voucher_type', 'status', 'voucher_date']),
            models.Index(fields=['company', 'updated_at']),
        ]

    def clean(self):
        # Validation is handled explicitly by VoucherService.post_voucher
        # to avoid expensive N+1 queries during simple saves.
        pass

    def save(self, *args, **kwargs):
        if not self.version:
            self.version = 1
        self.clean()
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        if self.status in ['POSTED', 'EXPORTED', 'FILED', 'CANCELLED']:
            from django.core.exceptions import ValidationError
            raise ValidationError(
                f"Statutory Accounting Invariant Violation: Cannot delete voucher '{self.voucher_number}' "
                f"in '{self.status}' status. Accounting vouchers must be reversed via credit/debit notes or "
                f"reversal journals, never hard-deleted."
            )
        super().delete(*args, **kwargs)

    objects = ProtectedVoucherQuerySet.as_manager()

    def __str__(self):
        return f"{self.voucher_number} - {self.company.name}"

class VoucherItem(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    voucher = models.ForeignKey(Voucher, on_delete=models.CASCADE, related_name='items')
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name='voucher_items')
    warehouse = models.ForeignKey('inventory.Warehouse', on_delete=models.PROTECT, null=True, blank=True, related_name='voucher_items')
    quantity = models.DecimalField(max_digits=15, decimal_places=2)
    rate = models.DecimalField(max_digits=15, decimal_places=2)
    discount_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0.00)
    discount_amount = models.DecimalField(max_digits=15, decimal_places=2, default=0.00)
    taxable_amount = models.DecimalField(max_digits=15, decimal_places=2, default=0.00)
    gst_rate = models.DecimalField(max_digits=5, decimal_places=2, default=0.00)
    
    # Historical Tax Snapshots
    cgst_rate = models.DecimalField(max_digits=5, decimal_places=2, default=0.00)
    sgst_rate = models.DecimalField(max_digits=5, decimal_places=2, default=0.00)
    igst_rate = models.DecimalField(max_digits=5, decimal_places=2, default=0.00)
    cess_rate = models.DecimalField(max_digits=5, decimal_places=2, default=0.00)
    cgst_amount = models.DecimalField(max_digits=15, decimal_places=2, default=0.00)
    sgst_amount = models.DecimalField(max_digits=15, decimal_places=2, default=0.00)
    igst_amount = models.DecimalField(max_digits=15, decimal_places=2, default=0.00)
    cess_amount = models.DecimalField(max_digits=15, decimal_places=2, default=0.00)
    hsn_code = models.CharField(max_length=50, null=True, blank=True)
    description = models.TextField(null=True, blank=True)
    
    total_amount = models.DecimalField(max_digits=15, decimal_places=2, default=0.00)

    objects = ProtectedVoucherItemQuerySet.as_manager()

    def delete(self, *args, **kwargs):
        if self.voucher and self.voucher.status in ['POSTED', 'EXPORTED', 'FILED', 'CANCELLED']:
            from django.core.exceptions import ValidationError
            raise ValidationError(
                f"Statutory Accounting Invariant Violation: Cannot delete line item of voucher '{self.voucher.voucher_number}' "
                f"in '{self.voucher.status}' status."
            )
        super().delete(*args, **kwargs)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(quantity__gte=0),
                name='chk_voucher_item_quantity_positive'
            ),
            models.CheckConstraint(
                condition=models.Q(rate__gte=0),
                name='chk_voucher_item_rate_positive'
            ),
            models.CheckConstraint(
                condition=models.Q(discount_percent__gte=0) & models.Q(discount_percent__lte=100),
                name='chk_voucher_item_discount_pct_range'
            ),
        ]
    
    def __str__(self):
        return f"{self.product.name} x {self.quantity} on {self.voucher.voucher_number}"

class LedgerEntry(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='ledger_entries', null=True, blank=True)
    voucher = models.ForeignKey(Voucher, on_delete=models.CASCADE, related_name='ledger_entries')
    ledger = models.ForeignKey(Ledger, on_delete=models.PROTECT, related_name='entries')
    debit_amount = models.DecimalField(max_digits=15, decimal_places=2, default=0.00)
    credit_amount = models.DecimalField(max_digits=15, decimal_places=2, default=0.00)
    narration = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = ProtectedLedgerEntryQuerySet.as_manager()

    def delete(self, *args, **kwargs):
        if self.voucher and self.voucher.status in ['POSTED', 'EXPORTED', 'FILED', 'CANCELLED']:
            from django.core.exceptions import ValidationError
            raise ValidationError(
                f"Statutory Accounting Invariant Violation: Cannot delete ledger entry of voucher '{self.voucher.voucher_number}' "
                f"in '{self.voucher.status}' status."
            )
        super().delete(*args, **kwargs)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(debit_amount__gte=0),
                name='chk_ledger_entry_debit_positive'
            ),
            models.CheckConstraint(
                condition=models.Q(credit_amount__gte=0),
                name='chk_ledger_entry_credit_positive'
            ),
            models.CheckConstraint(
                condition=~(models.Q(debit_amount__gt=0) & models.Q(credit_amount__gt=0)),
                name='chk_ledger_entry_not_both_dr_and_cr'
            ),
        ]
        indexes = [
            models.Index(fields=['company', 'ledger', 'created_at']),
            models.Index(fields=['company', 'ledger']),
            models.Index(fields=['voucher', 'ledger']),
            models.Index(fields=['company', 'ledger', 'voucher']),
        ]

    def save(self, *args, **kwargs):
        if not self.company_id and self.voucher_id:
            self.company_id = self.voucher.company_id
        super().save(*args, **kwargs)

    def __str__(self):
        return f"VCH: {self.voucher.voucher_number} | LDR: {self.ledger.name} | DR: {self.debit_amount} | CR: {self.credit_amount}"


class PaymentAllocation(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='payment_allocations')
    payment_voucher = models.ForeignKey(Voucher, on_delete=models.CASCADE, related_name='allocations_made')
    invoice_voucher = models.ForeignKey(Voucher, on_delete=models.CASCADE, related_name='allocations_received')
    allocated_amount = models.DecimalField(max_digits=15, decimal_places=2)
    adjusted_advance_tax = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'), db_default=Decimal('0.00'), help_text="GST advance tax knocked off by this allocation for GSTR-1 Table 11B")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(allocated_amount__gt=0),
                name='chk_payment_allocation_positive'
            ),
        ]
        indexes = [
            models.Index(fields=['company', 'payment_voucher']),
            models.Index(fields=['company', 'invoice_voucher']),
        ]

    def __str__(self):
        return f"Allocation: {self.payment_voucher.voucher_number} -> {self.invoice_voucher.voucher_number} (₹{self.allocated_amount})"


class PaymentAllocationTask(models.Model):
    """
    Durable tracking for background or deferred payment voucher allocation.
    Maintains state across partial settlements, retry attempts, and reconciliation failures.
    Ensures allocation failures do not get silently lost in unstructured text notes.
    """
    STATUS_CHOICES = (
        ('PENDING', 'Pending'),
        ('PARTIALLY_ALLOCATED', 'Partially Allocated'),
        ('COMPLETED', 'Completed'),
        ('FAILED', 'Failed'),
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='payment_allocation_tasks')
    payment_voucher = models.ForeignKey(Voucher, on_delete=models.CASCADE, related_name='allocation_tasks')
    preferred_invoice = models.ForeignKey(Voucher, on_delete=models.SET_NULL, null=True, blank=True, related_name='preferred_allocation_tasks')
    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default='PENDING', db_index=True)
    target_amount = models.DecimalField(max_digits=15, decimal_places=2, default=0.00)
    allocated_amount = models.DecimalField(max_digits=15, decimal_places=2, default=0.00)
    remaining_amount = models.DecimalField(max_digits=15, decimal_places=2, default=0.00)
    retry_count = models.PositiveIntegerField(default=0)
    last_error = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['company', 'status']),
            models.Index(fields=['payment_voucher', 'status']),
        ]

    def __str__(self):
        return f"Task #{self.id} | {self.payment_voucher.voucher_number} ({self.status}) - ₹{self.allocated_amount}/₹{self.target_amount}"




class OfflineCommand(models.Model):
    STATUS_CHOICES = (
        ('RECEIVED', 'Received'),
        ('PROCESSING', 'Processing'),
        ('PROCESSED', 'Processed'),
        ('FAILED', 'Failed'),
        ('CONFLICT', 'Conflict'),
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    command_id = models.CharField(max_length=100, unique=True, db_index=True)
    device_id = models.CharField(max_length=100, null=True, blank=True)
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='offline_commands')
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='offline_commands')
    command_type = models.CharField(max_length=50)  # e.g., 'CREATE_SALE', 'CREATE_PURCHASE', 'CREATE_PAYMENT'
    payload = models.JSONField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='RECEIVED')
    result_voucher = models.ForeignKey(Voucher, on_delete=models.SET_NULL, null=True, blank=True, related_name='originating_command')
    error_code = models.CharField(max_length=50, null=True, blank=True)
    error_message = models.TextField(null=True, blank=True)
    retry_count = models.PositiveIntegerField(default=0)
    failed_at = models.DateTimeField(null=True, blank=True)
    client_created_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    processed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['created_at']
        indexes = [
            models.Index(fields=['company', 'command_type', 'status']),
        ]

    def __str__(self):
        return f"Command {self.command_id} ({self.command_type}) - {self.status}"


class InwardVoucherRequest(models.Model):
    STATUS_CHOICES = (
        ('PENDING', 'Pending'),
        ('ACCEPTED', 'Accepted'),
        ('REJECTED', 'Rejected'),
        ('DISPUTED', 'Disputed'),
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    source_company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='outgoing_edi_requests')
    target_company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='incoming_edi_requests')
    source_voucher = models.ForeignKey(Voucher, on_delete=models.CASCADE, related_name='edi_requests')
    payload = models.JSONField(help_text="Snapshot of invoice lines, amounts, taxes, HSN codes")
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='PENDING', db_index=True)
    digital_signature_hash = models.CharField(max_length=64, null=True, blank=True)
    signed_at = models.DateTimeField(null=True, blank=True)
    created_purchase_voucher = models.OneToOneField(Voucher, on_delete=models.SET_NULL, null=True, blank=True, related_name='inward_edi_request')
    rejection_reason = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(
                fields=['source_voucher', 'target_company'],
                name='unique_edi_request_per_voucher_target',
            ),
        ]

    def __str__(self):
        return f"EDI #{self.id} | {self.source_company.name} -> {self.target_company.name} ({self.status})"


class BankStatementImport(models.Model):
    STATUS_CHOICES = (
        ('PENDING', 'Pending'),
        ('PROCESSING', 'Processing'),
        ('COMPLETED', 'Completed'),
        ('PARTIAL', 'Partial with Warnings'),
        ('FAILED', 'Failed'),
    )

    FORMAT_CHOICES = (
        ('CSV', 'CSV Statement'),
        ('XLSX', 'Excel Spreadsheet (XLSX)'),
        ('XLS', 'Excel Spreadsheet (XLS)'),
        ('PDF', 'PDF Statement'),
        ('IMAGE', 'Scanned Statement / Image'),
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='bank_statement_imports')
    bank_ledger = models.ForeignKey(Ledger, on_delete=models.PROTECT, related_name='statement_imports')
    source_file_name = models.CharField(max_length=255)
    file_hash = models.CharField(max_length=64, null=True, blank=True, db_index=True)
    file_format = models.CharField(max_length=20, choices=FORMAT_CHOICES, default='CSV')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='PENDING')
    total_rows = models.PositiveIntegerField(default=0)
    successful_rows = models.PositiveIntegerField(default=0)
    unresolved_rows = models.PositiveIntegerField(default=0)
    failed_rows = models.PositiveIntegerField(default=0)
    error_summary = models.JSONField(default=list, blank=True)
    opening_balance = models.DecimalField(max_digits=15, decimal_places=2, null=True, blank=True)
    closing_balance = models.DecimalField(max_digits=15, decimal_places=2, null=True, blank=True)
    calculated_closing_balance = models.DecimalField(max_digits=15, decimal_places=2, null=True, blank=True)
    balance_chain_valid = models.BooleanField(default=True)
    discrepancy_amount = models.DecimalField(max_digits=15, decimal_places=2, default=0.00)
    statement_start_date = models.DateField(null=True, blank=True)
    statement_end_date = models.DateField(null=True, blank=True)
    is_excluded = models.BooleanField(default=False, db_index=True)
    exclusion_reason = models.TextField(blank=True, null=True)
    excluded_at = models.DateTimeField(blank=True, null=True)
    excluded_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='excluded_statement_imports')
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='bank_imports')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['company', 'bank_ledger', '-created_at']),
            models.Index(fields=['company', 'is_excluded']),
        ]

    def __str__(self):
        return f"Import {self.source_file_name} ({self.status}) - {self.successful_rows}/{self.total_rows} rows"


class BankTransaction(models.Model):
    STATUS_CHOICES = (
        ('UNPROCESSED', 'Unprocessed'),
        ('MATCHED_AUTO', 'Matched (Automatic)'),
        ('MATCHED_SUGGESTED', 'Matched (Suggested)'),
        ('UNRESOLVED', 'Unresolved'),
        ('RECONCILED', 'Reconciled'),
        ('IGNORED', 'Ignored'),
        ('EXCLUDED', 'Excluded'),
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='bank_transactions')
    statement_import = models.ForeignKey(BankStatementImport, on_delete=models.SET_NULL, null=True, blank=True, related_name='transactions')
    bank_ledger = models.ForeignKey(Ledger, on_delete=models.PROTECT, related_name='bank_transactions')
    transaction_date = models.DateField(db_index=True)
    value_date = models.DateField(null=True, blank=True)
    description = models.TextField()
    normalized_narration = models.CharField(max_length=500, db_index=True)
    reference_number = models.CharField(max_length=100, null=True, blank=True, db_index=True)
    fingerprint = models.CharField(max_length=64, null=True, blank=True, db_index=True)
    debit_amount = models.DecimalField(max_digits=15, decimal_places=2, default=0.00)
    credit_amount = models.DecimalField(max_digits=15, decimal_places=2, default=0.00)
    raw_debit_amount = models.DecimalField(max_digits=15, decimal_places=2, null=True, blank=True)
    raw_credit_amount = models.DecimalField(max_digits=15, decimal_places=2, null=True, blank=True)
    user_classification = models.CharField(max_length=50, blank=True, default='')
    is_refund = models.BooleanField(default=False)
    balance = models.DecimalField(max_digits=15, decimal_places=2, null=True, blank=True)
    source_file = models.CharField(max_length=255, blank=True)
    source_page = models.IntegerField(null=True, blank=True)
    extraction_confidence = models.FloatField(default=1.0)
    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default='UNPROCESSED', db_index=True)
    is_excluded = models.BooleanField(default=False, db_index=True)
    exclusion_reason = models.TextField(blank=True, null=True)
    excluded_at = models.DateTimeField(blank=True, null=True)
    excluded_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='excluded_bank_transactions')
    matched_party = models.ForeignKey(Ledger, on_delete=models.SET_NULL, null=True, blank=True, related_name='matched_bank_transactions')
    matched_voucher = models.ForeignKey(Voucher, on_delete=models.SET_NULL, null=True, blank=True, related_name='reconciled_bank_transactions')
    matched_invoice = models.ForeignKey(Voucher, on_delete=models.SET_NULL, null=True, blank=True, related_name='invoice_bank_transactions')
    match_confidence = models.FloatField(default=0.0)
    match_notes = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        # Immutable source evidence preservation:
        # Populate raw_debit_amount and raw_credit_amount on initial creation
        if self.raw_debit_amount is None and self.debit_amount is not None:
            self.raw_debit_amount = self.debit_amount
        if self.raw_credit_amount is None and self.credit_amount is not None:
            self.raw_credit_amount = self.credit_amount
        super().save(*args, **kwargs)

    class Meta:
        ordering = ['-transaction_date', '-created_at']
        indexes = [
            models.Index(fields=['company', 'transaction_date']),
            models.Index(fields=['company', 'status']),
            models.Index(fields=['company', 'is_excluded', 'status']),
            models.Index(fields=['company', 'reference_number']),
            models.Index(fields=['company', 'bank_ledger', 'transaction_date']),
            models.Index(fields=['company', 'fingerprint']),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(debit_amount__gte=0) & Q(credit_amount__gte=0),
                name='bank_tx_non_negative_amounts'
            ),
            models.CheckConstraint(
                condition=~Q(debit_amount__gt=0, credit_amount__gt=0),
                name='bank_tx_not_both_debit_and_credit'
            ),
            models.CheckConstraint(
                condition=Q(debit_amount__gt=0) | Q(credit_amount__gt=0),
                name='bank_tx_at_least_one_positive_amount'
            ),
            models.UniqueConstraint(
                fields=['company', 'bank_ledger', 'fingerprint'],
                condition=Q(fingerprint__isnull=False) & ~Q(fingerprint=''),
                name='unique_company_bank_tx_fingerprint'
            )
        ]

    def __str__(self):
        amount = self.credit_amount if self.credit_amount > 0 else -self.debit_amount
        return f"{self.transaction_date} | ₹{amount} | {self.normalized_narration[:40]} ({self.status})"


class PartyMapping(models.Model):
    MAPPING_TYPE_CHOICES = (
        ('UPI', 'UPI ID'),
        ('BANK_ACCOUNT', 'Bank Account / IFSC'),
        ('NARRATION', 'Narration Keyword / Entity'),
        ('EXPENSE_CATEGORY', 'Expense Category'),
        ('RECURRING_CHARGE', 'Recurring Charge'),
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='party_mappings')
    pattern = models.CharField(max_length=255)
    normalized_pattern = models.CharField(max_length=255, db_index=True)
    party = models.ForeignKey(Ledger, on_delete=models.CASCADE, related_name='learned_mappings')
    mapping_type = models.CharField(max_length=50, choices=MAPPING_TYPE_CHOICES, default='NARRATION')
    confirmed_by_user = models.BooleanField(default=True)
    confidence = models.FloatField(default=1.0)
    usage_count = models.PositiveIntegerField(default=1)
    last_used = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('company', 'normalized_pattern', 'mapping_type')
        indexes = [
            models.Index(fields=['company', 'mapping_type', 'normalized_pattern']),
        ]

    def __str__(self):
        return f"{self.pattern} -> {self.party.name} ({self.mapping_type}, count={self.usage_count})"


class AccountingFinding(models.Model):
    SEVERITY_CHOICES = (
        ('CRITICAL', 'Critical'),
        ('WARNING', 'Warning'),
        ('INFO', 'Info'),
    )

    CATEGORY_CHOICES = (
        ('TRIAL_BALANCE', 'Trial Balance Equilibrium'),
        ('WRONG_PARTY', 'Possible Wrong Party'),
        ('DUPLICATE', 'Duplicate Invoices/Bills'),
        ('BANK', 'Bank Reconciliation Mismatch'),
        ('PAYMENT', 'Payment Allocation Anomaly'),
        ('GST', 'GST Rate or State Mismatch'),
        ('INVENTORY', 'Inventory & Stock Discrepancy'),
        ('OPENING_BALANCE', 'Opening Balance Discrepancy'),
        ('NUMBERING', 'Voucher Numbering Sequence'),
        ('UNUSUAL_ACTIVITY', 'Unusual Business Activity'),
        ('MARGIN_RISK', 'Profit Margin & Pricing Alerts'),
        ('LIQUIDITY', 'Cash & Bank Liquidity Safety'),
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='accounting_findings')
    severity = models.CharField(max_length=20, choices=SEVERITY_CHOICES, db_index=True)
    category = models.CharField(max_length=50, choices=CATEGORY_CHOICES, db_index=True)
    title = models.CharField(max_length=255)
    description = models.TextField()
    evidence = models.JSONField(default=dict, blank=True)
    expected_state = models.TextField(blank=True)
    actual_state = models.TextField(blank=True)
    probable_cause = models.TextField(blank=True)
    suggested_action = models.TextField(blank=True)
    confidence = models.FloatField(default=0.90)
    fix_action = models.CharField(max_length=50, null=True, blank=True)
    fix_preview = models.JSONField(default=dict, blank=True)
    is_resolved = models.BooleanField(default=False, db_index=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolved_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='resolved_findings')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['company', 'is_resolved', 'severity']),
            models.Index(fields=['company', 'category']),
        ]

    def __str__(self):
        return f"[{self.severity}] {self.title} ({self.category})"


class SyncEvent(models.Model):
    id = models.BigAutoField(primary_key=True)
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='sync_events')
    entity_type = models.CharField(max_length=50)
    entity_id = models.UUIDField()
    operation = models.CharField(max_length=20)
    occurred_at = models.DateTimeField(auto_now_add=True)
    metadata = models.JSONField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=['company', 'id'])]
        ordering = ['id']


class InterCompanyEntry(models.Model):
    STATUS_CHOICES = (
        ('PENDING', 'Pending Mirror Entry'),
        ('ACCEPTED', 'Accepted & Posted'),
        ('REJECTED', 'Rejected'),
    )
    ENTRY_TYPE_CHOICES = (
        ('TRANSFER', 'Funds Transfer (Bank/Cash)'),
        ('EXPENSE_PAID_ON_BEHALF', 'Expense Paid on Behalf'),
        ('SALE_PURCHASE', 'Inter-Company Sale / Purchase'),
        ('TRIANGULAR_SETTLEMENT', 'Triangular Cross-Entity Settlement'),
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    source_company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='outgoing_intercompany_entries')
    target_company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='incoming_intercompany_entries')
    source_voucher = models.ForeignKey(Voucher, on_delete=models.CASCADE, related_name='source_intercompany_entries')
    target_voucher = models.ForeignKey(Voucher, on_delete=models.SET_NULL, null=True, blank=True, related_name='target_intercompany_entries')

    entry_type = models.CharField(max_length=50, choices=ENTRY_TYPE_CHOICES, default='TRANSFER')
    amount = models.DecimalField(max_digits=15, decimal_places=2)
    entry_date = models.DateField()
    narration = models.TextField(blank=True, default='')

    # Suggested Accounts for Target Company
    suggested_target_debit_ledger = models.ForeignKey(Ledger, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    suggested_target_credit_ledger = models.ForeignKey(Ledger, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')

    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='PENDING', db_index=True)
    rejection_reason = models.TextField(blank=True, default='')
    metadata = models.JSONField(default=dict, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolved_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='resolved_intercompany_entries')

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['target_company', 'status']),
            models.Index(fields=['source_company', 'status']),
        ]

    def __str__(self):
        return f"[{self.status}] {self.source_company.name} -> {self.target_company.name} (₹{self.amount})"


class IdempotencyRecord(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    scope_key = models.CharField(max_length=255, unique=True, db_index=True)
    company = models.ForeignKey(Company, on_delete=models.CASCADE, null=True, blank=True, related_name='idempotency_records')
    user = models.ForeignKey(User, on_delete=models.CASCADE, null=True, blank=True, related_name='idempotency_records')
    client_key = models.CharField(max_length=128, db_index=True)
    endpoint = models.CharField(max_length=255, db_index=True)
    method = models.CharField(max_length=10, default='POST')
    payload_hash = models.CharField(max_length=64)
    status = models.CharField(max_length=20, default='PROCESSING', db_index=True)  # PROCESSING, COMPLETED, FAILED
    response_code = models.PositiveIntegerField(null=True, blank=True)
    response_body = models.TextField(null=True, blank=True)
    response_headers = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['company', 'user', 'endpoint', 'client_key']),
            models.Index(fields=['created_at']),
        ]

    def __str__(self):
        return f"{self.scope_key} [{self.status}]"


# Proforma Invoices & Quotations
from .models_proforma import ProformaInvoice, ProformaItem


# =============================================================================
# Statutory Audit Deletion Protection Signals (Multi-Layer Defense)
# =============================================================================

@receiver(pre_delete, sender=Voucher)
def protect_voucher_pre_delete(sender, instance, **kwargs):
    if instance.status in ['POSTED', 'EXPORTED', 'FILED', 'CANCELLED']:
        raise ValidationError(
            f"Statutory Accounting Invariant Violation: Cannot delete voucher '{instance.voucher_number}' "
            f"in '{instance.status}' status. Accounting vouchers must be reversed via credit/debit notes or "
            f"reversal journals, never hard-deleted."
        )


@receiver(pre_delete, sender=VoucherItem)
def protect_voucher_item_pre_delete(sender, instance, **kwargs):
    if instance.voucher and instance.voucher.status in ['POSTED', 'EXPORTED', 'FILED', 'CANCELLED']:
        raise ValidationError(
            f"Statutory Accounting Invariant Violation: Cannot delete line item of voucher '{instance.voucher.voucher_number}' "
            f"in '{instance.voucher.status}' status."
        )


@receiver(pre_delete, sender=LedgerEntry)
def protect_ledger_entry_pre_delete(sender, instance, **kwargs):
    if instance.voucher and instance.voucher.status in ['POSTED', 'EXPORTED', 'FILED', 'CANCELLED']:
        raise ValidationError(
            f"Statutory Accounting Invariant Violation: Cannot delete ledger entry of voucher '{instance.voucher.voucher_number}' "
            f"in '{instance.voucher.status}' status."
        )


from .statement_recon_models import (  # noqa: E402, F401
    StatementMappingTemplate,
    StatementReconciliation,
    StatementImportBatch,
    StatementLine,
    InternalStatementSnapshot,
    StatementMatch,
    StatementMatchLine,
    StatementDiscrepancy,
    StatementReconciliationAuditLog,
)

