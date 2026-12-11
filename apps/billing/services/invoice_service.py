import io
import os
import logging
from decimal import Decimal
from typing import Optional, Tuple
from django.conf import settings
from django.utils import timezone
from django.db import IntegrityError, transaction

from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT

from apps.billing.models import BillingInvoice, InvoiceSequence, Subscription, PaymentTransaction

logger = logging.getLogger(__name__)


class InvoiceService:
    """
    Generates subscription billing tax invoices and PDF receipts for SaaS purchases.
    """

    @classmethod
    def generate_invoice_number(cls, prefix_code: str = "SL-INV") -> str:
        """
        Generates sequentially increasing invoice/credit-note number using a dedicated
        locked InvoiceSequence row per monthly series: SL-INV-{YYYY}{MM}-{seq:04d}.
        Safe under PostgreSQL READ COMMITTED concurrency even when the table is empty.
        Must be called inside transaction.atomic().
        """
        now = timezone.now()
        series_key = f"{prefix_code}-{now.year}{now.month:02d}"
        prefix = f"{series_key}-"

        # Ensure the counter row exists without failing under concurrent first-ever inserts
        try:
            with transaction.atomic():
                InvoiceSequence.objects.create(series_key=series_key, last_seq=0)
        except IntegrityError:
            pass

        seq_obj = InvoiceSequence.objects.select_for_update().get(series_key=series_key)

        # Backfill from any historical BillingInvoice rows if this series counter was just initialized
        if seq_obj.last_seq == 0:
            if prefix_code == "SL-CN":
                last_obj = (
                    BillingInvoice.objects.filter(credit_note_number__startswith=prefix)
                    .order_by('-credit_note_number')
                    .first()
                )
                last_str = last_obj.credit_note_number if last_obj else ""
            else:
                last_obj = (
                    BillingInvoice.objects.filter(invoice_number__startswith=prefix)
                    .order_by('-invoice_number')
                    .first()
                )
                last_str = last_obj.invoice_number if last_obj else ""

            if last_str:
                try:
                    seq_obj.last_seq = int(last_str.split('-')[-1])
                except Exception:
                    seq_obj.last_seq = 0

        seq_obj.last_seq += 1
        seq_obj.save(update_fields=['last_seq', 'updated_at'])
        return f"{prefix}{seq_obj.last_seq:04d}"

    @classmethod
    def create_invoice_for_transaction(
        cls,
        transaction_obj: PaymentTransaction,
        subscription_obj: Optional[Subscription] = None,
        razorpay_invoice_id: Optional[str] = None,
        cycle_number: Optional[int] = None,
        period_start=None,
        period_end=None,
    ) -> BillingInvoice:
        """
        Creates a BillingInvoice record and generates its PDF idempotently.
        Safe under concurrent webhook deliveries via transaction.atomic() + select_for_update().
        """
        if transaction_obj.transaction_type == 'subscription_auth':
            raise ValueError("Authentication-only transactions cannot generate a paid recurring BillingInvoice.")

        clean_rzp_inv = (razorpay_invoice_id or transaction_obj.razorpay_invoice_id or "").strip() or None

        with transaction.atomic():
            existing_invoice = BillingInvoice.objects.select_for_update().filter(transaction=transaction_obj).first()
            if existing_invoice:
                if clean_rzp_inv and not existing_invoice.razorpay_invoice_id:
                    existing_invoice.razorpay_invoice_id = clean_rzp_inv
                    existing_invoice.save(update_fields=['razorpay_invoice_id', 'updated_at'])
                return existing_invoice

            if clean_rzp_inv:
                existing_by_rzp = BillingInvoice.objects.select_for_update().filter(razorpay_invoice_id=clean_rzp_inv).first()
                if existing_by_rzp:
                    return existing_by_rzp

            company = transaction_obj.company
            user = transaction_obj.user
            sub = subscription_obj or transaction_obj.subscription
            plan = sub.plan if sub else None

            plan_name = plan.name if plan else "SriLekh Subscription"
            plan_desc = plan.description if plan else "SriLekh Cloud Accounting Subscription"
            p_start = period_start or (sub.current_period_start.date() if sub else timezone.localdate())
            p_end = period_end or (sub.current_period_end.date() if sub else timezone.localdate())

            # Base taxable amount vs 18% GST split
            total_paise = transaction_obj.amount_paise
            qty = max(1, int(sub.quantity or 1)) if sub else 1
            if plan and total_paise == plan.total_amount_paise * qty:
                taxable_paise = plan.base_amount_paise * qty
            else:
                taxable_paise = int(round(total_paise / 1.18))
            tax_paise = total_paise - taxable_paise

            # Check intra-state (UP state code '09') vs inter-state
            company_state = getattr(company, 'state_code', '') or ''
            is_intra_state = (company_state == '09')

            if is_intra_state:
                cgst_paise = tax_paise // 2
                sgst_paise = tax_paise - cgst_paise
                igst_paise = 0
            else:
                cgst_paise = 0
                sgst_paise = 0
                igst_paise = tax_paise

            inv_number = cls.generate_invoice_number()

            invoice = BillingInvoice.objects.create(
                invoice_number=inv_number,
                company=company,
                user=user,
                subscription=sub,
                transaction=transaction_obj,
                razorpay_invoice_id=clean_rzp_inv,
                razorpay_subscription_id=(sub.razorpay_subscription_id if sub else transaction_obj.razorpay_subscription_id) or "",
                razorpay_payment_id=transaction_obj.razorpay_payment_id or "",
                cycle_number=cycle_number,
                customer_name=company.name,
                customer_email=company.email or (user.email if user else ""),
                customer_address=f"{company.address}, {company.city} - {company.pincode}".strip(', -'),
                customer_gstin=company.gstin or "",
                plan_name=plan_name,
                plan_description=plan_desc,
                billing_period_start=p_start,
                billing_period_end=p_end,
                taxable_amount_paise=taxable_paise,
                cgst_amount_paise=cgst_paise,
                sgst_amount_paise=sgst_paise,
                igst_amount_paise=igst_paise,
                total_amount_paise=total_paise,
                currency=transaction_obj.currency,
                status='paid',
                invoice_date=timezone.localdate(),
            )

            # Generate and store PDF
            try:
                pdf_bytes = cls.render_invoice_pdf(invoice)
                invoice_dir = os.path.join(settings.MEDIA_ROOT, 'billing_invoices')
                os.makedirs(invoice_dir, exist_ok=True)
                file_name = f"{invoice.invoice_number}.pdf"
                file_path = os.path.join(invoice_dir, file_name)
                with open(file_path, 'wb') as f:
                    f.write(pdf_bytes)
                invoice.pdf_path = f"billing_invoices/{file_name}"
                invoice.save(update_fields=['pdf_path'])
            except Exception as e:
                logger.error(f"Failed to generate invoice PDF for {invoice.invoice_number}: {e}")

            return invoice

    @classmethod
    def mark_invoice_refunded(
        cls,
        transaction_obj: PaymentTransaction,
        refunded_amount_paise: Optional[int] = None,
    ) -> Optional[BillingInvoice]:
        """Reconciles a refund against the local BillingInvoice and assigns a credit note number."""
        with transaction.atomic():
            inv = BillingInvoice.objects.select_for_update().filter(transaction=transaction_obj).first()
            if not inv:
                return None
            refund_amt = int(refunded_amount_paise or inv.total_amount_paise)
            inv.refunded_amount_paise = min(inv.total_amount_paise, refund_amt)
            inv.status = 'refunded' if inv.refunded_amount_paise >= inv.total_amount_paise else 'partially_refunded'
            if not inv.credit_note_number:
                inv.credit_note_number = cls.generate_invoice_number(prefix_code="SL-CN")
            inv.save(update_fields=['refunded_amount_paise', 'status', 'credit_note_number', 'updated_at'])
            return inv

    @classmethod
    def render_invoice_pdf(cls, invoice: BillingInvoice) -> bytes:
        """
        Renders a clean, official PDF invoice using ReportLab.
        """
        from xml.sax.saxutils import escape
        from apps.documents.renderers.base import FONTS_LOADED, format_indian_number

        buffer = io.BytesIO()
        doc = SimpleDocTemplate(
            buffer,
            pagesize=A4,
            leftMargin=15 * mm,
            rightMargin=15 * mm,
            topMargin=15 * mm,
            bottomMargin=15 * mm
        )

        fnt = 'Roboto' if FONTS_LOADED else 'Helvetica'
        fnt_b = 'Roboto-Bold' if FONTS_LOADED else 'Helvetica-Bold'
        curr = '\u20B9' if FONTS_LOADED else 'Rs. '

        styles = getSampleStyleSheet()
        normal = ParagraphStyle('InvNormal', parent=styles['Normal'], fontName=fnt, fontSize=9, leading=12)
        bold_normal = ParagraphStyle('InvBoldNormal', parent=normal, fontName=fnt_b)
        th_left = ParagraphStyle('InvTHL', parent=normal, fontName=fnt_b, textColor=colors.white)
        th_right = ParagraphStyle('InvTHR', parent=normal, fontName=fnt_b, textColor=colors.white, alignment=TA_RIGHT)

        title_style = ParagraphStyle(
            'InvTitle',
            parent=styles['Heading1'],
            fontName=fnt_b,
            fontSize=18,
            leading=22,
            textColor=colors.HexColor('#162C5B'),
            alignment=TA_LEFT
        )

        sub_style = ParagraphStyle(
            'InvSub',
            parent=normal,
            fontName=fnt,
            fontSize=9,
            leading=12,
            textColor=colors.HexColor('#555555')
        )

        right_style = ParagraphStyle(
            'InvRight',
            parent=normal,
            fontName=fnt,
            fontSize=9,
            leading=12,
            alignment=TA_RIGHT
        )

        bold_right = ParagraphStyle(
            'InvBoldRight',
            parent=normal,
            fontName=fnt_b,
            fontSize=9,
            leading=12,
            alignment=TA_RIGHT
        )

        story = []

        # Header Table: Provider vs Invoice Meta
        provider_info = [
            Paragraph("<b>SriLekh Accounting Cloud</b>", bold_normal),
            Paragraph("SaaS Subscription Billing", sub_style),
            Paragraph("Website: https://srilekh.com", sub_style),
            Paragraph("Support: support@srilekh.com", sub_style),
        ]

        inv_date_str = invoice.invoice_date.strftime('%d/%m/%Y') if invoice.invoice_date else 'N/A'
        pay_ref = escape(str(invoice.transaction.razorpay_payment_id)) if invoice.transaction and invoice.transaction.razorpay_payment_id else 'N/A'
        status_label = escape(str(invoice.status or 'paid').replace('_', ' ').upper())

        invoice_meta = [
            Paragraph("<b>TAX INVOICE / RECEIPT</b>", title_style),
            Paragraph(f"<b>Invoice No:</b> {escape(str(invoice.invoice_number))}", right_style),
            Paragraph(f"<b>Date:</b> {inv_date_str}", right_style),
            Paragraph(f"<b>Status:</b> {status_label}", bold_right),
            Paragraph(f"<b>Payment Ref:</b> {pay_ref}", right_style),
        ]
        if invoice.razorpay_invoice_id:
            invoice_meta.append(
                Paragraph(f"<b>Razorpay Inv:</b> {escape(str(invoice.razorpay_invoice_id))}", right_style)
            )

        header_data = [[provider_info, invoice_meta]]
        header_table = Table(header_data, colWidths=[90 * mm, 90 * mm])
        header_table.setStyle(TableStyle([
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 10),
        ]))
        story.append(header_table)
        story.append(Spacer(1, 10))

        # Bill To Card (XML-escaped to prevent crashes on '&' in company names)
        cust_lines = [
            f"<b>Bill To:</b> {escape(str(invoice.customer_name or ''))}",
            f"<b>Email:</b> {escape(str(invoice.customer_email or ''))}",
        ]
        if invoice.customer_address:
            cust_lines.append(f"<b>Address:</b> {escape(str(invoice.customer_address))}")
        if invoice.customer_gstin:
            cust_lines.append(f"<b>GSTIN:</b> {escape(str(invoice.customer_gstin))}")

        bill_to_data = [[Paragraph("<br/>".join(cust_lines), normal)]]
        bill_to_table = Table(bill_to_data, colWidths=[180 * mm])
        bill_to_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#F8FAFC')),
            ('BOX', (0, 0), (-1, -1), 0.5, colors.HexColor('#E2E8F0')),
            ('PADDING', (0, 0), (-1, -1), 8),
        ]))
        story.append(bill_to_table)
        story.append(Spacer(1, 15))

        p_start = invoice.billing_period_start.strftime('%d/%m/%Y') if invoice.billing_period_start else ''
        p_end = invoice.billing_period_end.strftime('%d/%m/%Y') if invoice.billing_period_end else ''

        # Line Items Table
        items_data = [
            [
                Paragraph("<b>Description</b>", th_left),
                Paragraph("<b>Period</b>", th_left),
                Paragraph("<b>Taxable Amount</b>", th_right),
            ],
            [
                Paragraph(f"<b>{escape(str(invoice.plan_name or ''))}</b><br/>{escape(str(invoice.plan_description or ''))}", sub_style),
                Paragraph(f"{p_start} to {p_end}", sub_style),
                Paragraph(f"{curr}{format_indian_number(invoice.taxable_amount_rupees)}", right_style),
            ]
        ]

        # Taxes
        if invoice.cgst_amount_paise > 0 or invoice.sgst_amount_paise > 0:
            items_data.append([
                "", Paragraph("Central GST (CGST 9%)", sub_style),
                Paragraph(f"{curr}{format_indian_number(Decimal(invoice.cgst_amount_paise)/100)}", right_style)
            ])
            items_data.append([
                "", Paragraph("State GST (SGST 9%)", sub_style),
                Paragraph(f"{curr}{format_indian_number(Decimal(invoice.sgst_amount_paise)/100)}", right_style)
            ])
        elif invoice.igst_amount_paise > 0:
            items_data.append([
                "", Paragraph("Integrated GST (IGST 18%)", sub_style),
                Paragraph(f"{curr}{format_indian_number(Decimal(invoice.igst_amount_paise)/100)}", right_style)
            ])

        items_data.append([
            "", Paragraph("<b>Total Payable (INR)</b>", bold_normal),
            Paragraph(f"<b>{curr}{format_indian_number(invoice.total_amount_rupees)}</b>", bold_right)
        ])

        items_table = Table(items_data, colWidths=[80 * mm, 55 * mm, 45 * mm])
        items_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#162C5B')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#E2E8F0')),
            ('PADDING', (0, 0), (-1, -1), 6),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ]))
        story.append(items_table)
        story.append(Spacer(1, 20))

        # Footer notes
        footer_note = Paragraph(
            "This is a computer-generated tax invoice for SaaS subscription services provided by SriLekh. "
            "For billing inquiries or enterprise support, please contact billing@srilekh.com.",
            sub_style
        )
        story.append(footer_note)

        doc.build(story)
        buffer.seek(0)
        return buffer.getvalue()

    @classmethod
    def record_invoice_as_purchase_voucher(cls, invoice: BillingInvoice, user) -> Tuple[object, bool]:
        """
        Opt-in: Records a paid SriLekh subscription BillingInvoice as a PURCHASE Voucher
        (Software & SaaS Subscriptions expense + Input GST vs SriLekh Accounting Cloud creditor).
        Idempotent per (company, reference_number=invoice.invoice_number).
        """
        from django.core.exceptions import ValidationError
        from apps.accounting.models import Voucher, LedgerEntry
        from apps.accounting.services.sequence_service import InvoiceSequenceService
        from apps.ledgers.models import LedgerGroup, Ledger

        if invoice.status not in ('paid', 'partially_refunded'):
            raise ValidationError("Only paid subscription invoices can be recorded in Purchase Bills.")
        if (invoice.total_amount_paise or 0) <= 0:
            raise ValidationError("Zero-amount subscription invoices cannot be recorded as a purchase expense.")

        company = invoice.company

        with transaction.atomic():
            locked_inv = BillingInvoice.objects.select_for_update().get(id=invoice.id)

            existing = (
                Voucher.objects.filter(
                    company=company,
                    voucher_type='PURCHASE',
                    reference_number=locked_inv.invoice_number,
                )
                .exclude(status__in=['CANCELLED', 'REVERSED', 'SUPERSEDED'])
                .first()
            )
            if existing:
                return existing, False

            voucher_number, fy = InvoiceSequenceService.get_next_number(
                company, 'PURCHASE', locked_inv.invoice_date
            )

            creditor_group, _ = LedgerGroup.objects.get_or_create(
                company=company,
                name="Sundry Creditors",
                defaults={"nature": "LIABILITY"},
            )
            supplier_ledger, _ = Ledger.objects.get_or_create(
                company=company,
                name="SriLekh Accounting Cloud",
                defaults={
                    "group": creditor_group,
                    "ledger_type": "SUPPLIER",
                    "email": "billing@srilekh.com",
                },
            )

            expense_group, _ = LedgerGroup.objects.get_or_create(
                company=company,
                name="Indirect Expenses",
                defaults={"nature": "EXPENSE"},
            )
            expense_ledger, _ = Ledger.objects.get_or_create(
                company=company,
                name="Software & SaaS Subscriptions",
                defaults={
                    "group": expense_group,
                    "ledger_type": "EXPENSE",
                },
            )

            tax_group, _ = LedgerGroup.objects.get_or_create(
                company=company,
                name="Duties & Taxes",
                defaults={"nature": "LIABILITY"},
            )

            taxable = Decimal(locked_inv.taxable_amount_paise) / Decimal('100')
            cgst = Decimal(locked_inv.cgst_amount_paise) / Decimal('100')
            sgst = Decimal(locked_inv.sgst_amount_paise) / Decimal('100')
            igst = Decimal(locked_inv.igst_amount_paise) / Decimal('100')
            total = Decimal(locked_inv.total_amount_paise) / Decimal('100')

            # Guarantee exact double-entry equilibrium: Debits == Credits
            diff = total - (taxable + cgst + sgst + igst)
            if diff != Decimal('0.00'):
                taxable += diff

            narration = (
                f"SriLekh Subscription ({locked_inv.plan_name}) - "
                f"Invoice {locked_inv.invoice_number} "
                f"({locked_inv.billing_period_start} to {locked_inv.billing_period_end})"
            )

            vch = Voucher.objects.create(
                company=company,
                financial_year=fy,
                voucher_type='PURCHASE',
                voucher_number=voucher_number,
                reference_number=locked_inv.invoice_number,
                voucher_date=locked_inv.invoice_date,
                party_ledger=supplier_ledger,
                created_by=user,
                total_amount=total,
                status='POSTED',
                narration=narration,
            )

            if taxable > 0:
                LedgerEntry.objects.create(
                    company=company,
                    voucher=vch,
                    ledger=expense_ledger,
                    debit_amount=taxable,
                    credit_amount=Decimal('0.00'),
                )

            for tax_name, tax_amt in (
                ("Input CGST", cgst),
                ("Input SGST", sgst),
                ("Input IGST", igst),
            ):
                if tax_amt > 0:
                    tax_ldr, _ = Ledger.objects.get_or_create(
                        company=company,
                        name=tax_name,
                        defaults={"group": tax_group, "ledger_type": "TAX"},
                    )
                    LedgerEntry.objects.create(
                        company=company,
                        voucher=vch,
                        ledger=tax_ldr,
                        debit_amount=tax_amt,
                        credit_amount=Decimal('0.00'),
                    )

            LedgerEntry.objects.create(
                company=company,
                voucher=vch,
                ledger=supplier_ledger,
                debit_amount=Decimal('0.00'),
                credit_amount=total,
            )

            return vch, True
