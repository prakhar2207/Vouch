from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework import status
from rest_framework.exceptions import PermissionDenied
from django.core.exceptions import ValidationError

class _DuplicateConflictException(Exception):
    def __init__(self, dup_result):
        self.dup_result = dup_result
        super().__init__(dup_result.get("reason", "Potential duplicate transaction detected."))
from django.db import transaction, IntegrityError
from django.db.models import Q
from decimal import Decimal
from django.utils import timezone

from apps.companies.models import Company
from apps.ledgers.models import Ledger
from .services.sales_service import SalesInvoiceService
from .services.voucher_service import VoucherService
from .services.purchase_service import PurchaseInvoiceService
from .services.report_service import ReportService
from apps.accounts.permissions import (
    IsCompanyMember,
    IsCompanyAdmin,
    IsCompanyOwner,
    CanCreateSales,
    CanCreatePurchases,
    CanPostVoucher,
    CanCancelVoucher,
    CanManageLedgers,
    CanManageInventory,
    CanManageCompanySettings,
    user_has_company_roles
)

class CreateSalesInvoiceAPIView(APIView):
    permission_classes = [IsAuthenticated, CanCreateSales]

    def post(self, request):
        """
        Expects JSON:
        {
            "company_id": "uuid",
            "party_ledger_id": "uuid",
            "sales_ledger_id": "uuid",
            "cgst_ledger_id": "uuid",
            "sgst_ledger_id": "uuid",
            "igst_ledger_id": "uuid",
            "items": [
                {
                    "product_id": "uuid",
                    "quantity": "10.00",
                    "rate": "150.00",
                    "discount_percent": "5.00"
                }
            ],
            "post_immediately": true
        }
        """
        data = request.data
        try:
            # Validate required fields upfront to prevent unhandled KeyError → 500
            company_id = data.get('company_id')
            party_ledger_id = data.get('party_ledger_id')
            if not company_id:
                return Response({"success": False, "error": "company_id is required."}, status=400)
            if not party_ledger_id:
                return Response({"success": False, "error": "party_ledger_id is required."}, status=400)
            if not data.get('items'):
                return Response({"success": False, "error": "At least one invoice item is required."}, status=400)

            from apps.ledgers.models import LedgerGroup
            company = Company.objects.get(id=company_id, users__user=request.user)
            party_ledger = Ledger.objects.get(id=party_ledger_id, company=company)

            from apps.accounting.services.deduplication_engine import TransactionDeduplicationEngine
            allow_dup_override = TransactionDeduplicationEngine.authorize_and_resolve_duplicate_override(request, company, data)
            parse_bool = TransactionDeduplicationEngine.parse_bool_flag

            with transaction.atomic():
                # Resolve sales ledger
                sales_ledger = None
                sales_ledger_id = data.get('sales_ledger_id')
                if sales_ledger_id and str(sales_ledger_id).strip():
                    try:
                        sales_ledger = Ledger.objects.filter(id=sales_ledger_id, company=company).first()
                    except Exception:
                        sales_ledger = None
                if not sales_ledger:
                    sales_ledger = Ledger.objects.filter(company=company, ledger_type='SALES').first() or \
                                   Ledger.objects.filter(company=company, name__icontains='Sales').first()
                    if not sales_ledger:
                        income_grp, _ = LedgerGroup.objects.get_or_create(company=company, name='Sales Accounts', defaults={'nature': 'INCOME'})
                        sales_ledger, _ = Ledger.objects.get_or_create(company=company, name='Sales Account', defaults={'group': income_grp, 'ledger_type': 'SALES'})

                # Resolve tax ledgers
                tax_grp = None
                def get_or_create_duties_grp():
                    nonlocal tax_grp
                    if not tax_grp:
                        tax_grp, _ = LedgerGroup.objects.get_or_create(company=company, name='Duties & Taxes', defaults={'nature': 'LIABILITY'})
                    return tax_grp

                cgst_ledger = None
                cgst_id = data.get('cgst_ledger_id')
                if cgst_id and str(cgst_id).strip():
                    try:
                        cgst_ledger = Ledger.objects.filter(id=cgst_id, company=company).first()
                    except Exception:
                        cgst_ledger = None
                if not cgst_ledger or 'input' in cgst_ledger.name.lower():
                    cgst_ledger = SalesInvoiceService._get_or_create_output_tax_ledger(company, 'CGST')

                sgst_ledger = None
                sgst_id = data.get('sgst_ledger_id')
                if sgst_id and str(sgst_id).strip():
                    try:
                        sgst_ledger = Ledger.objects.filter(id=sgst_id, company=company).first()
                    except Exception:
                        sgst_ledger = None
                if not sgst_ledger or 'input' in sgst_ledger.name.lower():
                    sgst_ledger = SalesInvoiceService._get_or_create_output_tax_ledger(company, 'SGST')

                igst_ledger = None
                igst_id = data.get('igst_ledger_id')
                if igst_id and str(igst_id).strip():
                    try:
                        igst_ledger = Ledger.objects.filter(id=igst_id, company=company).first()
                    except Exception:
                        igst_ledger = None
                if not igst_ledger or 'input' in igst_ledger.name.lower():
                    igst_ledger = SalesInvoiceService._get_or_create_output_tax_ledger(company, 'IGST')
                
                # 1. Orchestrate Invoice Creation
                voucher = SalesInvoiceService.generate_sales_invoice(
                    company=company,
                    user=request.user,
                    party_ledger=party_ledger,
                    items_data=data['items'],
                    sales_ledger=sales_ledger,
                    cgst_ledger=cgst_ledger,
                    sgst_ledger=sgst_ledger,
                    igst_ledger=igst_ledger,
                    manual_voucher_number=data.get('voucher_number'),
                    manual_voucher_date=data.get('voucher_date'),
                    buyer_name=data.get('buyer_name'),
                    buyer_address=data.get('buyer_address'),
                    buyer_gstin=data.get('buyer_gstin'),
                    buyer_state_code=data.get('buyer_state_code'),
                    buyer_phone=data.get('buyer_phone'),
                    cartage_amount=Decimal(str(data.get('cartage_amount', 0) or 0)),
                    cartage_ledger=Ledger.objects.filter(id=data.get('cartage_ledger_id'), company=company).first() if data.get('cartage_ledger_id') else None,
                    discount_amount=Decimal(str(data.get('discount_amount', 0) or 0)),
                    discount_ledger=Ledger.objects.filter(id=data.get('discount_ledger_id'), company=company).first() if data.get('discount_ledger_id') else None,
                    is_reverse_charge=bool(data.get('is_reverse_charge', False)),
                    reference_number=data.get('reference_number')
                )

                if data.get('narration'):
                    voucher.narration = str(data.get('narration')).strip()
                    voucher.save(update_fields=['narration'])

                # Deduplication pre-check inside atomic boundary (rolls back draft safely on 409 conflict)
                should_post = parse_bool(data['post_immediately']) if 'post_immediately' in data else True
                voucher_items = list(voucher.items.select_related('product').all())
                dup_result = TransactionDeduplicationEngine.check_duplicate_candidate(
                    company=company,
                    voucher_type='SALES',
                    party_ledger=party_ledger,
                    total_amount=voucher.total_amount,
                    voucher_date=voucher.voucher_date,
                    exclude_voucher_id=voucher.id,
                    lookback_minutes=15,
                    items_data=voucher_items,
                    reference_number=voucher.reference_number,
                    voucher_number=voucher.voucher_number,
                )
                if dup_result.get('is_duplicate') and dup_result.get('rule') == 'RAPID_DOUBLE_SUBMISSION' and not allow_dup_override:
                    raise _DuplicateConflictException(dup_result)
                
                # 2. Automatically post it if requested
                if should_post:
                    voucher = VoucherService.post_voucher(voucher, force_duplicate=allow_dup_override)
                    if allow_dup_override and dup_result.get('is_duplicate'):
                        TransactionDeduplicationEngine.log_duplicate_override(
                            company=company,
                            user=request.user,
                            voucher=voucher,
                            matching_info=dup_result.get('matching_voucher'),
                            override_reason=data.get('override_reason') or data.get('duplicate_override_reason'),
                            rule=dup_result.get('rule'),
                        )

                    # 3. Optional Counter Cash / Payment Settlement at billing
                    settle_payment_ledger_id = data.get('payment_ledger_id')
                    if not settle_payment_ledger_id and data.get('payment_mode') == 'CASH':
                        cash_ledger = Ledger.objects.filter(company=company, ledger_type='CASH').first() or \
                                      Ledger.objects.filter(company=company, name__iexact='Cash').first()
                        if cash_ledger:
                            settle_payment_ledger_id = cash_ledger.id

                    from apps.accounting.services.allocation_service import PaymentAllocationService
                    is_party_cash = PaymentAllocationService.is_cash_voucher(voucher)
                    if settle_payment_ledger_id and not is_party_cash and voucher.status == 'POSTED':
                        settle_ledger = Ledger.objects.filter(id=settle_payment_ledger_id, company=company).first()
                        if settle_ledger:
                            from apps.accounting.models import Voucher, LedgerEntry
                            from apps.accounting.services.sequence_service import InvoiceSequenceService
                            rcpt_num, r_fy = InvoiceSequenceService.get_next_number(company, 'RECEIPT', voucher.voucher_date)
                            rcpt_voucher = Voucher.objects.create(
                                company=company,
                                financial_year=r_fy,
                                voucher_type='RECEIPT',
                                voucher_number=rcpt_num,
                                voucher_date=voucher.voucher_date,
                                party_ledger=party_ledger,
                                total_amount=voucher.total_amount,
                                reference_number=voucher.voucher_number,
                                narration=f"Instant settlement for Inv #{voucher.voucher_number} via {settle_ledger.name}",
                                created_by=request.user
                            )
                            LedgerEntry.objects.create(voucher=rcpt_voucher, company=company, ledger=settle_ledger, debit_amount=voucher.total_amount, credit_amount=Decimal('0.00'), narration=f"Receipt from {party_ledger.name}")
                            LedgerEntry.objects.create(voucher=rcpt_voucher, company=company, ledger=party_ledger, debit_amount=Decimal('0.00'), credit_amount=voucher.total_amount, narration=f"Receipt for Inv #{voucher.voucher_number}")
                            VoucherService.post_voucher(rcpt_voucher, force_duplicate=allow_dup_override)
                            PaymentAllocationService.auto_allocate_voucher(rcpt_voucher, preferred_invoice_id=str(voucher.id))

                from apps.accounting.services.allocation_service import PaymentAllocationService
                p_status, paid_amt = PaymentAllocationService.get_voucher_payment_status(voucher)

                from apps.common.idempotency import IdempotencyService
                resp_payload = {
                    "success": True,
                    "message": "Sales Invoice Generated Successfully.",
                    "voucher_id": str(voucher.id),
                    "voucher_number": voucher.voucher_number,
                    "status": voucher.status,
                    "total_amount": str(voucher.total_amount),
                    "paid_amount": paid_amt,
                    "payment_status": p_status,
                    "voucher": {
                        "id": str(voucher.id),
                        "voucher_type": voucher.voucher_type,
                        "voucher_number": voucher.voucher_number,
                        "voucher_date": str(voucher.voucher_date),
                        "status": voucher.status,
                        "total_amount": str(voucher.total_amount or '0.00'),
                    }
                }
                IdempotencyService.commit_idempotent_operation(request, resp_payload, status_code=201)

            return Response({
                "success": True,
                "message": "Sales Invoice Generated Successfully.",
                "voucher_id": str(voucher.id),
                "voucher_number": voucher.voucher_number,
                "status": voucher.status,
                "total_amount": voucher.total_amount,
                "paid_amount": paid_amt,
                "payment_status": p_status,
                "voucher": {
                    "id": str(voucher.id),
                    "voucher_type": voucher.voucher_type,
                    "voucher_number": voucher.voucher_number,
                    "voucher_date": str(voucher.voucher_date),
                    "due_date": str(voucher.due_date) if voucher.due_date else None,
                    "party_ledger_id": str(voucher.party_ledger_id) if voucher.party_ledger_id else None,
                    "party_name": voucher.party_ledger.name if voucher.party_ledger else (voucher.buyer_name or ''),
                    "status": voucher.status,
                    "version": getattr(voucher, 'version', 1) or 1,
                    "total_amount": str(voucher.total_amount or '0.00'),
                    "paid_amount": paid_amt,
                    "paidAmount": paid_amt,
                    "payment_status": p_status,
                    "paymentStatus": p_status,
                    "narration": voucher.narration or '',
                    "server_updated_at": int(voucher.updated_at.timestamp() * 1000) if voucher.updated_at else int(timezone.now().timestamp() * 1000),
                    # CamelCase aliases for frontend IndexedDB / offlineDb compatibility
                    "voucherType": voucher.voucher_type,
                    "voucherNumber": voucher.voucher_number,
                    "voucherDate": str(voucher.voucher_date),
                    "dueDate": str(voucher.due_date) if voucher.due_date else None,
                    "partyLedgerId": str(voucher.party_ledger_id) if voucher.party_ledger_id else None,
                    "partyName": voucher.party_ledger.name if voucher.party_ledger else (voucher.buyer_name or ''),
                    "totalAmount": str(voucher.total_amount or '0.00'),
                    "serverUpdatedAt": int(voucher.updated_at.timestamp() * 1000) if voucher.updated_at else int(timezone.now().timestamp() * 1000),
                }
            }, status=status.HTTP_201_CREATED)
            
        except PermissionDenied as pd:
            return Response({"success": False, "error": str(pd)}, status=status.HTTP_403_FORBIDDEN)
        except _DuplicateConflictException as dc:
            dr = dc.dup_result
            return Response({
                "success": False,
                "is_duplicate": True,
                "requires_confirmation": True,
                "error": dr.get("reason"),
                "rule": dr.get("rule"),
                "matching_voucher": dr.get("matching_voucher"),
            }, status=status.HTTP_409_CONFLICT)
        except ValidationError as e:
            msg = e.message if hasattr(e, 'message') else (e.messages[0] if hasattr(e, 'messages') and e.messages else str(e))
            return Response({"success": False, "error": msg}, status=status.HTTP_400_BAD_REQUEST)
        except IntegrityError as ie:
            msg = str(ie)
            if "accounting_voucher_company_id_financial_yea" in msg or "voucher_number" in msg:
                v_num = data.get('voucher_number', 'this number')
                return Response({"success": False, "error": f'Invoice number "{v_num}" already exists in this financial year. Please use a unique invoice number.'}, status=status.HTTP_400_BAD_REQUEST)
            return Response({"success": False, "error": str(ie)}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            return Response({"success": False, "error": str(e)}, status=status.HTTP_400_BAD_REQUEST)

class CreatePurchaseInvoiceAPIView(APIView):
    permission_classes = [IsAuthenticated, CanCreatePurchases]

    def post(self, request):
        data = request.data
        try:
            # Validate required fields upfront to prevent unhandled KeyError → 500
            company_id = data.get('company_id')
            party_ledger_id = data.get('party_ledger_id')
            if not company_id:
                return Response({"success": False, "error": "company_id is required."}, status=400)
            if not party_ledger_id:
                return Response({"success": False, "error": "party_ledger_id is required."}, status=400)
            if not data.get('items'):
                return Response({"success": False, "error": "At least one invoice item is required."}, status=400)

            from apps.ledgers.models import LedgerGroup
            company = Company.objects.get(id=company_id, users__user=request.user)
            party_ledger = Ledger.objects.get(id=party_ledger_id, company=company)

            from apps.accounting.services.deduplication_engine import TransactionDeduplicationEngine
            allow_dup_override = TransactionDeduplicationEngine.authorize_and_resolve_duplicate_override(request, company, data)
            parse_bool = TransactionDeduplicationEngine.parse_bool_flag

            # Resolve purchase ledger
            purchase_ledger = None
            purchase_id = data.get('purchase_ledger_id')
            if purchase_id and str(purchase_id).strip():
                try:
                    purchase_ledger = Ledger.objects.filter(id=purchase_id, company=company).first()
                except Exception:
                    purchase_ledger = None
            if not purchase_ledger:
                purchase_ledger = Ledger.objects.filter(company=company, ledger_type='PURCHASE').first() or \
                                  Ledger.objects.filter(company=company, name__icontains='Purchase').first()
                if not purchase_ledger:
                    exp_grp, _ = LedgerGroup.objects.get_or_create(company=company, name='Purchase Accounts', defaults={'nature': 'EXPENSE'})
                    purchase_ledger, _ = Ledger.objects.get_or_create(company=company, name='Purchase Account', defaults={'group': exp_grp, 'ledger_type': 'PURCHASE'})

            # Resolve input tax ledgers
            tax_grp = None
            def get_or_create_purchase_duties_grp():
                nonlocal tax_grp
                if not tax_grp:
                    tax_grp, _ = LedgerGroup.objects.get_or_create(company=company, name='Duties & Taxes', defaults={'nature': 'LIABILITY'})
                return tax_grp

            input_cgst = None
            input_cgst_id = data.get('input_cgst_ledger_id') or data.get('cgst_ledger_id')
            if input_cgst_id and str(input_cgst_id).strip():
                try:
                    input_cgst = Ledger.objects.filter(id=input_cgst_id, company=company).first()
                except Exception:
                    input_cgst = None
            if not input_cgst or 'output' in input_cgst.name.lower():
                input_cgst = PurchaseInvoiceService._get_or_create_input_tax_ledger(company, 'CGST')

            input_sgst = None
            input_sgst_id = data.get('input_sgst_ledger_id') or data.get('sgst_ledger_id')
            if input_sgst_id and str(input_sgst_id).strip():
                try:
                    input_sgst = Ledger.objects.filter(id=input_sgst_id, company=company).first()
                except Exception:
                    input_sgst = None
            if not input_sgst or 'output' in input_sgst.name.lower():
                input_sgst = PurchaseInvoiceService._get_or_create_input_tax_ledger(company, 'SGST')

            input_igst = None
            input_igst_id = data.get('input_igst_ledger_id') or data.get('igst_ledger_id')
            if input_igst_id and str(input_igst_id).strip():
                try:
                    input_igst = Ledger.objects.filter(id=input_igst_id, company=company).first()
                except Exception:
                    input_igst = None
            if not input_igst or 'output' in input_igst.name.lower():
                input_igst = PurchaseInvoiceService._get_or_create_input_tax_ledger(company, 'IGST')
            
            with transaction.atomic():
                voucher = PurchaseInvoiceService.generate_purchase_invoice(
                    company=company,
                    user=request.user,
                    party_ledger=party_ledger,
                    items_data=data['items'],
                    purchase_ledger=purchase_ledger,
                    input_cgst_ledger=input_cgst,
                    input_sgst_ledger=input_sgst,
                    input_igst_ledger=input_igst,
                    supplier_invoice_number=data.get('supplier_invoice_number') or data.get('voucher_number') or data.get('external_invoice_number') or data.get('invoice_number'),
                    voucher_date=data.get('voucher_date'),
                    cartage_amount=Decimal(str(data.get('cartage_amount', 0) or 0)),
                    cartage_ledger=Ledger.objects.filter(id=data.get('cartage_ledger_id'), company=company).first() if data.get('cartage_ledger_id') else None,
                    round_off=data.get('round_off')
                )

                att_data = data.get('attachment_data') or data.get('file_base64')
                att_mime = data.get('attachment_mime') or data.get('mime_type', 'application/pdf')
                if att_data:
                    compressed_data, final_mime = compress_and_clean_attachment(att_data, att_mime)
                    voucher.attachment_data = compressed_data
                    voucher.attachment_mime = final_mime
                    voucher.save(update_fields=['attachment_data', 'attachment_mime'])
                
                should_post = parse_bool(data['post_immediately']) if 'post_immediately' in data else True
                voucher_items = list(voucher.items.select_related('product').all())
                dup_result = TransactionDeduplicationEngine.check_duplicate_candidate(
                    company=company,
                    voucher_type='PURCHASE',
                    party_ledger=party_ledger,
                    total_amount=voucher.total_amount,
                    voucher_date=voucher.voucher_date,
                    exclude_voucher_id=voucher.id,
                    lookback_minutes=15,
                    items_data=voucher_items,
                    reference_number=voucher.reference_number,
                    voucher_number=voucher.voucher_number,
                    external_invoice_number=voucher.external_invoice_number,
                )
                if dup_result.get('is_duplicate') and dup_result.get('rule') == 'RAPID_DOUBLE_SUBMISSION' and not allow_dup_override:
                    raise _DuplicateConflictException(dup_result)

                if should_post:
                    voucher = VoucherService.post_voucher(voucher, force_duplicate=allow_dup_override)
                    if allow_dup_override and dup_result.get('is_duplicate'):
                        TransactionDeduplicationEngine.log_duplicate_override(
                            company=company,
                            user=request.user,
                            voucher=voucher,
                            matching_info=dup_result.get('matching_voucher'),
                            override_reason=data.get('override_reason') or data.get('duplicate_override_reason'),
                            rule=dup_result.get('rule'),
                        )

                    # 3. Optional Counter Cash / Payment Settlement at billing
                    settle_payment_ledger_id = data.get('payment_ledger_id')
                    if not settle_payment_ledger_id and data.get('payment_mode') == 'CASH':
                        cash_ledger = Ledger.objects.filter(company=company, ledger_type='CASH').first() or \
                                      Ledger.objects.filter(company=company, name__iexact='Cash').first()
                        if cash_ledger:
                            settle_payment_ledger_id = cash_ledger.id

                    from apps.accounting.services.allocation_service import PaymentAllocationService
                    is_party_cash = PaymentAllocationService.is_cash_voucher(voucher)
                    if settle_payment_ledger_id and not is_party_cash and voucher.status == 'POSTED':
                        settle_ledger = Ledger.objects.filter(id=settle_payment_ledger_id, company=company).first()
                        if settle_ledger:
                            from apps.accounting.models import Voucher, LedgerEntry
                            from apps.accounting.services.sequence_service import InvoiceSequenceService
                            pmt_num, p_fy = InvoiceSequenceService.get_next_number(company, 'PAYMENT', voucher.voucher_date)
                            pmt_voucher = Voucher.objects.create(
                                company=company,
                                financial_year=p_fy,
                                voucher_type='PAYMENT',
                                voucher_number=pmt_num,
                                voucher_date=voucher.voucher_date,
                                party_ledger=party_ledger,
                                total_amount=voucher.total_amount,
                                reference_number=voucher.reference_number or voucher.voucher_number,
                                narration=f"Instant payment for Bill #{voucher.reference_number or voucher.voucher_number} via {settle_ledger.name}",
                                created_by=request.user
                            )
                            LedgerEntry.objects.create(voucher=pmt_voucher, company=company, ledger=party_ledger, debit_amount=voucher.total_amount, credit_amount=Decimal('0.00'), narration=f"Payment via {settle_ledger.name}")
                            LedgerEntry.objects.create(voucher=pmt_voucher, company=company, ledger=settle_ledger, debit_amount=Decimal('0.00'), credit_amount=voucher.total_amount, narration=f"Payment to {party_ledger.name}")
                            VoucherService.post_voucher(pmt_voucher, force_duplicate=allow_dup_override)
                            PaymentAllocationService.auto_allocate_voucher(pmt_voucher, preferred_invoice_id=str(voucher.id))

                from apps.accounting.services.allocation_service import PaymentAllocationService
                p_status, paid_amt = PaymentAllocationService.get_voucher_payment_status(voucher)

                from apps.common.idempotency import IdempotencyService
                cpi_resp_payload = {
                    "success": True,
                    "voucher_id": str(voucher.id),
                    "voucher_number": voucher.voucher_number,
                    "status": voucher.status,
                    "total_amount": str(voucher.total_amount),
                    "paid_amount": paid_amt,
                    "payment_status": p_status,
                    "voucher": {
                        "id": str(voucher.id),
                        "voucher_type": voucher.voucher_type,
                        "voucher_number": voucher.voucher_number,
                        "voucher_date": str(voucher.voucher_date),
                        "status": voucher.status,
                        "version": getattr(voucher, 'version', 1) or 1,
                        "total_amount": str(voucher.total_amount or '0.00'),
                    }
                }
                IdempotencyService.commit_idempotent_operation(request, cpi_resp_payload, status_code=201)

            return Response({
                "success": True,
                "voucher_id": str(voucher.id),
                "voucher_number": voucher.voucher_number,
                "status": voucher.status,
                "total_amount": voucher.total_amount,
                "paid_amount": paid_amt,
                "payment_status": p_status,
                "voucher": {
                    "id": str(voucher.id),
                    "voucher_type": voucher.voucher_type,
                    "voucher_number": voucher.voucher_number,
                    "voucher_date": str(voucher.voucher_date),
                    "due_date": str(voucher.due_date) if voucher.due_date else None,
                    "party_ledger_id": str(voucher.party_ledger_id) if voucher.party_ledger_id else None,
                    "party_name": voucher.party_ledger.name if voucher.party_ledger else '',
                    "status": voucher.status,
                    "total_amount": str(voucher.total_amount or '0.00'),
                    "paid_amount": paid_amt,
                    "paidAmount": paid_amt,
                    "payment_status": p_status,
                    "paymentStatus": p_status,
                    "narration": voucher.narration or '',
                    "server_updated_at": int(voucher.updated_at.timestamp() * 1000) if voucher.updated_at else int(timezone.now().timestamp() * 1000),
                }
            }, status=status.HTTP_201_CREATED)
            
        except PermissionDenied as pd:
            return Response({"success": False, "error": str(pd)}, status=status.HTTP_403_FORBIDDEN)
        except _DuplicateConflictException as dc:
            dr = dc.dup_result
            return Response({
                "success": False,
                "is_duplicate": True,
                "requires_confirmation": True,
                "error": dr.get("reason"),
                "rule": dr.get("rule"),
                "matching_voucher": dr.get("matching_voucher"),
            }, status=status.HTTP_409_CONFLICT)
        except Exception as e:
            return Response({"success": False, "error": str(e)}, status=status.HTTP_400_BAD_REQUEST)

class TrialBalanceAPIView(APIView):
    permission_classes = [IsAuthenticated, IsCompanyMember]

    def get(self, request, company_id):
        try:
            company = Company.objects.get(id=company_id, users__user=request.user)
            from_date = request.query_params.get('from_date')
            to_date = request.query_params.get('to_date')
            tb = ReportService.generate_trial_balance(company, from_date=from_date, to_date=to_date)
            return Response({"success": True, "data": tb})
        except Exception as e:
            return Response({"success": False, "error": str(e)}, status=status.HTTP_400_BAD_REQUEST)

class ProfitAndLossReportAPIView(APIView):
    permission_classes = [IsAuthenticated, IsCompanyMember]

    def get(self, request, *args, **kwargs):
        from apps.accounts.permissions import get_authorized_company
        from apps.accounting.services.financial_statements_service import FinancialStatementsService
        company_id = kwargs.get('company_id')
        company = get_authorized_company(request, company_id=company_id)
        from_date = request.query_params.get('from_date')
        to_date = request.query_params.get('to_date')
        try:
            data = FinancialStatementsService.generate_profit_and_loss(company, from_date, to_date)
            return Response({"success": True, "data": data}, status=status.HTTP_200_OK)
        except Exception as e:
            return Response({"success": False, "error": str(e)}, status=status.HTTP_400_BAD_REQUEST)

class BalanceSheetReportAPIView(APIView):
    permission_classes = [IsAuthenticated, IsCompanyMember]

    def get(self, request, *args, **kwargs):
        from apps.accounts.permissions import get_authorized_company
        from apps.accounting.services.financial_statements_service import FinancialStatementsService
        company_id = kwargs.get('company_id')
        company = get_authorized_company(request, company_id=company_id)
        as_of_date = request.query_params.get('as_of_date') or request.query_params.get('to_date')
        try:
            data = FinancialStatementsService.generate_balance_sheet(company, as_of_date)
            return Response({"success": True, "data": data}, status=status.HTTP_200_OK)
        except Exception as e:
            return Response({"success": False, "error": str(e)}, status=status.HTTP_400_BAD_REQUEST)

class ListVouchersAPIView(APIView):
    permission_classes = [IsAuthenticated, IsCompanyMember]
    
    def get(self, request, company_id):
        try:
            from apps.accounting.models import Voucher
            from django.db.models import Case, When, Value, BooleanField
            company = Company.objects.get(id=company_id, users__user=request.user)

            try:
                limit = min(max(int(request.query_params.get('limit', 50)), 1), 50)
            except (ValueError, TypeError):
                limit = 50

            try:
                offset = max(int(request.query_params.get('offset', 0)), 0)
            except (ValueError, TypeError):
                offset = 0

            vouchers = Voucher.objects.filter(company=company).select_related('party_ledger')
            v_type = request.query_params.get('type')
            if v_type:
                vouchers = vouchers.filter(voucher_type=v_type.upper())

            v_status = request.query_params.get('status')
            include_inactive = request.query_params.get('include_inactive', 'false').lower() == 'true'
            if v_status and v_status.upper() != 'ALL':
                vouchers = vouchers.filter(status=v_status.upper())
            elif not include_inactive and not v_status:
                vouchers = vouchers.exclude(status__in=['CANCELLED', 'REVERSED', 'SUPERSEDED'])

            fy_id = request.query_params.get('financial_year_id') or request.headers.get('X-Financial-Year-ID')
            start_date = request.query_params.get('start_date')
            end_date = request.query_params.get('end_date')
            if start_date and end_date:
                vouchers = vouchers.filter(voucher_date__range=[start_date, end_date])
            elif start_date:
                vouchers = vouchers.filter(voucher_date__gte=start_date)
            elif end_date:
                vouchers = vouchers.filter(voucher_date__lte=end_date)
            elif fy_id:
                from apps.accounting.models import FinancialYear
                from django.db.models import Q
                fy = FinancialYear.objects.filter(id=fy_id, company=company).first()
                if fy:
                    vouchers = vouchers.filter(Q(financial_year=fy) | Q(voucher_date__range=[fy.start_date, fy.end_date]))
                else:
                    vouchers = vouchers.filter(financial_year_id=fy_id)

            total_count = vouchers.count()

            vouchers = vouchers.annotate(
                has_attachment_flag=Case(
                    When(attachment_mime__gt='', then=Value(True)),
                    default=Value(False),
                    output_field=BooleanField()
                )
            ).select_related(
                'party_ledger'
            ).only(
                'id', 'voucher_number', 'reference_number', 'voucher_type',
                'voucher_date', 'status', 'total_amount', 'party_ledger__name'
            ).order_by('-voucher_date', '-created_at')

            page_vouchers = list(vouchers[offset:offset+limit])

            from apps.accounting.models import PaymentAllocation
            from apps.accounting.services.allocation_service import PaymentAllocationService
            from django.db.models import Sum
            page_v_ids = [v.id for v in page_vouchers]
            alloc_by_inv = {row['invoice_voucher_id']: row['paid'] for row in PaymentAllocation.objects.filter(invoice_voucher_id__in=page_v_ids).values('invoice_voucher_id').annotate(paid=Sum('allocated_amount'))}
            alloc_by_pmt = {row['payment_voucher_id']: row['allocated'] for row in PaymentAllocation.objects.filter(payment_voucher_id__in=page_v_ids).values('payment_voucher_id').annotate(allocated=Sum('allocated_amount'))}

            data = []
            for v in page_vouchers:
                if v.voucher_type in ['SALES', 'PURCHASE']:
                    p_status, paid_amt = PaymentAllocationService.get_voucher_payment_status(v, alloc_by_inv)
                elif v.voucher_type in ['PAYMENT', 'RECEIPT']:
                    p_status, paid_amt = PaymentAllocationService.get_voucher_payment_status(v, alloc_by_pmt)
                else:
                    p_status = 'N/A'
                    paid_amt = 0.0

                data.append({
                    "id": str(v.id),
                    "voucher_number": v.reference_number if (v.voucher_type == 'PURCHASE' and v.reference_number and not v.voucher_number.startswith('G/')) else v.voucher_number,
                    "reference_number": v.reference_number or "",
                    "type": v.voucher_type,
                    "date": v.voucher_date.strftime('%Y-%m-%d'),
                    "status": v.status,
                    "total_amount": v.total_amount,
                    "version": getattr(v, 'version', 1) or 1,
                    "paid_amount": paid_amt,
                    "payment_status": p_status,
                    "has_attachment": bool(v.has_attachment_flag),
                    "party_name": v.party_ledger.name if v.party_ledger else "N/A"
                })
            return Response({
                "success": True,
                "data": data,
                "pagination": {
                    "total_count": total_count,
                    "limit": limit,
                    "offset": offset,
                    "has_more": (offset + limit) < total_count,
                    "page": (offset // limit) + 1,
                    "total_pages": max(1, (total_count + limit - 1) // limit)
                }
            })
        except Exception as e:
            return Response({"success": False, "error": str(e)}, status=status.HTTP_400_BAD_REQUEST)

def check_invoice_download_permission(user, voucher):
    """
    Evaluates whether the user is authorized to download the official PDF invoice.
    Requirements:
      1. Must be logged in (authenticated).
      2. Must have role OWNER, CA, or EMPLOYEE (VIEWER is excluded).
      3. Must be associated with EITHER:
         - The billing company (seller / voucher.company)
         - OR the billed company (buyer / party company).
    """
    if not user or not user.is_authenticated:
        return False, "Login required to download official PDF invoice.", None

    from apps.companies.models import Company, UserCompany
    ALLOWED_ROLES = ['ADMIN', 'OWNER', 'CA', 'EMPLOYEE']

    # 1. Check if user is an Owner, CA, or Employee of the billing company (seller)
    seller_company = voucher.company
    uc_seller = UserCompany.objects.filter(user=user, company=seller_company).first()
    if uc_seller:
        if uc_seller.role in ALLOWED_ROLES:
            return True, None, "SELLER"
        else:
            return False, f"Your role ({uc_seller.role}) in {seller_company.name} does not permit downloading official invoices. Only Owner, CA, or Employee can download.", None

    # 2. Check if user is an Owner, CA, or Employee of the billed company (buyer)
    # A. Direct EDI Inward Voucher Request
    from apps.accounting.models import InwardVoucherRequest
    edi = InwardVoucherRequest.objects.filter(source_voucher=voucher).first()
    if edi and edi.target_company:
        uc_buyer = UserCompany.objects.filter(user=user, company=edi.target_company).first()
        if uc_buyer:
            if uc_buyer.role in ALLOWED_ROLES:
                return True, None, "BUYER"
            else:
                return False, f"Your role ({uc_buyer.role}) in {edi.target_company.name} does not permit downloading official invoices.", None

    # B. Check via Buyer GSTIN
    buyer_gstin = (voucher.buyer_gstin or '').strip().upper()
    if not buyer_gstin and voucher.party_ledger and voucher.party_ledger.gstin:
        buyer_gstin = voucher.party_ledger.gstin.strip().upper()

    if buyer_gstin:
        buyer_companies = Company.objects.filter(gstin__iexact=buyer_gstin, is_active=True)
        if buyer_companies.exists():
            uc_buyer_gstin = UserCompany.objects.filter(user=user, company__in=buyer_companies).first()
            if uc_buyer_gstin:
                if uc_buyer_gstin.role in ALLOWED_ROLES:
                    return True, None, "BUYER"
                else:
                    return False, f"Your role ({uc_buyer_gstin.role}) in the recipient company does not permit downloading official invoices.", None

    # C. Check via Buyer Phone
    buyer_phone = (voucher.buyer_phone or '').strip()
    if not buyer_phone and voucher.party_ledger and voucher.party_ledger.phone:
        buyer_phone = voucher.party_ledger.phone.strip()

    if buyer_phone and len(buyer_phone) >= 10:
        phone_clean = buyer_phone[-10:]
        buyer_companies_phone = Company.objects.filter(
            Q(phone=phone_clean) | Q(phone=f"+91{phone_clean}") | Q(phone__endswith=phone_clean),
            is_active=True
        )
        if buyer_companies_phone.exists():
            uc_buyer_phone = UserCompany.objects.filter(user=user, company__in=buyer_companies_phone).first()
            if uc_buyer_phone:
                if uc_buyer_phone.role in ALLOWED_ROLES:
                    return True, None, "BUYER"
                else:
                    return False, f"Your role ({uc_buyer_phone.role}) in the recipient company does not permit downloading official invoices.", None

    return False, "You must be an Owner, CA, or Employee of either the billing company or the billed company to download this invoice.", None


def serialize_voucher_detail(voucher, include_attachment=False, user=None):
    from apps.accounting.models import VoucherItem, PaymentAllocation
    items = VoucherItem.objects.filter(voucher=voucher).select_related('product', 'product__category')
    
    items_data = []
    for item in items:
        items_data.append({
            "id": str(item.id),
            "product_id": str(item.product.id) if item.product else None,
            "product_name": item.product.name if item.product else "Unnamed Product",
            "category_id": str(item.product.category_id) if item.product and item.product.category_id else None,
            "category_name": item.product.category.name if item.product and item.product.category else "Unassigned",
            "brand": item.product.brand or "" if item.product else "",
            "hsn_code": item.product.hsn_code if item.product else "",
            "quantity": item.quantity,
            "unit": item.product.unit if item.product else "PCS",
            "rate": item.rate,
            "discount_percent": item.discount_percent,
            "discount_amount": item.discount_amount,
            "taxable_amount": item.taxable_amount,
            "gst_rate": item.gst_rate,
            "description": item.description or (item.product.description if item.product else "") or "",
            "barcode": item.product.barcode or "" if item.product else "",
            "total_amount": item.total_amount
        })
    
    # Signature data URL
    sig_data = None
    if voucher.company.proprietor_signature:
        import base64
        try:
            sig_data = f"data:image/png;base64,{base64.b64encode(voucher.company.proprietor_signature).decode('utf-8')}"
        except Exception:
            pass

    cartage_amount = Decimal('0.00')
    round_off_amount = Decimal('0.00')
    payment_ledger_obj = None
    for entry in voucher.ledger_entries.select_related('ledger').all():
        lname = entry.ledger.name.lower()
        if 'cartage' in lname or 'freight' in lname:
            amt = entry.credit_amount if voucher.voucher_type == 'SALES' else entry.debit_amount
            if amt > 0:
                cartage_amount += amt
        elif 'round off' in lname or entry.ledger.ledger_type == 'ROUND_OFF':
            if voucher.voucher_type == 'SALES':
                round_off_amount += (entry.credit_amount - entry.debit_amount)
            else:
                round_off_amount += (entry.debit_amount - entry.credit_amount)
        elif voucher.voucher_type in ['PAYMENT', 'RECEIPT']:
            if entry.ledger_id != voucher.party_ledger_id:
                payment_ledger_obj = entry.ledger

    allocations_data = []
    paid_amount_total = Decimal('0.00')
    if voucher.voucher_type in ['SALES', 'PURCHASE']:
        alloc_qs = PaymentAllocation.objects.filter(invoice_voucher=voucher).select_related('payment_voucher').only(
            'id', 'allocated_amount', 'payment_voucher_id',
            'payment_voucher__id', 'payment_voucher__voucher_number',
            'payment_voucher__voucher_type', 'payment_voucher__voucher_date'
        )
        for alloc in alloc_qs:
            paid_amount_total += alloc.allocated_amount
            allocations_data.append({
                "id": str(alloc.id),
                "voucher_id": str(alloc.payment_voucher_id),
                "voucher_number": alloc.payment_voucher.voucher_number,
                "voucher_type": alloc.payment_voucher.voucher_type,
                "date": alloc.payment_voucher.voucher_date.strftime('%Y-%m-%d'),
                "allocated_amount": float(alloc.allocated_amount)
            })
    elif voucher.voucher_type in ['PAYMENT', 'RECEIPT']:
        alloc_qs = PaymentAllocation.objects.filter(payment_voucher=voucher).select_related('invoice_voucher').only(
            'id', 'allocated_amount', 'invoice_voucher_id',
            'invoice_voucher__id', 'invoice_voucher__voucher_number',
            'invoice_voucher__voucher_type', 'invoice_voucher__voucher_date'
        )
        for alloc in alloc_qs:
            paid_amount_total += alloc.allocated_amount
            allocations_data.append({
                "id": str(alloc.id),
                "voucher_id": str(alloc.invoice_voucher_id),
                "voucher_number": alloc.invoice_voucher.voucher_number,
                "voucher_type": alloc.invoice_voucher.voucher_type,
                "date": alloc.invoice_voucher.voucher_date.strftime('%Y-%m-%d'),
                "allocated_amount": float(alloc.allocated_amount)
            })

    return {
        "id": str(voucher.id),
        "voucher_number": voucher.voucher_number,
        "type": voucher.voucher_type,
        "date": voucher.voucher_date.strftime('%Y-%m-%d'),
        "status": voucher.status,
        "version": getattr(voucher, 'version', 1) or 1,
        "total_amount": voucher.total_amount,
        "paid_amount": float(paid_amount_total),
        "unallocated_amount": float(max(Decimal('0.00'), (voucher.total_amount or Decimal('0.00')) - paid_amount_total)),
        "allocations": allocations_data,
        "cartage_amount": float(cartage_amount),
        "round_off_amount": float(round_off_amount),
        "narration": voucher.narration,
        "reference_number": voucher.reference_number or "",
        "party_ledger_id": str(voucher.party_ledger.id) if voucher.party_ledger else None,
        "payment_ledger_id": str(payment_ledger_obj.id) if payment_ledger_obj else None,
        "payment_ledger_name": payment_ledger_obj.name if payment_ledger_obj else None,
        "company_id": str(voucher.company.id),
        "company": {
            "id": str(voucher.company.id),
            "name": voucher.company.name,
            "address": voucher.company.address,
            "city": voucher.company.city,
            "gstin": voucher.company.gstin,
            "state_code": voucher.company.state_code,
            "state_name": voucher.company.state_name,
            "phone": voucher.company.phone,
            "email": voucher.company.email,
            "tagline": voucher.company.tagline,
            "proprietor_signature": sig_data,
            "bank_name": voucher.company.bank_name,
            "bank_account_number": voucher.company.bank_account_number,
            "bank_ifsc": voucher.company.bank_ifsc,
            "bank_branch": voucher.company.bank_branch,
            "upi_id": getattr(voucher.company, 'upi_id', '') or '',
        },
        "buyer_details": {
            "buyer_name": voucher.buyer_name or "",
            "buyer_address": voucher.buyer_address or "",
            "buyer_gstin": voucher.buyer_gstin or "",
            "buyer_state_code": voucher.buyer_state_code or "",
            "buyer_phone": voucher.buyer_phone or "",
        },
        "party": {
            "id": str(voucher.party_ledger.id) if voucher.party_ledger else None,
            "name": voucher.buyer_name if voucher.buyer_name else (voucher.party_ledger.name if voucher.party_ledger else "N/A"),
            "settlement_ledger": voucher.party_ledger.name if voucher.party_ledger else "N/A",
            "address": voucher.buyer_address if voucher.buyer_address else (voucher.party_ledger.address if voucher.party_ledger else ""),
            "gstin": voucher.buyer_gstin if voucher.buyer_gstin else (voucher.party_ledger.gstin if voucher.party_ledger else ""),
            "state_code": voucher.buyer_state_code if voucher.buyer_state_code else (voucher.party_ledger.state_code if voucher.party_ledger else ""),
            "phone": voucher.buyer_phone if voucher.buyer_phone else (voucher.party_ledger.phone if voucher.party_ledger else ""),
        } if voucher.party_ledger else None,
        "has_attachment": bool(voucher.attachment_mime or (hasattr(voucher, 'attachment_data') and voucher.attachment_data)),
        "attachment_data": voucher.attachment_data if include_attachment else None,
        "attachment_mime": voucher.attachment_mime,
        "items": items_data,
        "download_permission": {
            "can_download": check_invoice_download_permission(user, voucher)[0],
            "reason": check_invoice_download_permission(user, voucher)[1],
            "company_type": check_invoice_download_permission(user, voucher)[2],
        },
        "eway_bill": (lambda: ({
            "id": str(ewb.id),
            "eway_bill_number": ewb.ewb_number,
            "ewb_number": ewb.ewb_number,
            "ewb_date": ewb.ewb_date.strftime('%Y-%m-%d %H:%M:%S') if ewb.ewb_date else None,
            "valid_until": ewb.valid_until.strftime('%Y-%m-%d %H:%M:%S') if ewb.valid_until else None,
            "valid_upto": ewb.valid_until.strftime('%Y-%m-%d %H:%M:%S') if ewb.valid_until else None,
            "status": ewb.status,
            "vehicle_number": ewb.vehicle_number,
            "vehicle_no": ewb.vehicle_number,
            "distance_km": ewb.distance_km,
            "transporter_name": ewb.transporter_name,
            "transporter_id": ewb.transporter_id,
        } if (ewb := __import__('apps.gst.models', fromlist=['EWayBillRecord']).EWayBillRecord.objects.filter(voucher_id=voucher.id).exclude(status='CAN').order_by('-ewb_date').first()) else None))(),
        "financial_year_id": str(voucher.financial_year_id) if voucher.financial_year_id else None,
        "financialYearId": str(voucher.financial_year_id) if voucher.financial_year_id else None,
    }


def verify_public_voucher_access(voucher, user=None, token=None):
    """
    Verifies if a request is authorized to view public voucher details.
    Must satisfy one of:
    1. Authenticated user belonging to the billing company (seller).
    2. Authenticated user belonging to the billed company (buyer) or superuser.
    3. Valid cryptographic share token (DocumentShareService) for this voucher.
    4. Valid cryptographic claim token (InvoiceNotificationService / django.signing) for this voucher.
    """
    if user and user.is_authenticated:
        if getattr(user, 'is_superuser', False):
            return True, "SUPERUSER"
        user_companies = set(user.companies.values_list('company_id', flat=True)) if hasattr(user, 'companies') else set()
        if voucher.company_id in user_companies:
            return True, "SELLER"
        
        can_download, _, comp_type = check_invoice_download_permission(user, voucher)
        if can_download or comp_type in ["BUYER", "SELLER"]:
            return True, comp_type or "BUYER"

    if token:
        clean_token = str(token).strip()
        # 1. Document Share Token
        try:
            from apps.documents.services.share_service import DocumentShareService
            share = DocumentShareService.resolve_share(clean_token)
            if share and share.document_snapshot:
                snap = share.document_snapshot
                if str(snap.voucher_id) == str(voucher.id) or str(snap.source_id) == str(voucher.id):
                    return True, "SHARE_TOKEN"
        except Exception:
            pass

        # 2. Cryptographic Claim Token (InvoiceNotificationService)
        try:
            from apps.accounting.services.invoice_notification_service import InvoiceNotificationService
            claim_data = InvoiceNotificationService.verify_claim_token(clean_token)
            if claim_data and str(claim_data.get('voucher_id')) == str(voucher.id):
                return True, "CLAIM_TOKEN"
        except Exception:
            pass

        # 3. Direct Django Signing with CLAIM_TOKEN_SALT
        try:
            from django.core import signing
            from apps.accounting.services.invoice_notification_service import CLAIM_TOKEN_SALT
            payload = signing.loads(clean_token, salt=CLAIM_TOKEN_SALT, max_age=60 * 60 * 24 * 30)
            if isinstance(payload, dict) and str(payload.get('voucher_id')) == str(voucher.id):
                return True, "SIGNED_CLAIM_TOKEN"
            elif str(payload) == str(voucher.id):
                return True, "SIGNED_CLAIM_TOKEN"
        except Exception:
            pass

    return False, "Access denied. A valid secure share or claim token is required to view this voucher publicly."


class PublicVoucherDetailAPIView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, voucher_id):
        try:
            from apps.accounting.models import Voucher
            voucher = Voucher.objects.select_related('company', 'party_ledger').defer('attachment_data', 'attachment_mime').filter(
                id=voucher_id
            ).first()
            if not voucher or voucher.voucher_type != 'SALES':
                return Response({"success": False, "error": "Invoice not found."}, status=status.HTTP_404_NOT_FOUND)
            
            token = (
                request.query_params.get('token') or 
                request.query_params.get('share_token') or 
                request.query_params.get('claim_token') or 
                request.headers.get('X-Share-Token') or 
                request.headers.get('X-Claim-Token')
            )
            user = request.user if request.user and request.user.is_authenticated else None

            is_authorized, reason = verify_public_voucher_access(voucher, user=user, token=token)
            if not is_authorized:
                return Response({
                    "success": False,
                    "error": "Access denied. A valid secure share or claim token is required to view this voucher.",
                    "code": "SECURE_TOKEN_REQUIRED"
                }, status=status.HTTP_403_FORBIDDEN)

            data = serialize_voucher_detail(voucher, include_attachment=False, user=user)
            return Response({"success": True, "data": data, "access_type": reason})
        except Exception as e:
            return Response({"success": False, "error": str(e)}, status=status.HTTP_400_BAD_REQUEST)


class VoucherDownloadPermissionAPIView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, voucher_id):
        try:
            from apps.accounting.models import Voucher
            voucher = Voucher.objects.select_related('company', 'party_ledger').defer(
                'attachment_data', 'attachment_mime', 'company__signature_data'
            ).filter(id=voucher_id).first()
            if not voucher:
                return Response({"success": False, "error": "Invoice not found."}, status=status.HTTP_404_NOT_FOUND)

            token = (
                request.query_params.get('token') or 
                request.query_params.get('share_token') or 
                request.query_params.get('claim_token') or 
                request.headers.get('X-Share-Token') or 
                request.headers.get('X-Claim-Token')
            )
            user = request.user if request.user and request.user.is_authenticated else None

            is_authorized, auth_reason = verify_public_voucher_access(voucher, user=user, token=token)
            if not is_authorized:
                return Response({
                    "success": False,
                    "can_download": False,
                    "error": "Access denied. A valid secure share or claim token is required.",
                    "code": "SECURE_TOKEN_REQUIRED"
                }, status=status.HTTP_403_FORBIDDEN)

            can_download, reason, comp_type = check_invoice_download_permission(user, voucher)
            if not can_download and auth_reason in ["SHARE_TOKEN", "CLAIM_TOKEN", "SIGNED_CLAIM_TOKEN"]:
                can_download = True
                reason = f"Authorized via secure {auth_reason.lower()}."
                comp_type = "RECIPIENT_SHARED"

            return Response({
                "success": True,
                "can_download": can_download,
                "reason": reason,
                "company_type": comp_type,
                "user_email": user.email if user else None,
                "billing_company": voucher.company.name,
                "billed_party": voucher.buyer_name or (voucher.party_ledger.name if voucher.party_ledger else "N/A"),
            })
        except Exception as e:
            return Response({"success": False, "error": str(e)}, status=status.HTTP_400_BAD_REQUEST)


class VoucherDetailAPIView(APIView):
    def get_permissions(self):
        if self.request.method in ['GET', 'HEAD', 'OPTIONS']:
            return [IsAuthenticated(), IsCompanyMember()]
        return [IsAuthenticated(), CanCancelVoucher()]
    
    def get(self, request, voucher_id):
        try:
            from apps.accounting.models import Voucher
            include_attachment = request.query_params.get('include_attachment', 'false').lower() == 'true'
            voucher_qs = Voucher.objects.select_related('company', 'party_ledger').defer('company__signature_data')
            if not include_attachment:
                voucher_qs = voucher_qs.defer('attachment_data')
            voucher = voucher_qs.get(id=voucher_id, company__users__user=request.user)
            data = serialize_voucher_detail(voucher, include_attachment=include_attachment, user=request.user)
            response = Response({"success": True, "data": data})
            v_ver = getattr(voucher, 'version', 1) or 1
            response['ETag'] = f'"v-{voucher.id}-v{v_ver}"'
            response['X-Voucher-Version'] = str(v_ver)
            return response
        except Exception as e:
            return Response({"success": False, "error": str(e)}, status=status.HTTP_400_BAD_REQUEST)

    def delete(self, request, voucher_id):
        try:
            from apps.accounting.models import Voucher
            from apps.accounting.services.voucher_service import VoucherService
            from apps.ledgers.models import Ledger
            
            voucher = Voucher.objects.filter(id=voucher_id, company__users__user=request.user).first()
            if not voucher:
                if not Voucher.objects.filter(id=voucher_id).exists():
                    return Response({
                        "success": False, 
                        "error": "Voucher not found (it does not exist or was already deleted)."
                    }, status=status.HTTP_404_NOT_FOUND)
                return Response({
                    "success": False, 
                    "error": "Permission denied: You do not belong to the company that owns this voucher."
                }, status=status.HTTP_403_FORBIDDEN)

            if not user_has_company_roles(request.user, voucher.company, ['OWNER', 'CA']):
                return Response({
                    "success": False, 
                    "error": "Permission denied: Only Owner or CA can delete or cancel vouchers."
                }, status=status.HTTP_403_FORBIDDEN)

            voucher_type = voucher.voucher_type
            voucher_num = voucher.voucher_number
            type_label = "Credit Note" if voucher_type == 'CREDIT_NOTE' else ("Debit Note" if voucher_type == 'DEBIT_NOTE' else ("Voucher" if voucher_type in ['PAYMENT', 'RECEIPT', 'CONTRA', 'JOURNAL'] else "Invoice"))

            VoucherService.delete_voucher(voucher, user=request.user, reason="User Deletion")

            return Response({
                "success": True, 
                "message": f"{type_label} #{voucher_num} deleted successfully."
            })
        except Exception as e:
            return Response({"success": False, "error": str(e)}, status=status.HTTP_400_BAD_REQUEST)

    def patch(self, request, voucher_id):
        try:
            from apps.accounting.models import Voucher, VoucherItem, LedgerEntry
            from apps.accounting.services.voucher_service import VoucherService
            from apps.accounting.services.allocation_service import PaymentAllocationService
            from apps.inventory.models import Product, ProductCategory
            from apps.gst.services.gst_calculator import GSTCalculator
            from apps.ledgers.models import Ledger, LedgerGroup
            from django.utils import timezone
            from decimal import Decimal
            from django.db.models import Sum, Q
            import re

            data = request.data or {}

            # Optimistic Concurrency Control (OCC): Mandatory Version / If-Match extraction
            submitted_version = data.get('version') if isinstance(data, dict) else None
            if submitted_version is None:
                submitted_version = request.query_params.get('version') or request.META.get('HTTP_X_VOUCHER_VERSION')
            if_match = request.META.get('HTTP_IF_MATCH')

            # Precondition: Version or If-Match MUST be present (P0 Concurrency Requirement)
            if submitted_version is None and not if_match:
                return Response({
                    "success": False,
                    "error": "Precondition Required: Optimistic Concurrency Control requires an explicit 'version' field or 'If-Match' header to prevent lost updates."
                }, status=status.HTTP_428_PRECONDITION_REQUIRED)

            expected_version = None
            if submitted_version is not None:
                try:
                    expected_version = int(submitted_version)
                except (ValueError, TypeError):
                    return Response({
                        "success": False,
                        "error": "Invalid version: version must be an integer."
                    }, status=status.HTTP_400_BAD_REQUEST)
            elif if_match:
                raw_tag = if_match.strip('"').strip()
                if raw_tag == '*':
                    return Response({
                        "success": False,
                        "error": "Wildcard '*' If-Match is not permitted for voucher updates. An explicit numeric version is required."
                    }, status=status.HTTP_428_PRECONDITION_REQUIRED)
                m = re.search(r'(\d+)$', raw_tag)
                if m:
                    expected_version = int(m.group(1))
                else:
                    return Response({
                        "success": False,
                        "error": "Invalid If-Match header format. Expected numeric version."
                    }, status=status.HTTP_400_BAD_REQUEST)

            if expected_version is None:
                return Response({
                    "success": False,
                    "error": "Precondition Required: Valid integer version or numeric If-Match header is required."
                }, status=status.HTTP_428_PRECONDITION_REQUIRED)

            with transaction.atomic():
                try:
                    # Acquire row-level lock on voucher without outer joins (prevents nullable outer join error in Postgres)
                    voucher = Voucher.objects.select_for_update().get(id=voucher_id)
                except Voucher.DoesNotExist:
                    return Response({
                        "success": False,
                        "error": "Voucher not found"
                    }, status=status.HTTP_404_NOT_FOUND)

                if not voucher.company.users.filter(user=request.user).exists():
                    return Response({
                        "success": False,
                        "error": "Permission denied: You do not belong to this company."
                    }, status=status.HTTP_403_FORBIDDEN)

                if not user_has_company_roles(request.user, voucher.company, ['OWNER', 'CA']):
                    return Response({
                        "success": False,
                        "error": "Permission denied: Only Owner or CA can modify vouchers."
                    }, status=status.HTTP_403_FORBIDDEN)

                # Prevent modification of terminal / immutable vouchers
                if voucher.status in ['REVERSED', 'CANCELLED', 'SUPERSEDED']:
                    return Response({
                        "success": False,
                        "error": f"Cannot modify a {voucher.status.lower()} voucher."
                    }, status=status.HTTP_400_BAD_REQUEST)

                current_version = getattr(voucher, 'version', 1) or 1
                if expected_version is not None and current_version != expected_version:
                    return Response({
                        "success": False,
                        "error": f"Conflict: Voucher was modified by another client. Expected version {expected_version}, got {current_version}.",
                        "current_version": current_version
                    }, status=status.HTTP_409_CONFLICT)

                from apps.accounting.services.deduplication_engine import TransactionDeduplicationEngine
                parse_bool = TransactionDeduplicationEngine.parse_bool_flag
                was_posted = voucher.status in ['POSTED', 'VALIDATING']
                has_items = 'items' in data and isinstance(data['items'], list)
                is_invoice_voucher = voucher.voucher_type in ['SALES', 'PURCHASE']
                is_payment_receipt = voucher.voucher_type in ['PAYMENT', 'RECEIPT']

                # Strictly guard prohibited direct financial / status field edits
                if 'status' in data and data.get('status') and str(data.get('status')).upper() != voucher.status:
                    raise ValidationError("Direct modification of voucher status is prohibited. Use post, cancel, or reverse workflows.")
                if 'entries' in data or 'ledger_entries' in data:
                    raise ValidationError("Direct modification of raw double-entry ledger rows is prohibited.")
                prohibited_financial_fields = ('taxable_amount', 'cgst_amount', 'sgst_amount', 'igst_amount', 'tds_amount', 'round_off')
                if any(k in data for k in prohibited_financial_fields):
                    raise ValidationError("Direct modification of computed tax or financial summary fields is prohibited.")
                if 'total_amount' in data and not is_payment_receipt:
                    raise ValidationError("Direct modification of total_amount is prohibited; line items govern invoice totals.")
                if has_items and not is_invoice_voucher:
                    raise ValidationError(f"Financial line items cannot be modified on a {voucher.voucher_type} voucher.")
                if has_items and len(data['items']) == 0:
                    raise ValidationError("Invoice must contain at least one line item.")
                if was_posted and voucher.voucher_type not in ['SALES', 'PURCHASE', 'PAYMENT', 'RECEIPT', 'SALES_INVOICE']:
                    disallowed_keys = [
                        k for k in ('party_ledger_id', 'party_name', 'payment_ledger_id', 'amount', 'total_amount', 'voucher_date', 'voucher_number')
                        if k in data and data.get(k) not in (None, '')
                    ]
                    if disallowed_keys:
                        raise ValidationError(
                            f"Prohibited edit: Financial fields ({', '.join(disallowed_keys)}) cannot be modified on a posted {voucher.voucher_type} voucher."
                        )
                if was_posted and voucher.voucher_type == 'SALES_INVOICE':
                    disallowed_si_keys = [
                        k for k in ('party_ledger_id', 'party_name', 'payment_ledger_id', 'amount', 'total_amount')
                        if k in data and data.get(k) not in (None, '')
                    ]
                    if disallowed_si_keys:
                        raise ValidationError(
                            f"Prohibited edit: Financial fields ({', '.join(disallowed_si_keys)}) cannot be modified on a posted {voucher.voucher_type} voucher."
                        )

                company = voucher.company
                # 1. Resolve party change safely without ever mutating existing party ledger master!
                target_party = voucher.party_ledger
                if 'party_ledger_id' in data and data['party_ledger_id']:
                    new_party = Ledger.objects.filter(id=data['party_ledger_id'], company=company).first()
                    if new_party:
                        target_party = new_party
                elif 'party_name' in data and str(data['party_name']).strip():
                    new_party_name = str(data['party_name']).strip()
                    if not voucher.party_ledger or voucher.party_ledger.name.strip().upper() != new_party_name.upper():
                        target_group_name = 'Sundry Debtors' if voucher.voucher_type == 'SALES' else 'Sundry Creditors'
                        nature = 'ASSET' if voucher.voucher_type == 'SALES' else 'LIABILITY'
                        grp = LedgerGroup.objects.filter(company=company, name=target_group_name).first()
                        if not grp:
                            grp = LedgerGroup.objects.create(company=company, name=target_group_name, nature=nature)
                        target_party = Ledger.objects.filter(company=company, name__iexact=new_party_name).first()
                        if not target_party:
                            target_party = Ledger.objects.create(
                                company=company,
                                name=new_party_name,
                                group=grp,
                                ledger_type='CUSTOMER' if voucher.voucher_type == 'SALES' else 'SUPPLIER'
                            )

                # 2. In-place update: If voucher was posted and items are being replaced, revert stock movements
                has_items = 'items' in data and isinstance(data['items'], list)
                was_posted = voucher.status in ['POSTED', 'VALIDATING']
                if was_posted and has_items:
                    from apps.inventory.services.stock_service import StockService
                    StockService.revert_voucher_stock(voucher)
                    voucher.status = 'DRAFT'
                    voucher.save(update_fields=['status'])

                if 'voucher_number' in data and data['voucher_number']:
                    new_vnum = str(data['voucher_number']).strip()
                    if new_vnum != voucher.voucher_number:
                        if Voucher.objects.filter(company=company, financial_year=voucher.financial_year, voucher_number__iexact=new_vnum).exclude(id=voucher.id).exists():
                            raise ValidationError(f'Voucher number "{new_vnum}" already exists in this financial year.')
                        voucher.voucher_number = new_vnum
                        voucher.reference_number = new_vnum
                if 'voucher_date' in data and data['voucher_date']:
                    voucher.voucher_date = data['voucher_date']
                if 'due_date' in data:
                    dd_val = data.get('due_date')
                    if dd_val in (None, ''):
                        voucher.due_date = None
                    elif hasattr(dd_val, 'year'):
                        voucher.due_date = dd_val
                    else:
                        from datetime import date as _dt_date
                        voucher.due_date = _dt_date.fromisoformat(str(dd_val).split('T')[0])
                if 'narration' in data and data['narration'] is not None:
                    voucher.narration = str(data['narration']).strip()
                if 'buyer_name' in data:
                    voucher.buyer_name = data.get('buyer_name')
                if 'buyer_address' in data:
                    voucher.buyer_address = data.get('buyer_address')
                if 'buyer_gstin' in data:
                    voucher.buyer_gstin = data.get('buyer_gstin')
                if 'buyer_phone' in data:
                    voucher.buyer_phone = data.get('buyer_phone')
                if 'buyer_state_code' in data:
                    voucher.buyer_state_code = data.get('buyer_state_code')

                old_party = voucher.party_ledger
                if target_party != old_party:
                    voucher.party_ledger = target_party
                    if target_party:
                        voucher.buyer_name = target_party.name
                        if target_party.address:
                            voucher.buyer_address = target_party.address
                        if target_party.gstin:
                            voucher.buyer_gstin = target_party.gstin
                        if target_party.state_code:
                            voucher.buyer_state_code = target_party.state_code
                        if target_party.phone:
                            voucher.buyer_phone = target_party.phone

                    # Accountant-Grade Safeguard: Decouple prior payment allocations
                    # When an invoice's party is changed, prior allocations to the old party/cash
                    # cannot legally or accounting-wise apply to the new party.
                    if voucher.voucher_type in ['SALES', 'PURCHASE']:
                        from apps.accounting.models import PaymentAllocation, PaymentAllocationTask
                        from django.db.models import Sum, Q
                        allocs_to_unlink = PaymentAllocation.objects.filter(invoice_voucher=voucher)
                        if allocs_to_unlink.exists():
                            freed_payment_ids = list(set(allocs_to_unlink.values_list('payment_voucher_id', flat=True)))
                            allocs_to_unlink.delete()
                            for pv_id in freed_payment_ids:
                                pv = Voucher.objects.filter(id=pv_id).first()
                                if pv:
                                    allocated_sum = PaymentAllocation.objects.filter(payment_voucher=pv).aggregate(total=Sum('allocated_amount'))['total'] or Decimal('0.00')
                                    rem_funds = max(Decimal('0.00'), pv.total_amount - allocated_sum)
                                    task = PaymentAllocationTask.objects.filter(payment_voucher=pv).first()
                                    if task:
                                        task.allocated_amount = allocated_sum
                                        task.remaining_amount = rem_funds
                                        task.status = 'COMPLETED' if rem_funds == Decimal('0.00') else ('PARTIALLY_ALLOCATED' if allocated_sum > Decimal('0.00') else 'PENDING')
                                        task.save()

                    if not has_items and voucher.voucher_type in ['SALES', 'PURCHASE']:
                        if old_party:
                            voucher.ledger_entries.filter(ledger=old_party).update(ledger=target_party)
                            VoucherService.recalculate_ledger_balance(old_party)
                        if target_party:
                            VoucherService.recalculate_ledger_balance(target_party)

                voucher.save()

                if 'items' in data and isinstance(data['items'], list):
                    # If DRAFT, safe to edit lines in place before initial posting
                    voucher.items.all().delete()
                    voucher.ledger_entries.all().delete()

                    # 3. Process each updated line item
                    total_invoice_value = Decimal('0.00')
                    total_taxable_value = Decimal('0.00')
                    total_cgst = Decimal('0.00')
                    total_sgst = Decimal('0.00')
                    total_igst = Decimal('0.00')

                    party_ledger = voucher.party_ledger

                    for item in data['items']:
                        raw_name = str(item.get('product_name') or item.get('description') or 'Unnamed Product').strip()
                        if not raw_name:
                            continue

                        qty = Decimal(str(item.get('quantity', 1)))
                        rate = Decimal(str(item.get('rate', 0)))
                        hsn = str(item.get('hsn_code', '')).strip()
                        gst_pct = Decimal(str(item.get('gst_rate', 18)))
                        unit = str(item.get('unit', 'PCS')).strip().upper()
                        fractional_units = ['KG', 'KGS', 'KILOGRAM', 'KILOGRAMS', 'LTR', 'LTRS', 'LITRE', 'LITRES', 'LITER', 'LITERS', 'MTR', 'MTRS', 'METER', 'METERS', 'METRE', 'METRES']
                        if unit not in fractional_units:
                            qty = Decimal(str(int(round(float(qty)))))

                        # Resolve category first (especially for purchase vouchers)
                        from apps.inventory.models import ProductCategory
                        from apps.inventory.services.normalization_service import normalize_product_name, get_canonical_key, strip_category_prefix
                        category = None
                        category_id = item.get('category_id') or data.get('category_id')
                        category_name = item.get('category_name') or data.get('category_name')
                        if category_id and str(category_id).strip():
                            try:
                                category = ProductCategory.objects.filter(id=category_id, company=company).first()
                            except Exception:
                                pass
                        elif category_name and str(category_name).strip():
                            c_name_clean = str(category_name).strip()
                            category = ProductCategory.objects.filter(name__iexact=c_name_clean, company=company).first()
                            if not category:
                                try:
                                    category = ProductCategory.objects.create(
                                        company=company,
                                        name=c_name_clean,
                                        hsn_code=hsn,
                                        gst_rate=gst_pct
                                    )
                                except Exception:
                                    category = ProductCategory.objects.filter(name__iexact=c_name_clean, company=company).first()
                                    if not category:
                                        category = ProductCategory.objects.filter(company=company).first()

                        cat_name = category.name if category else None
                        clean_item_name = normalize_product_name(raw_name, cat_name)
                        canon_key = get_canonical_key(raw_name, cat_name)
                        item_brand = str(item.get('brand', '')).strip()

                        product = None
                        prod_id = item.get('product_id')
                        if prod_id and str(prod_id).strip():
                            try:
                                product = Product.objects.filter(id=prod_id, company=company).first()
                            except Exception:
                                product = None

                        # If product was fetched by ID, verify that the brand has not been changed
                        if product:
                            existing_brand = (product.brand or '').strip()
                            if item_brand:
                                if existing_brand.lower() != item_brand.lower():
                                    product = None
                            else:
                                if existing_brand and existing_brand.lower() not in ['unbranded', 'generic']:
                                    product = None

                        if not product and item_brand:
                            # Strict brand search - only match products belonging to this specific brand
                            product = Product.objects.filter(
                                company=company,
                                name__iexact=clean_item_name,
                                brand__iexact=item_brand
                            ).first()
                            if not product:
                                for p in Product.objects.filter(company=company, brand__iexact=item_brand).select_related('category'):
                                    if get_canonical_key(p.name, p.category.name if p.category else cat_name) == canon_key:
                                        product = p
                                        if p.name != clean_item_name:
                                            p.name = clean_item_name
                                            p.save(update_fields=['name'])
                                        break

                        if not product and not item_brand:
                            # Strict unbranded search - NEVER hijack a branded product (like PIX or Modicord)
                            unbranded_q = Q(brand__isnull=True) | Q(brand='') | Q(brand__iexact='unbranded') | Q(brand__iexact='generic')
                            product = Product.objects.filter(
                                company=company,
                                name__iexact=clean_item_name
                            ).filter(unbranded_q).first()
                            if not product:
                                for p in Product.objects.filter(company=company).filter(unbranded_q).select_related('category'):
                                    if get_canonical_key(p.name, p.category.name if p.category else cat_name) == canon_key:
                                        product = p
                                        if p.name != clean_item_name:
                                            p.name = clean_item_name
                                            p.save(update_fields=['name'])
                                        break

                        discount_pct = Decimal(str(item.get('discount_percent', '0.00')))
                        net_rate = (rate * (Decimal('100') - discount_pct) / Decimal('100')).quantize(Decimal('0.01'))

                        if not product:
                            # Auto-create product only if no product exists with this name and brand in inventory
                            if not category:
                                existing_sibling = Product.objects.filter(company=company, name__iexact=clean_item_name).first()
                                if existing_sibling and existing_sibling.category:
                                    category = existing_sibling.category
                                else:
                                    category = ProductCategory.objects.filter(company=company).first()
                            
                            if not category:
                                default_cat_name = "General Belts" if "BELT" in clean_item_name.upper() else "General Products"
                                category = ProductCategory.objects.filter(name__iexact=default_cat_name, company=company).first()
                                if not category:
                                    try:
                                        category = ProductCategory.objects.create(
                                            company=company,
                                            name=default_cat_name,
                                            hsn_code=hsn,
                                            gst_rate=gst_pct
                                        )
                                    except Exception:
                                        category = ProductCategory.objects.filter(company=company).first()
                            import uuid
                            sku = f"{clean_item_name[:4].upper()}-{uuid.uuid4().hex[:6].upper()}"
                            product = Product.objects.create(
                                company=company,
                                category=category,
                                name=clean_item_name,
                                brand=item_brand,
                                sku=sku,
                                hsn_code=hsn or category.hsn_code,
                                gst_rate=gst_pct,
                                unit=unit,
                                purchase_price=net_rate if voucher.voucher_type == 'PURCHASE' else Decimal('0.00'),
                                purchase_price_from_invoice=(voucher.voucher_type == 'PURCHASE'),
                                selling_price=rate if voucher.voucher_type == 'SALES' else Decimal('0.00')
                            )
                        else:
                            if item_brand and not product.brand:
                                product.brand = item_brand
                            category_specified = ('category_id' in item or 'category_name' in item)
                            if category_specified:
                                target_cat_id = category.id if category else None
                                if product.category_id != target_cat_id:
                                    product.category = category
                            elif not product.category and category:
                                product.category = category
                            if voucher.voucher_type == 'PURCHASE' and net_rate > Decimal('0.00'):
                                product.purchase_price = net_rate
                                product.purchase_price_from_invoice = True
                            # Sales vouchers must NEVER mutate product master selling_price (MRP)
                            if hsn:
                                product.hsn_code = hsn
                            if gst_pct > Decimal('0.00'):
                                product.gst_rate = gst_pct
                            product.save()

                        gross = qty * rate
                        discount_amt = (gross * discount_pct / Decimal('100')).quantize(Decimal('0.01'))
                        taxable_amount = gross - discount_amt
                        
                        taxes = GSTCalculator.calculate_taxes(
                            company_state_code=company.state_code if company else None,
                            party_state_code=(party_ledger.state_code if (party_ledger and party_ledger.state_code) else getattr(company, 'state_code', None)),
                            taxable_amount=taxable_amount,
                            gst_rate=gst_pct
                        )
                        total_line_amount = taxable_amount + taxes['total_tax']

                        VoucherItem.objects.create(
                            voucher=voucher,
                            product=product,
                            quantity=qty,
                            rate=rate,
                            discount_percent=discount_pct,
                            discount_amount=discount_amt,
                            taxable_amount=taxable_amount,
                            gst_rate=gst_pct,
                            description=item.get('description', '') or '',
                            total_amount=total_line_amount
                        )

                        total_taxable_value += taxable_amount
                        total_cgst += taxes['cgst']
                        total_sgst += taxes['sgst']
                        total_igst += taxes['igst']
                        total_invoice_value += total_line_amount

                    # Cartage amount
                    try:
                        cartage_amt = Decimal(str(data.get('cartage_amount') or '0.00')).quantize(Decimal('0.01'))
                    except Exception:
                        cartage_amt = Decimal('0.00')

                    # Apply Round Off calculation
                    unrounded_total = total_invoice_value + cartage_amt
                    integer_part = Decimal(int(unrounded_total))
                    decimal_part = unrounded_total - integer_part
                    if decimal_part < Decimal('0.50'):
                        rounded_total = integer_part.quantize(Decimal('0.01'))
                    else:
                        rounded_total = (integer_part + Decimal('1.00')).quantize(Decimal('0.01'))
                    round_off = (rounded_total - unrounded_total).quantize(Decimal('0.01'))

                    # Invariant Check: New total cannot be less than already allocated payment/receipt amount
                    from apps.accounting.models import PaymentAllocation
                    from django.db.models import Sum
                    total_allocated = PaymentAllocation.objects.filter(invoice_voucher=voucher).aggregate(s=Sum('allocated_amount'))['s'] or Decimal('0.00')
                    if rounded_total < total_allocated:
                        raise ValidationError(f"Cannot reduce invoice total to ₹{rounded_total} because ₹{total_allocated} has already been allocated in payments/receipts.")

                    voucher.total_amount = rounded_total
                    voucher.status = 'DRAFT'
                    voucher.save()

                    # Guard against over-allocation if invoice amount decreased:
                    from apps.accounting.models import PaymentAllocation, PaymentAllocationTask
                    from django.db.models import Sum, Q
                    alloc_total = PaymentAllocation.objects.filter(invoice_voucher=voucher).aggregate(total=Sum('allocated_amount'))['total'] or Decimal('0.00')
                    if alloc_total > voucher.total_amount:
                        excess = alloc_total - voucher.total_amount
                        for alloc in PaymentAllocation.objects.filter(invoice_voucher=voucher).order_by('-created_at'):
                            if excess <= Decimal('0.00'):
                                break
                            pv = alloc.payment_voucher
                            if alloc.allocated_amount <= excess:
                                excess -= alloc.allocated_amount
                                alloc.delete()
                            else:
                                alloc.allocated_amount -= excess
                                alloc.save(update_fields=['allocated_amount'])
                                excess = Decimal('0.00')
                            if pv:
                                p_alloc = PaymentAllocation.objects.filter(payment_voucher=pv).aggregate(total=Sum('allocated_amount'))['total'] or Decimal('0.00')
                                p_rem = max(Decimal('0.00'), pv.total_amount - p_alloc)
                                task = PaymentAllocationTask.objects.filter(payment_voucher=pv).first()
                                if task:
                                    task.allocated_amount = p_alloc
                                    task.remaining_amount = p_rem
                                    task.status = 'COMPLETED' if p_rem == Decimal('0.00') else ('PARTIALLY_ALLOCATED' if p_alloc > Decimal('0.00') else 'PENDING')
                                    task.save()

                    from apps.ledgers.models import Ledger, LedgerGroup

                    # 4. Re-create double-entry ledger entries based on voucher_type
                    if voucher.voucher_type == 'SALES':
                        # Debit Party (Customer)
                        if party_ledger:
                            LedgerEntry.objects.create(
                                voucher=voucher,
                                company=company,
                                ledger=party_ledger,
                                debit_amount=rounded_total,
                                credit_amount=Decimal('0.00')
                            )

                        sales_ledger = Ledger.objects.filter(company=company, ledger_type='SALES').first() or \
                                       Ledger.objects.filter(company=company, name__icontains='Sales').first()
                        if not sales_ledger:
                            income_grp, _ = LedgerGroup.objects.get_or_create(company=company, name='Sales Accounts', defaults={'nature': 'INCOME'})
                            sales_ledger, _ = Ledger.objects.get_or_create(company=company, name='Sales Account', defaults={'group': income_grp, 'ledger_type': 'SALES'})

                        LedgerEntry.objects.create(
                            voucher=voucher,
                            company=company,
                            ledger=sales_ledger,
                            debit_amount=Decimal('0.00'),
                            credit_amount=total_taxable_value
                        )

                        tax_grp, _ = LedgerGroup.objects.get_or_create(company=company, name='Duties & Taxes', defaults={'nature': 'LIABILITY'})
                        if total_cgst > 0:
                            output_cgst, _ = Ledger.objects.get_or_create(company=company, name='Output CGST', defaults={'group': tax_grp, 'ledger_type': 'TAX'})
                            LedgerEntry.objects.create(voucher=voucher, company=company, ledger=output_cgst, debit_amount=Decimal('0.00'), credit_amount=total_cgst)
                        if total_sgst > 0:
                            output_sgst, _ = Ledger.objects.get_or_create(company=company, name='Output SGST', defaults={'group': tax_grp, 'ledger_type': 'TAX'})
                            LedgerEntry.objects.create(voucher=voucher, company=company, ledger=output_sgst, debit_amount=Decimal('0.00'), credit_amount=total_sgst)
                        if total_igst > 0:
                            output_igst, _ = Ledger.objects.get_or_create(company=company, name='Output IGST', defaults={'group': tax_grp, 'ledger_type': 'TAX'})
                            LedgerEntry.objects.create(voucher=voucher, company=company, ledger=output_igst, debit_amount=Decimal('0.00'), credit_amount=total_igst)

                        # Credit Cartage Outward
                        if cartage_amt > Decimal('0.00'):
                            from apps.accounting.services.sales_service import SalesInvoiceService
                            cartage_ledger = SalesInvoiceService._get_or_create_cartage_ledger(company, 'OUTWARD')
                            LedgerEntry.objects.create(
                                voucher=voucher,
                                company=company,
                                ledger=cartage_ledger,
                                debit_amount=Decimal('0.00'),
                                credit_amount=cartage_amt
                            )

                        if round_off != Decimal('0.00'):
                            from apps.accounting.services.sales_service import SalesInvoiceService
                            round_off_ledger = SalesInvoiceService._get_or_create_round_off_ledger(company)
                            if round_off < Decimal('0.00'):
                                LedgerEntry.objects.create(voucher=voucher, company=company, ledger=round_off_ledger, debit_amount=abs(round_off), credit_amount=Decimal('0.00'))
                            else:
                                LedgerEntry.objects.create(voucher=voucher, company=company, ledger=round_off_ledger, debit_amount=Decimal('0.00'), credit_amount=round_off)

                    else:
                        # PURCHASE Voucher
                        if party_ledger:
                            LedgerEntry.objects.create(
                                voucher=voucher,
                                company=company,
                                ledger=party_ledger,
                                debit_amount=Decimal('0.00'),
                                credit_amount=rounded_total
                            )

                        purchase_ledger = Ledger.objects.filter(company=company, ledger_type='PURCHASE').first() or \
                                          Ledger.objects.filter(company=company, name__icontains='Purchase').first()
                        if not purchase_ledger:
                            exp_grp, _ = LedgerGroup.objects.get_or_create(company=company, name='Purchase Accounts', defaults={'nature': 'EXPENSE'})
                            purchase_ledger, _ = Ledger.objects.get_or_create(company=company, name='Purchase Account', defaults={'group': exp_grp, 'ledger_type': 'PURCHASE'})

                        LedgerEntry.objects.create(
                            voucher=voucher,
                            company=company,
                            ledger=purchase_ledger,
                            debit_amount=total_taxable_value,
                            credit_amount=Decimal('0.00')
                        )

                        tax_grp, _ = LedgerGroup.objects.get_or_create(company=company, name='Duties & Taxes', defaults={'nature': 'LIABILITY'})
                        if total_cgst > 0:
                            input_cgst, _ = Ledger.objects.get_or_create(company=company, name='Input CGST', defaults={'group': tax_grp, 'ledger_type': 'TAX'})
                            LedgerEntry.objects.create(voucher=voucher, company=company, ledger=input_cgst, debit_amount=total_cgst, credit_amount=Decimal('0.00'))
                        if total_sgst > 0:
                            input_sgst, _ = Ledger.objects.get_or_create(company=company, name='Input SGST', defaults={'group': tax_grp, 'ledger_type': 'TAX'})
                            LedgerEntry.objects.create(voucher=voucher, company=company, ledger=input_sgst, debit_amount=total_sgst, credit_amount=Decimal('0.00'))
                        if total_igst > 0:
                            input_igst, _ = Ledger.objects.get_or_create(company=company, name='Input IGST', defaults={'group': tax_grp, 'ledger_type': 'TAX'})
                            LedgerEntry.objects.create(voucher=voucher, company=company, ledger=input_igst, debit_amount=total_igst, credit_amount=Decimal('0.00'))

                        # Debit Cartage Inward
                        if cartage_amt > Decimal('0.00'):
                            from apps.accounting.services.purchase_service import PurchaseInvoiceService
                            cartage_ledger = PurchaseInvoiceService._get_or_create_cartage_ledger(company, 'INWARD')
                            LedgerEntry.objects.create(
                                voucher=voucher,
                                company=company,
                                ledger=cartage_ledger,
                                debit_amount=cartage_amt,
                                credit_amount=Decimal('0.00')
                            )

                        if round_off != Decimal('0.00'):
                            from apps.accounting.services.purchase_service import PurchaseInvoiceService
                            round_off_ledger = PurchaseInvoiceService._get_or_create_round_off_ledger(company)
                            if round_off > Decimal('0.00'):
                                LedgerEntry.objects.create(voucher=voucher, company=company, ledger=round_off_ledger, debit_amount=round_off, credit_amount=Decimal('0.00'))
                            else:
                                LedgerEntry.objects.create(voucher=voucher, company=company, ledger=round_off_ledger, debit_amount=Decimal('0.00'), credit_amount=abs(round_off))

                    # 5. Re-post voucher to update stock & balances for SALES/PURCHASE item replacements
                    if was_posted or (parse_bool(data['post_immediately']) if 'post_immediately' in data else True):
                        VoucherService.post_voucher(voucher, force_duplicate=True)
                    else:
                        voucher.save()

                    # Recalculate affected ledger balances
                    if voucher.party_ledger:
                        VoucherService.recalculate_ledger_balance(voucher.party_ledger)
                    if target_party and target_party != voucher.party_ledger:
                        VoucherService.recalculate_ledger_balance(target_party)
                    sales_ledger = Ledger.objects.filter(company=company, ledger_type='SALES').first()
                    if sales_ledger:
                        VoucherService.recalculate_ledger_balance(sales_ledger)
                    purch_ledger = Ledger.objects.filter(company=company, ledger_type='PURCHASE').first()
                    if purch_ledger:
                        VoucherService.recalculate_ledger_balance(purch_ledger)
                elif is_payment_receipt and any(k in data for k in ('amount', 'party_ledger_id', 'payment_ledger_id', 'voucher_date')):
                    # Update Payment or Receipt voucher financial fields
                    from apps.ledgers.models import Ledger
                    from datetime import date

                    # Track all affected ledgers (previous + new)
                    affected_ledger_ids = set(voucher.ledger_entries.values_list('ledger_id', flat=True))
                    if voucher.party_ledger_id:
                        affected_ledger_ids.add(voucher.party_ledger_id)

                    if 'party_ledger_id' in data and data['party_ledger_id']:
                        party_ledger = Ledger.objects.get(id=data['party_ledger_id'], company=company)
                        voucher.party_ledger = party_ledger
                    else:
                        party_ledger = voucher.party_ledger

                    payment_ledger_id = data.get('payment_ledger_id')
                    if payment_ledger_id:
                        payment_ledger = Ledger.objects.get(id=payment_ledger_id, company=company)
                    else:
                        # Resolve existing non-party ledger BEFORE clearing entries
                        existing_entry = voucher.ledger_entries.exclude(ledger=party_ledger).first()
                        payment_ledger = existing_entry.ledger if existing_entry else None

                    if not party_ledger or not payment_ledger:
                        raise ValueError("Both party ledger and cash/bank ledger are required to update a payment/receipt voucher.")

                    affected_ledger_ids.add(party_ledger.id)
                    affected_ledger_ids.add(payment_ledger.id)

                    # 1. Clear old allocations and ledger entries without creating cancellation/reversal artifacts
                    from apps.accounting.models import PaymentAllocation
                    from django.db.models import Q
                    PaymentAllocation.objects.filter(
                        Q(payment_voucher=voucher) | Q(invoice_voucher=voucher)
                    ).delete()
                    voucher.ledger_entries.all().delete()
                    voucher.status = 'DRAFT'
                    voucher.save(update_fields=['status'])

                    # Update amount
                    if 'amount' in data and data['amount']:
                        amount = abs(Decimal(str(data['amount'])))
                    else:
                        amount = voucher.total_amount

                    voucher.total_amount = amount

                    if 'reference_number' in data:
                        voucher.reference_number = str(data.get('reference_number') or '').strip()
                    if 'narration' in data:
                        voucher.narration = str(data.get('narration') or '').strip()
                    if 'voucher_date' in data and data['voucher_date']:
                        voucher.voucher_date = date.fromisoformat(str(data['voucher_date']))

                    # 4. Create new ledger entries
                    if voucher.voucher_type == 'RECEIPT':
                        LedgerEntry.objects.create(voucher=voucher, company=company, ledger=payment_ledger, debit_amount=amount, credit_amount=Decimal('0.00'), narration=f"Receipt from {party_ledger.name}")
                        LedgerEntry.objects.create(voucher=voucher, company=company, ledger=party_ledger, debit_amount=Decimal('0.00'), credit_amount=amount, narration=f"Receipt via {payment_ledger.name}")
                    else:
                        LedgerEntry.objects.create(voucher=voucher, company=company, ledger=party_ledger, debit_amount=amount, credit_amount=Decimal('0.00'), narration=f"Payment via {payment_ledger.name}")
                        LedgerEntry.objects.create(voucher=voucher, company=company, ledger=payment_ledger, debit_amount=Decimal('0.00'), credit_amount=amount, narration=f"Payment to {party_ledger.name}")

                    # 5. Re-post voucher cleanly when it was posted or post_immediately requested
                    if was_posted or (parse_bool(data['post_immediately']) if 'post_immediately' in data else True):
                        VoucherService.post_voucher(voucher, force_duplicate=True)

                    # 6. Auto-allocate against unpaid invoices FIFO or preferred invoice
                    preferred_inv_id = data.get('invoice_id') or data.get('allocated_invoice_id') or data.get('preferred_invoice_id')
                    PaymentAllocationService.auto_allocate_voucher(voucher, preferred_invoice_id=preferred_inv_id)

                    # 7. Recalculate balances for all affected ledgers (old and new)
                    for lid in affected_ledger_ids:
                        l = Ledger.objects.filter(id=lid).first()
                        if l:
                            VoucherService.recalculate_ledger_balance(l)
                else:
                    # Metadata-only PATCH (or party reassignment without items):
                    # Never re-post an already-POSTED voucher; only post a DRAFT if post_immediately=True is explicitly requested.
                    if 'reference_number' in data:
                        voucher.reference_number = str(data.get('reference_number') or '').strip()
                    voucher.save()
                    if not was_posted and voucher.status == 'DRAFT' and parse_bool(data.get('post_immediately')):
                        VoucherService.post_voucher(voucher)

                # Increment OCC version counter
                voucher.version = getattr(voucher, 'version', 1) + 1
                voucher.save(update_fields=['version'])

                from apps.audit.services.audit_service import AuditService
                AuditService.log_action(
                    company=company,
                    user=request.user,
                    action='UPDATE',
                    model_name='Voucher',
                    record_id=voucher.id,
                    changes={
                        "voucher_number": voucher.voucher_number,
                        "voucher_type": voucher.voucher_type,
                        "voucher_date": str(voucher.voucher_date),
                        "total_amount": str(voucher.total_amount),
                        "party": voucher.party_ledger.name if voucher.party_ledger else None,
                        "narration": voucher.narration
                    }
                )

                # Force refresh DocumentSnapshot and invalidate PDF cache for edited voucher
                try:
                    from apps.documents.services.snapshot_service import DocumentSnapshotService
                    from apps.documents.services.pdf_service import DocumentPDFService
                    snap = DocumentSnapshotService.get_or_create_voucher_snapshot(voucher, user=request.user, force_refresh=True)
                    DocumentPDFService.invalidate_cache_for_snapshot(snap)
                except Exception as snap_err:
                    import logging
                    logging.getLogger(__name__).warning(f"Could not refresh DocumentSnapshot after voucher patch: {snap_err}")

            type_label = "Voucher" if voucher.voucher_type in ['PAYMENT', 'RECEIPT', 'CONTRA', 'JOURNAL'] else "Invoice"
            response = Response({
                "success": True, 
                "message": f"{voucher.voucher_type.title()} {type_label} #{voucher.voucher_number} updated successfully.",
                "voucher": {
                    "id": str(voucher.id),
                    "voucher_number": voucher.voucher_number,
                    "voucher_date": str(voucher.voucher_date),
                    "status": voucher.status,
                    "total_amount": str(voucher.total_amount),
                    "version": voucher.version,
                    "party_name": voucher.party_ledger.name if voucher.party_ledger else ""
                }
            })
            response['ETag'] = f'"v-{voucher.id}-v{voucher.version}"'
            response['X-Voucher-Version'] = str(voucher.version)
            return response
        except Exception as e:
            return Response({"success": False, "error": str(e)}, status=status.HTTP_400_BAD_REQUEST)

    def put(self, request, voucher_id):
        return self.patch(request, voucher_id)

class VoucherAttachmentAPIView(APIView):
    """
    Dedicated endpoint for on-demand attachment fetching.
    Prevents large Base64 blobs from bloating standard voucher queries and list endpoints.
    """
    def get_permissions(self):
        return [IsAuthenticated(), IsCompanyMember()]

    def get(self, request, voucher_id):
        try:
            from apps.accounting.models import Voucher
            voucher = Voucher.objects.only('id', 'attachment_data', 'attachment_mime').get(
                id=voucher_id, company__users__user=request.user
            )
            return Response({
                "success": True,
                "has_attachment": bool(voucher.attachment_data),
                "attachment_data": voucher.attachment_data,
                "attachment_mime": voucher.attachment_mime,
            })
        except Voucher.DoesNotExist:
            return Response({"success": False, "error": "Voucher not found"}, status=status.HTTP_404_NOT_FOUND)
        except Exception as e:
            return Response({"success": False, "error": str(e)}, status=status.HTTP_400_BAD_REQUEST)

class LedgerStatementAPIView(APIView):
    permission_classes = [IsAuthenticated, IsCompanyMember]
    
    def get(self, request, *args, **kwargs):
        company_id = kwargs.get('company_id')
        ledger_id = kwargs.get('ledger_id') or kwargs.get('pk')
        if not company_id and len(args) == 2:
            company_id, ledger_id = args
        elif not company_id and len(args) == 1:
            ledger_id = args[0]

        try:
            from apps.accounting.models import LedgerEntry, Voucher, FinancialYear
            from apps.ledgers.models import Ledger
            from apps.companies.models import Company
            from apps.accounting.services.party_balance_service import PartyBalanceService
            from apps.accounting.services.effective_voucher_service import EffectiveVoucherService
            from decimal import Decimal
            from datetime import datetime
            import collections
            from django.db.models import Sum

            if not company_id:
                cid = request.headers.get('X-Company-ID') or request.query_params.get('company_id')
                if cid:
                    company = Company.objects.get(id=cid, users__user=request.user)
                else:
                    company = Company.objects.filter(users__user=request.user).first()
            else:
                company = Company.objects.get(id=company_id, users__user=request.user)

            if not company:
                return Response({"success": False, "error": "Company not found or access denied."}, status=404)
            
            # REMOVED: SalesInvoiceService.reassign_misallocated_tax_entries(company)
            # A read-only statement request must remain read-only.

            ledger = Ledger.objects.select_related('group').get(id=ledger_id, company=company)

            # Date Range Filters
            from_date_str = request.query_params.get('from_date')
            to_date_str = request.query_params.get('to_date')

            from_date = None
            to_date = None
            if from_date_str and from_date_str.strip():
                try:
                    from_date = datetime.strptime(from_date_str.strip(), '%Y-%m-%d').date()
                except ValueError:
                    pass
            if to_date_str and to_date_str.strip():
                try:
                    to_date = datetime.strptime(to_date_str.strip(), '%Y-%m-%d').date()
                except ValueError:
                    pass

            # Fallback to Financial Year if dates are omitted
            fy_id = request.query_params.get('financial_year_id') or request.headers.get('X-Financial-Year-ID')
            if fy_id and (not from_date or not to_date):
                fy = FinancialYear.objects.filter(id=fy_id, company=company).first()
                if fy:
                    if not from_date:
                        from_date = fy.start_date
                    if not to_date:
                        to_date = fy.end_date

            # Pagination parameters (Capped at 50 max rows per request)
            try:
                limit = min(max(int(request.query_params.get('limit', 50)), 1), 50)
            except (ValueError, TypeError):
                limit = 50

            try:
                offset = max(int(request.query_params.get('offset', 0)), 0)
            except (ValueError, TypeError):
                offset = 0

            role = ledger.canonical_role
            normal_bal = ledger.normal_balance
            
            # 1. Opening Balance Calculation (Optimized with DB Aggregation)
            # Check if double-entry opening vouchers exist for this ledger
            has_opening_entries = LedgerEntry.objects.filter(
                ledger=ledger,
                voucher__company=company,
                voucher__status__in=['POSTED', 'REVERSED', 'CORRECTED'],
                voucher__voucher_type__in=['OPENING', 'OPENING_INVOICE', 'OPENING_BILL']
            ).exists()

            # Pre-period transactions (strictly effective vouchers, excluding pure OPENING vouchers)
            pre_period_dr = Decimal('0.00')
            pre_period_cr = Decimal('0.00')
            
            if from_date:
                pre_agg = LedgerEntry.objects.filter(
                    ledger=ledger,
                    voucher__company=company,
                    voucher__status__in=['POSTED', 'REVERSED', 'CORRECTED'],
                    voucher__voucher_date__lt=from_date
                ).exclude(
                    voucher__voucher_type='OPENING'
                ).aggregate(
                    dr=Sum('debit_amount'),
                    cr=Sum('credit_amount')
                )
                pre_period_dr = Decimal(str(pre_agg['dr'] or '0.00'))
                pre_period_cr = Decimal(str(pre_agg['cr'] or '0.00'))

            # Initial opening balance from ledger master
            initial_op = Decimal(str(ledger.opening_balance or '0.00'))
            if ledger.opening_balance_type == 'CREDIT':
                pre_period_cr += initial_op
            else:
                pre_period_dr += initial_op

            # Period Opening Balance
            op_balance_info = PartyBalanceService.get_balance_from_components(role, pre_period_dr, pre_period_cr, normal_balance=normal_bal)
            period_opening_amount = op_balance_info['display_amount']
            period_opening_type = op_balance_info['balance_direction']

            # 2. Period Transactions Query (strictly effective business vouchers, excluding pure OPENING vouchers)
            entries_qs = LedgerEntry.objects.filter(
                ledger=ledger,
                voucher__company=company,
                voucher__status__in=['POSTED', 'REVERSED', 'CORRECTED']
            ).exclude(
                voucher__voucher_type='OPENING'
            ).select_related('voucher', 'voucher__party_ledger')

            if from_date:
                entries_qs = entries_qs.filter(voucher__voucher_date__gte=from_date)
            if to_date:
                entries_qs = entries_qs.filter(voucher__voucher_date__lte=to_date)

            entries_qs = entries_qs.order_by('voucher__voucher_date', 'created_at', 'id')

            # Aggregate total period debit & credit
            total_count = entries_qs.count()
            period_agg = entries_qs.aggregate(
                total_dr=Sum('debit_amount'),
                total_cr=Sum('credit_amount')
            )
            total_period_debit = Decimal(str(period_agg['total_dr'] or '0.00'))
            total_period_credit = Decimal(str(period_agg['total_cr'] or '0.00'))

            # 3. Closing Balance Calculation
            total_cumulative_dr = pre_period_dr + total_period_debit
            total_cumulative_cr = pre_period_cr + total_period_credit
            
            cl_balance_info = PartyBalanceService.get_balance_from_components(role, total_cumulative_dr, total_cumulative_cr, normal_balance=normal_bal)
            closing_amount = cl_balance_info['display_amount']
            closing_type = cl_balance_info['balance_direction']
            semantic_state = cl_balance_info['balance_state']

            # Stock-in-Hand / Inventory live valuation integration
            is_stock_ledger = bool(
                ledger.ledger_type == 'ASSET' and (
                    'STOCK' in ledger.name.upper() or 'INVENTORY' in ledger.name.upper() or
                    (ledger.group and ('STOCK' in ledger.group.name.upper() or 'INVENTORY' in ledger.group.name.upper()))
                )
            )
            inventory_summary = None
            if is_stock_ledger:
                from apps.accounting.services.financial_statements_service import FinancialStatementsService
                from apps.inventory.models import Product
                live_stock_val = FinancialStatementsService.get_inventory_valuation(company)
                op_stock_val = FinancialStatementsService.calculate_opening_stock_valuation(company, as_of_date=from_date)
                in_stock_count = Product.objects.filter(company=company, is_active=True, stock_quantity__gt=0).count()
                total_product_count = Product.objects.filter(company=company, is_active=True).count()

                top_items = []
                for p in Product.objects.filter(company=company, is_active=True, stock_quantity__gt=0):
                    qty = Decimal(str(p.stock_quantity or 0))
                    rate = Decimal(str(p.purchase_price or 0))
                    val = qty * rate
                    top_items.append({
                        "id": str(p.id),
                        "name": p.name,
                        "sku": p.sku or "",
                        "quantity": float(qty),
                        "unit": p.unit or "Pcs",
                        "purchase_price": float(rate),
                        "valuation": float(val.quantize(Decimal('0.01')))
                    })
                top_items.sort(key=lambda x: x["valuation"], reverse=True)
                top_items = top_items[:20]

                inventory_summary = {
                    "is_stock_ledger": True,
                    "live_valuation": float(live_stock_val),
                    "opening_valuation": float(op_stock_val),
                    "in_stock_count": in_stock_count,
                    "total_product_count": total_product_count,
                    "top_products": top_items
                }

                if total_count == 0 and initial_op == Decimal('0.00'):
                    period_opening_amount = op_stock_val
                    period_opening_type = 'DR'
                    closing_amount = live_stock_val
                    closing_type = 'DR'
                    semantic_state = 'IN_HAND'
                    cl_balance_info = dict(cl_balance_info)
                    cl_balance_info['owner_headline'] = 'LIVE STOCK IN HAND'
                    cl_balance_info['explanation'] = f"Live inventory valuation across {in_stock_count} in-stock products"

            # Cash and Bank specialized headlines
            is_cash_ledger = bool(ledger.ledger_type == 'CASH' or 'CASH' in ledger.name.upper())
            is_bank_ledger = bool(ledger.ledger_type == 'BANK' or 'BANK' in ledger.name.upper())

            if is_cash_ledger:
                cl_balance_info = dict(cl_balance_info)
                if closing_amount == Decimal('0.00'):
                    cl_balance_info['owner_headline'] = 'CASH BALANCE: ₹0.00'
                    cl_balance_info['explanation'] = 'No cash in hand currently.'
                elif closing_type == 'DEBIT':
                    cl_balance_info['owner_headline'] = 'CASH IN HAND'
                    cl_balance_info['explanation'] = f"Available physical cash balance: ₹{Decimal(str(closing_amount)).quantize(Decimal('0.00')):,.2f}"
                else:
                    cl_balance_info['owner_headline'] = 'CASH OVERDRAWN (CR)'
                    cl_balance_info['explanation'] = f"Cash account is negative by ₹{Decimal(str(closing_amount)).quantize(Decimal('0.00')):,.2f}. Recorded outflows exceed inflows."
            elif is_bank_ledger:
                cl_balance_info = dict(cl_balance_info)
                if closing_amount == Decimal('0.00'):
                    cl_balance_info['owner_headline'] = 'BANK BALANCE: ₹0.00'
                    cl_balance_info['explanation'] = 'Zero bank balance.'
                elif closing_type == 'DEBIT':
                    cl_balance_info['owner_headline'] = 'BANK BALANCE'
                    cl_balance_info['explanation'] = f"Available bank balance: ₹{Decimal(str(closing_amount)).quantize(Decimal('0.00')):,.2f}"
                else:
                    cl_balance_info['owner_headline'] = 'BANK OVERDRAFT (OD)'
                    cl_balance_info['explanation'] = f"Bank account has overdraft / credit balance of ₹{Decimal(str(closing_amount)).quantize(Decimal('0.00')):,.2f}."

            # 4. Running balance at start of page (Offset > 0)
            page_cumulative_dr = pre_period_dr
            page_cumulative_cr = pre_period_cr
            
            if offset > 0 and total_count > 0:
                prior_ids = entries_qs.values('id')[:offset]
                prior_offset_agg = LedgerEntry.objects.filter(id__in=prior_ids).aggregate(
                    prior_dr=Sum('debit_amount'),
                    prior_cr=Sum('credit_amount')
                )
                page_cumulative_dr += Decimal(str(prior_offset_agg['prior_dr'] or '0.00'))
                page_cumulative_cr += Decimal(str(prior_offset_agg['prior_cr'] or '0.00'))

            # Project ONLY required table columns (strictly exclude attachment_data)
            projected_qs = entries_qs.only(
                'id', 'voucher_id', 'ledger_id', 'debit_amount', 'credit_amount', 'narration', 'created_at',
                'voucher__id', 'voucher__voucher_number', 'voucher__voucher_type', 'voucher__voucher_date',
                'voucher__narration', 'voucher__buyer_name', 'voucher__party_ledger__name'
            )
            entries = list(projected_qs[offset:offset+limit])

            # Batch fetch opposing entries
            voucher_ids = [e.voucher_id for e in entries if e.voucher_id]
            siblings = LedgerEntry.objects.filter(
                voucher_id__in=voucher_ids
            ).select_related('ledger').only(
                'id', 'voucher_id', 'ledger_id', 'debit_amount', 'credit_amount',
                'ledger__name', 'ledger__ledger_type'
            )

            voucher_entries_map = collections.defaultdict(list)
            for s in siblings:
                voucher_entries_map[s.voucher_id].append(s)

            # Build statement rows
            statement_rows = []
            
            # Tracker for running balance
            running_dr = page_cumulative_dr
            running_cr = page_cumulative_cr
            
            for e in entries:
                dr = Decimal(str(e.debit_amount or '0.00'))
                cr = Decimal(str(e.credit_amount or '0.00'))

                running_dr += dr
                running_cr += cr
                
                row_bal_info = PartyBalanceService.get_balance_from_components(role, running_dr, running_cr, normal_balance=normal_bal)

                amt = dr if dr > Decimal('0.00') else cr
                if normal_bal == 'CREDIT':
                    effect_sign = '+' if cr > 0 else ('-' if dr > 0 else '')
                    effect_amount = cr if cr > 0 else dr
                else:
                    effect_sign = '+' if dr > 0 else ('-' if cr > 0 else '')
                    effect_amount = dr if dr > 0 else cr

                effect_on_balance = f"{effect_sign}₹{Decimal(str(effect_amount)).quantize(Decimal('0.00'))}" if effect_sign else "₹0.00"

                # Opposing ledger logic:
                v_sibs = voucher_entries_map.get(e.voucher_id, [])
                if dr > 0:
                    opp = [s for s in v_sibs if s.id != e.id and s.credit_amount > 0]
                else:
                    opp = [s for s in v_sibs if s.id != e.id and s.debit_amount > 0]

                if not opp:
                    opp = [s for s in v_sibs if s.id != e.id]

                prefix = "To " if dr > 0 else "By "
                opposing_details = []
                for s in opp:
                    opp_amt = s.credit_amount if dr > 0 else s.debit_amount
                    opposing_details.append({
                        "ledger_name": s.ledger.name if s.ledger else "Unknown",
                        "amount": str(opp_amt)
                    })

                v_type = e.voucher.voucher_type if e.voucher else ""
                v_type_display = v_type
                raw_particulars = ""

                if v_type == 'SALES' and (is_cash_ledger or is_bank_ledger):
                    v_type_display = "CASH SALE" if is_cash_ledger else "BANK SALE"
                    buyer = (e.voucher.buyer_name or '').strip() if e.voucher else ''
                    if buyer and buyer.upper() != 'CASH':
                        raw_particulars = f"Cash Sale ({buyer})"
                    else:
                        raw_particulars = f"Cash Sale (Inv #{e.voucher.voucher_number})" if e.voucher else "Cash Sale"
                elif v_type == 'PURCHASE' and (is_cash_ledger or is_bank_ledger):
                    v_type_display = "CASH PURCHASE" if is_cash_ledger else "BANK PURCHASE"
                    party = (e.voucher.party_ledger.name if (e.voucher and e.voucher.party_ledger and e.voucher.party_ledger.id != ledger.id) else '')
                    if party and party.upper() != 'CASH':
                        raw_particulars = f"Cash Purchase ({party})"
                    else:
                        raw_particulars = f"Cash Purchase (Bill #{e.voucher.voucher_number})" if e.voucher else "Cash Purchase"
                elif v_type == 'RECEIPT' and is_cash_ledger:
                    bank_sibs = [s for s in opposing_details if 'bank' in s['ledger_name'].lower()]
                    if cr > 0 and bank_sibs:
                        raw_particulars = f"Deposit to {bank_sibs[0]['ledger_name']}"
                        v_type_display = "DEPOSIT"
                    elif dr > 0 and bank_sibs:
                        raw_particulars = f"Withdrawal from {bank_sibs[0]['ledger_name']}"
                        v_type_display = "WITHDRAWAL"
                    elif dr > 0 and opposing_details:
                        raw_particulars = f"Received from {opposing_details[0]['ledger_name']}"
                    elif opposing_details:
                        raw_particulars = f"Paid to {opposing_details[0]['ledger_name']}"
                elif v_type == 'PAYMENT' and is_cash_ledger:
                    if opposing_details:
                        raw_particulars = f"Paid to {opposing_details[0]['ledger_name']}"
                    else:
                        raw_particulars = f"Payment #{e.voucher.voucher_number}" if e.voucher else "Payment"

                if not raw_particulars:
                    if not opposing_details:
                        particulars = e.narration or (e.voucher.narration if e.voucher else "")
                    else:
                        non_tax = [s for s in opposing_details if not any(t in s['ledger_name'].upper() for t in ['IGST', 'CGST', 'SGST', 'ROUND'])]
                        if len(non_tax) == 1:
                            particulars = f"{prefix}{non_tax[0]['ledger_name']}"
                        elif len(opposing_details) == 1:
                            particulars = f"{prefix}{opposing_details[0]['ledger_name']}"
                        else:
                            first_name = (non_tax[0]['ledger_name'] if non_tax else opposing_details[0]['ledger_name'])
                            particulars = f"{prefix}{first_name} & others"
                else:
                    particulars = raw_particulars

                is_overdrawn = bool(
                    (normal_bal == 'DEBIT' and row_bal_info['balance_direction'] == 'CREDIT') or
                    (normal_bal == 'CREDIT' and row_bal_info['balance_direction'] == 'DEBIT')
                )
                direction_short = 'Dr' if row_bal_info['balance_direction'] == 'DEBIT' else ('Cr' if row_bal_info['balance_direction'] == 'CREDIT' else '')

                statement_rows.append({
                    "id": str(e.id),
                    "date": e.voucher.voucher_date.strftime('%Y-%m-%d') if e.voucher and e.voucher.voucher_date else "",
                    "voucher_id": str(e.voucher.id) if e.voucher else None,
                    "voucher_number": e.voucher.voucher_number if e.voucher else "",
                    "voucher_type": e.voucher.voucher_type if e.voucher else "",
                    "voucher_type_display": v_type_display,
                    "particulars": particulars,
                    "narration": e.narration or (e.voucher.narration if e.voucher else ""),
                    "amount": f"{Decimal(str(amt)).quantize(Decimal('0.00'))}",
                    "effect_on_balance": effect_on_balance,
                    "effect_sign": effect_sign,
                    "debit": str(dr),
                    "credit": str(cr),
                    "running_balance": f"{Decimal(str(row_bal_info['display_amount'])).quantize(Decimal('0.00'))}",
                    "running_balance_type": row_bal_info['balance_direction'],
                    "running_balance_short_type": direction_short,
                    "running_balance_state": row_bal_info['balance_state'],
                    "is_overdrawn": is_overdrawn,
                    "opposing_details": opposing_details
                })

            return Response({
                "success": True,
                "data": {
                    "ledger": {
                        "id": ledger.id,
                        "name": ledger.name,
                        "ledger_type": ledger.ledger_type,
                        "group_name": ledger.group.name if ledger.group else "",
                        "normal_balance": normal_bal,
                        "current_balance": str(closing_amount if (is_stock_ledger and total_count == 0) else ledger.current_balance),
                        "balance_type": ledger.opening_balance_type,
                        "is_cash_ledger": is_cash_ledger,
                        "is_bank_ledger": is_bank_ledger,
                    },
                    "inventory_summary": inventory_summary,
                    "party_role": role,
                    "opening_balance": f"{Decimal(str(period_opening_amount)).quantize(Decimal('0.00'))}",
                    "opening_balance_type": period_opening_type,
                    "period_debit": f"{Decimal(str(total_period_debit)).quantize(Decimal('0.00'))}",
                    "period_credit": f"{Decimal(str(total_period_credit)).quantize(Decimal('0.00'))}",
                    "closing_balance": f"{Decimal(str(closing_amount)).quantize(Decimal('0.00'))}",
                    "closing_balance_type": closing_type,
                    "semantic_state": semantic_state,
                    "display_amount": f"{Decimal(str(closing_amount)).quantize(Decimal('0.00'))}",
                    "owner_headline": cl_balance_info['owner_headline'],
                    "explanation": cl_balance_info['explanation'],
                    "entries": statement_rows,
                    "pagination": {
                        "limit": limit,
                        "offset": offset,
                        "total_count": total_count,
                        "has_more": (offset + limit) < total_count
                    }
                }
            })
        except Exception as e:
            import traceback
            traceback.print_exc()
            return Response({"error": str(e)}, status=400)

class CreatePaymentReceiptAPIView(APIView):
    """
    Create a Payment or Receipt voucher.
    Payment = You PAY a supplier (Debit Supplier, Credit Cash/Bank)
    Receipt = You RECEIVE money from a customer (Debit Cash/Bank, Credit Customer)
    
    Expects JSON:
    {
        "company_id": "uuid",
        "voucher_type": "PAYMENT" or "RECEIPT",
        "party_ledger_id": "uuid",     # Customer or Supplier ledger
        "payment_ledger_id": "uuid",    # Cash or Bank ledger
        "amount": "5000.00",
        "narration": "Payment against invoice SAL-001",
        "voucher_date": "2026-08-27"    # optional, defaults to today
    }
    """
    permission_classes = [IsAuthenticated, CanPostVoucher]

    def post(self, request):
        from apps.accounting.models import Voucher, LedgerEntry
        from datetime import date
        import uuid as uuid_lib

        data = request.data
        try:
            from apps.common.tenant import get_company_ledger
            from apps.common.money import to_decimal, quantize_money
            from apps.accounting.services.sequence_service import InvoiceSequenceService
            from apps.accounting.services.allocation_service import PaymentAllocationService
            from apps.accounts.permissions import user_has_company_roles

            company = Company.objects.get(id=data['company_id'], users__user=request.user, is_active=True)
            
            if not user_has_company_roles(request.user, company, ['OWNER', 'CA', 'EMPLOYEE']):
                return Response({"success": False, "error": "Permission denied: Your role cannot create payment/receipt vouchers."}, status=403)

            party_ledger = get_company_ledger(company, data['party_ledger_id'], "Party Ledger")
            payment_ledger = get_company_ledger(company, data['payment_ledger_id'], "Payment/Bank Ledger")
            
            voucher_type = data.get('voucher_type', 'RECEIPT').upper()
            if voucher_type not in ('PAYMENT', 'RECEIPT'):
                return Response({"success": False, "error": "voucher_type must be PAYMENT or RECEIPT"}, status=400)
            
            amount = abs(quantize_money(data.get('amount', '0.00')))
            if amount <= Decimal('0.00'):
                return Response({"success": False, "error": "Amount must be greater than 0"}, status=400)
            
            voucher_date_str = data.get('voucher_date')
            voucher_date = date.fromisoformat(voucher_date_str) if voucher_date_str else date.today()

            # Smart Deduplication Gatekeeper with Role-Authorized Override
            from apps.accounting.services.deduplication_engine import TransactionDeduplicationEngine
            parse_bool = TransactionDeduplicationEngine.parse_bool_flag
            force_duplicate_override = TransactionDeduplicationEngine.authorize_and_resolve_duplicate_override(request, company, data)
            ref_num = str(data.get('reference_number') or '').strip()
            invoice_id = data.get('invoice_id') or data.get('allocated_invoice_id') or data.get('preferred_invoice_id')

            dup_result = TransactionDeduplicationEngine.check_duplicate_candidate(
                company=company,
                voucher_type=voucher_type,
                party_ledger=party_ledger,
                total_amount=amount,
                voucher_date=voucher_date,
                preferred_invoice_id=invoice_id,
                reference_number=ref_num or None,
                payment_ledger_id=str(payment_ledger.id),
            )
            if not force_duplicate_override and dup_result.get('is_duplicate'):
                return Response({
                    "success": False,
                    "is_duplicate": True,
                    "requires_confirmation": True,
                    "error": dup_result.get('reason'),
                    "rule": dup_result.get('rule'),
                    "matching_voucher": dup_result.get('matching_voucher')
                }, status=status.HTTP_409_CONFLICT)

            is_cash_payment = (payment_ledger.ledger_type == 'CASH' or 'CASH' in (payment_ledger.name or '').upper())
            force_statutory = parse_bool(data.get('allow_statutory_override'))

            # 1. Statutory Limit: Section 269ST (Receipts >= ₹2,00,000 in cash)
            if voucher_type == 'RECEIPT' and is_cash_payment and amount >= Decimal('200000.00') and not force_statutory:
                return Response({
                    "success": False,
                    "error": f"Section 269ST Violation: Under Section 269ST of the Income Tax Act, accepting cash receipts of ₹2,00,000 or more in aggregate from a person in a single day is strictly prohibited (Penalty under Section 271DA is 100% of the cash received: ₹{amount:,.2f}). Please receive this via Bank/UPI/Cheque or confirm override.",
                    "statutory_code": "SECTION_269ST_VIOLATION",
                    "threshold": "200000.00",
                    "amount": str(amount),
                    "requires_confirmation": True
                }, status=400)

            # 2. Statutory Limit: Section 40A(3) (Cash expenses/payments > ₹10,000)
            if voucher_type == 'PAYMENT' and is_cash_payment and amount > Decimal('10000.00') and not force_statutory:
                is_transport = any(k in (party_ledger.name or '').lower() for k in ['transport', 'freight', 'cartage', 'cargo', 'logistics'])
                tax_limit = Decimal('35000.00') if is_transport else Decimal('10000.00')
                if amount > tax_limit:
                    return Response({
                        "success": False,
                        "error": f"Section 40A(3) Disallowance Warning: Cash payments exceeding ₹{tax_limit:,.0f} in a single day to a supplier/person are completely disallowed as business expenditure under Section 40A(3) of the Income Tax Act. Please pay via Bank/UPI/Cheque or confirm override.",
                        "statutory_code": "SECTION_40A3_DISALLOWANCE",
                        "threshold": str(tax_limit),
                        "amount": str(amount),
                        "requires_confirmation": True
                    }, status=400)

            # 3. Cash in Hand Deficit Guard (Negative Cash Protection)
            if voucher_type == 'PAYMENT' and is_cash_payment and not parse_bool(data.get('allow_negative_cash')):
                avail_cash = quantize_money(payment_ledger.current_balance or Decimal('0.00'))
                if avail_cash < amount:
                    deficit = quantize_money(amount - avail_cash)
                    return Response({
                        "success": False,
                        "error": f"Insufficient Cash in Hand! Available balance in '{payment_ledger.name}' is ₹{avail_cash:,.2f}, but payment is ₹{amount:,.2f}. Recording this outflow would cause a negative cash balance (-₹{deficit:,.2f}), which violates Indian accounting standards. Please record incoming cash receipts or cash withdrawal from bank first.",
                        "cash_code": "NEGATIVE_CASH_DEFICIT",
                        "available_cash": str(avail_cash),
                        "deficit": str(deficit),
                        "requires_confirmation": True
                    }, status=400)

            with transaction.atomic():
                # Sequential number generator with select_for_update
                voucher_number, fy = InvoiceSequenceService.get_next_number(company, voucher_type, voucher_date)

                voucher = Voucher.objects.create(
                    company=company,
                    financial_year=fy,
                    voucher_type=voucher_type,
                    voucher_number=voucher_number,
                    voucher_date=voucher_date,
                    party_ledger=party_ledger,
                    reference_number=str(data.get('reference_number') or '').strip(),
                    narration=data.get('narration', ''),
                    status='DRAFT',
                    total_amount=amount,
                    created_by=request.user,
                )

                if voucher_type == 'RECEIPT':
                    # Receipt: Debit Cash/Bank, Credit Customer
                    LedgerEntry.objects.create(voucher=voucher, company=company, ledger=payment_ledger, debit_amount=amount, credit_amount=Decimal('0.00'), narration=f"Receipt from {party_ledger.name}")
                    LedgerEntry.objects.create(voucher=voucher, company=company, ledger=party_ledger, debit_amount=Decimal('0.00'), credit_amount=amount, narration=f"Receipt via {payment_ledger.name}")
                else:
                    # Payment: Debit Supplier, Credit Cash/Bank
                    LedgerEntry.objects.create(voucher=voucher, company=company, ledger=party_ledger, debit_amount=amount, credit_amount=Decimal('0.00'), narration=f"Payment via {payment_ledger.name}")
                    LedgerEntry.objects.create(voucher=voucher, company=company, ledger=payment_ledger, debit_amount=Decimal('0.00'), credit_amount=amount, narration=f"Payment to {party_ledger.name}")

                # Auto-post voucher atomically (forwarding confirmed authorized duplicate override)
                VoucherService.post_voucher(voucher, force_duplicate=force_duplicate_override)

                if force_duplicate_override and dup_result.get('is_duplicate'):
                    TransactionDeduplicationEngine.log_duplicate_override(
                        company=company,
                        user=request.user,
                        voucher=voucher,
                        matching_info=dup_result.get('matching_voucher'),
                        override_reason=data.get('override_reason') or data.get('duplicate_override_reason'),
                        rule=dup_result.get('rule'),
                    )

                # Auto-allocate against unpaid invoices FIFO or preferred invoice
                allocations = PaymentAllocationService.auto_allocate_voucher(voucher, preferred_invoice_id=invoice_id)

                from apps.common.idempotency import IdempotencyService
                cpr_resp_payload = {
                    "success": True,
                    "message": f"{voucher_type.title()} Voucher posted successfully.",
                    "voucher_number": voucher.voucher_number,
                    "amount": str(amount),
                    "allocations": allocations,
                    "voucher": {
                        "id": str(voucher.id),
                        "voucher_type": voucher.voucher_type,
                        "voucher_number": voucher.voucher_number,
                        "voucher_date": str(voucher.voucher_date),
                        "due_date": str(voucher.due_date) if voucher.due_date else None,
                        "party_ledger_id": str(voucher.party_ledger_id) if voucher.party_ledger_id else None,
                        "party_name": voucher.party_ledger.name if voucher.party_ledger else '',
                        "status": voucher.status,
                        "version": getattr(voucher, 'version', 1) or 1,
                        "total_amount": str(voucher.total_amount or '0.00'),
                        "narration": voucher.narration or '',
                        "server_updated_at": int(voucher.updated_at.timestamp() * 1000) if voucher.updated_at else int(timezone.now().timestamp() * 1000),
                    }
                }
                IdempotencyService.commit_idempotent_operation(request, cpr_resp_payload, status_code=201)

            return Response({
                "success": True,
                "message": f"{voucher_type.title()} Voucher posted successfully.",
                "voucher_number": voucher.voucher_number,
                "amount": str(amount),
                "allocations": allocations,
                "voucher": {
                    "id": str(voucher.id),
                    "voucher_type": voucher.voucher_type,
                    "voucher_number": voucher.voucher_number,
                    "voucher_date": str(voucher.voucher_date),
                    "due_date": str(voucher.due_date) if voucher.due_date else None,
                    "party_ledger_id": str(voucher.party_ledger_id) if voucher.party_ledger_id else None,
                    "party_name": voucher.party_ledger.name if voucher.party_ledger else '',
                    "status": voucher.status,
                    "version": getattr(voucher, 'version', 1) or 1,
                    "total_amount": str(voucher.total_amount or '0.00'),
                    "narration": voucher.narration or '',
                    "server_updated_at": int(voucher.updated_at.timestamp() * 1000) if voucher.updated_at else int(timezone.now().timestamp() * 1000),
                }
            }, status=status.HTTP_201_CREATED)

        except PermissionDenied as pd:
            return Response({"success": False, "error": str(pd)}, status=status.HTTP_403_FORBIDDEN)
        except Exception as e:
            return Response({"success": False, "error": str(e)}, status=status.HTTP_400_BAD_REQUEST)


class ListPaymentReceiptAPIView(APIView):
    permission_classes = [IsAuthenticated, IsCompanyMember]

    def get(self, request, company_id):
        try:
            from apps.accounting.models import Voucher
            company = Company.objects.get(id=company_id, users__user=request.user)
            
            voucher_type = request.query_params.get('type')  # PAYMENT or RECEIPT or None for both
            try:
                limit = min(max(int(request.query_params.get('limit', 50)), 1), 50)
            except (ValueError, TypeError):
                limit = 50

            try:
                offset = max(int(request.query_params.get('offset', 0)), 0)
            except (ValueError, TypeError):
                offset = 0

            qs = Voucher.objects.filter(company=company, voucher_type__in=['PAYMENT', 'RECEIPT']).select_related('party_ledger')
            
            if voucher_type in ('PAYMENT', 'RECEIPT'):
                qs = qs.filter(voucher_type=voucher_type)
            
            fy_id = request.query_params.get('financial_year_id')
            start_date = request.query_params.get('start_date')
            end_date = request.query_params.get('end_date')

            if fy_id:
                from apps.accounting.models import FinancialYear
                from django.db.models import Q
                fy = FinancialYear.objects.filter(id=fy_id, company=company).first()
                if fy:
                    qs = qs.filter(Q(financial_year=fy) | Q(voucher_date__range=[fy.start_date, fy.end_date]))
                else:
                    qs = qs.filter(financial_year_id=fy_id)
            elif start_date and end_date:
                qs = qs.filter(voucher_date__range=[start_date, end_date])
            elif start_date:
                qs = qs.filter(voucher_date__gte=start_date)
            elif end_date:
                qs = qs.filter(voucher_date__lte=end_date)

            total_count = qs.count()

            qs = qs.only(
                'id', 'voucher_number', 'voucher_type', 'voucher_date',
                'status', 'total_amount', 'party_ledger__name', 'narration', 'financial_year_id'
            ).order_by('-voucher_date', '-created_at')

            page_vouchers = list(qs[offset:offset+limit])
            
            data = [
                {
                    "id": str(v.id),
                    "voucher_number": v.voucher_number,
                    "type": v.voucher_type,
                    "date": v.voucher_date.strftime('%Y-%m-%d'),
                    "status": v.status,
                    "total_amount": str(v.total_amount),
                    "version": getattr(v, 'version', 1) or 1,
                    "party_name": v.party_ledger.name if v.party_ledger else "N/A",
                    "narration": v.narration or "",
                    "financial_year_id": str(v.financial_year_id) if v.financial_year_id else None,
                    "financialYearId": str(v.financial_year_id) if v.financial_year_id else None,
                } for v in page_vouchers
            ]
            return Response({
                "success": True,
                "data": data,
                "pagination": {
                    "total_count": total_count,
                    "limit": limit,
                    "offset": offset,
                    "has_more": (offset + limit) < total_count,
                    "page": (offset // limit) + 1,
                    "total_pages": max(1, (total_count + limit - 1) // limit)
                }
            })
        except Exception as e:
            return Response({"success": False, "error": str(e)}, status=status.HTTP_400_BAD_REQUEST)

def compress_and_clean_attachment(b64_str, mime_type="application/pdf"):
    if not b64_str:
        return None, None
    try:
        import io, base64
        from PIL import Image
        from pypdf import PdfReader, PdfWriter

        header = ""
        actual_b64 = b64_str
        if "," in b64_str:
            header, actual_b64 = b64_str.split(",", 1)
            header += ","

        missing_padding = len(actual_b64) % 4
        if missing_padding:
            actual_b64 += "=" * (4 - missing_padding)

        raw = base64.b64decode(actual_b64)
        MAX_BYTES = 2 * 1024 * 1024 # 2MB

        if len(raw) <= MAX_BYTES:
            return b64_str, mime_type

        # Auto-compress PDF
        if "pdf" in mime_type or raw[:4] == b'%PDF':
            reader = PdfReader(io.BytesIO(raw))
            writer = PdfWriter()
            for page in reader.pages:
                page.compress_content_streams()
                writer.add_page(page)
            out_buf = io.BytesIO()
            writer.write(out_buf)
            compressed_bytes = out_buf.getvalue()
            new_b64 = base64.b64encode(compressed_bytes).decode("utf-8")
            return f"data:application/pdf;base64,{new_b64}", "application/pdf"
        else: # Auto-compress Image
            img = Image.open(io.BytesIO(raw))
            if img.mode in ("RGBA", "P"):
                img = img.convert("RGB")
            if max(img.size) > 1800:
                img.thumbnail((1800, 1800), Image.Resampling.LANCZOS)
            out_buf = io.BytesIO()
            img.save(out_buf, format="JPEG", quality=75, optimize=True)
            compressed_bytes = out_buf.getvalue()
            new_b64 = base64.b64encode(compressed_bytes).decode("utf-8")
            return f"data:image/jpeg;base64,{new_b64}", "image/jpeg"
    except Exception as err:
        print(f"Attachment compression error: {err}")
        return b64_str, mime_type

class UniversalVoucherAPIView(APIView):
    def get_permissions(self):
        if self.request.method in ['GET', 'HEAD', 'OPTIONS']:
            return [IsAuthenticated(), IsCompanyMember()]
        return [IsAuthenticated(), CanPostVoucher()]

    @staticmethod
    def _post_and_audit_voucher(request, company, voucher, allow_dup_override, parse_bool, data, items_data=None):
        from apps.accounting.services.deduplication_engine import TransactionDeduplicationEngine
        from apps.accounting.services.voucher_service import VoucherService

        should_post = parse_bool(data['post_immediately']) if 'post_immediately' in data else True
        dup_result = {"is_duplicate": False}
        if voucher.voucher_type in ('SALES', 'PURCHASE', 'PAYMENT', 'RECEIPT'):
            dup_result = TransactionDeduplicationEngine.check_duplicate_candidate(
                company=company,
                voucher_type=voucher.voucher_type,
                party_ledger=voucher.party_ledger,
                total_amount=voucher.total_amount,
                voucher_date=voucher.voucher_date,
                exclude_voucher_id=voucher.id,
                lookback_minutes=15,
                items_data=items_data,
                reference_number=voucher.reference_number,
                voucher_number=voucher.voucher_number,
                external_invoice_number=voucher.external_invoice_number,
            )
            if dup_result.get('is_duplicate') and dup_result.get('rule') == 'RAPID_DOUBLE_SUBMISSION' and not allow_dup_override:
                raise _DuplicateConflictException(dup_result)

        if should_post:
            voucher = VoucherService.post_voucher(voucher, force_duplicate=allow_dup_override)
            if allow_dup_override and dup_result.get('is_duplicate'):
                TransactionDeduplicationEngine.log_duplicate_override(
                    company=company,
                    user=request.user,
                    voucher=voucher,
                    matching_info=dup_result.get('matching_voucher'),
                    override_reason=data.get('override_reason') or data.get('duplicate_override_reason'),
                    rule=dup_result.get('rule'),
                )
        return voucher

    def get(self, request, company_id=None):
        try:
            from apps.accounting.models import Voucher
            from django.db.models import Case, When, Value, BooleanField
            if not company_id:
                company = Company.objects.filter(users__user=request.user).first()
            else:
                company = Company.objects.get(id=company_id, users__user=request.user)

            if not company:
                return Response({"success": False, "error": "Company not found"}, status=404)

            v_type = request.query_params.get('type')
            try:
                limit = min(max(int(request.query_params.get('limit', 50)), 1), 500)
            except (ValueError, TypeError):
                limit = 50

            try:
                offset = max(int(request.query_params.get('offset', 0)), 0)
            except (ValueError, TypeError):
                offset = 0

            qs = Voucher.objects.filter(company=company).select_related('party_ledger')
            if v_type:
                if ',' in v_type:
                    types = [t.strip().upper() for t in v_type.split(',') if t.strip()]
                    qs = qs.filter(voucher_type__in=types)
                else:
                    qs = qs.filter(voucher_type=v_type.upper())

            status_param = request.query_params.get('status')
            if status_param:
                if status_param.upper() == 'ACTIVE':
                    qs = qs.exclude(status__in=['CANCELLED', 'REVERSED', 'SUPERSEDED'])
                elif status_param.upper() != 'ALL':
                    qs = qs.filter(status=status_param.upper())
            else:
                qs = qs.exclude(status__in=['CANCELLED', 'REVERSED', 'SUPERSEDED'])

            fy_id = request.query_params.get('financial_year_id') or request.headers.get('X-Financial-Year-ID')
            start_date = request.query_params.get('start_date')
            end_date = request.query_params.get('end_date')

            if start_date and end_date:
                qs = qs.filter(voucher_date__range=[start_date, end_date])
            elif start_date:
                qs = qs.filter(voucher_date__gte=start_date)
            elif end_date:
                qs = qs.filter(voucher_date__lte=end_date)
            elif fy_id:
                from apps.accounting.models import FinancialYear
                from django.db.models import Q
                fy = FinancialYear.objects.filter(id=fy_id, company=company).first()
                if fy:
                    qs = qs.filter(Q(financial_year=fy) | Q(voucher_date__range=[fy.start_date, fy.end_date]))
                else:
                    qs = qs.filter(financial_year_id=fy_id)

            total_count = qs.count()

            qs = qs.annotate(
                has_attachment_flag=Case(
                    When(attachment_mime__gt='', then=Value(True)),
                    default=Value(False),
                    output_field=BooleanField()
                )
            ).only(
                'id', 'voucher_number', 'reference_number', 'voucher_type',
                'voucher_date', 'status', 'total_amount', 'party_ledger__name',
                'narration', 'attachment_mime', 'financial_year_id'
            ).order_by('-voucher_date', '-created_at')

            page_vouchers = list(qs[offset:offset+limit])

            from apps.accounting.models import PaymentAllocation
            from django.db.models import Sum
            page_v_ids = [v.id for v in page_vouchers]
            alloc_by_inv = {row['invoice_voucher_id']: row['paid'] for row in PaymentAllocation.objects.filter(invoice_voucher_id__in=page_v_ids).values('invoice_voucher_id').annotate(paid=Sum('allocated_amount'))}
            alloc_by_pmt = {row['payment_voucher_id']: row['allocated'] for row in PaymentAllocation.objects.filter(payment_voucher_id__in=page_v_ids).values('payment_voucher_id').annotate(allocated=Sum('allocated_amount'))}

            from apps.accounting.models import LedgerEntry
            ro_entries = {}
            for e in LedgerEntry.objects.filter(voucher_id__in=page_v_ids, ledger__name__iexact='round off'):
                ro_entries[e.voucher_id] = float(e.debit_amount - e.credit_amount)

            from apps.accounting.services.allocation_service import PaymentAllocationService
            data = []
            for v in page_vouchers:
                if v.voucher_type in ['SALES', 'PURCHASE']:
                    p_status, paid_amt = PaymentAllocationService.get_voucher_payment_status(v, alloc_by_inv)
                elif v.voucher_type in ['PAYMENT', 'RECEIPT']:
                    p_status, paid_amt = PaymentAllocationService.get_voucher_payment_status(v, alloc_by_pmt)
                else:
                    p_status = 'N/A'
                    paid_amt = 0.0

                v_num = v.reference_number if (v.voucher_type == 'PURCHASE' and v.reference_number and not v.voucher_number.startswith('G/')) else v.voucher_number
                p_name = v.party_ledger.name if v.party_ledger else (v.buyer_name or "General Entry")
                d_str = v.voucher_date.strftime('%Y-%m-%d')
                ro_val = ro_entries.get(v.id, 0.0)
                data.append({
                    "id": str(v.id),
                    "voucher_number": v_num,
                    "voucherNumber": v_num,
                    "reference_number": v.reference_number or "",
                    "referenceNumber": v.reference_number or "",
                    "type": v.voucher_type,
                    "voucher_type": v.voucher_type,
                    "voucherType": v.voucher_type,
                    "date": d_str,
                    "voucher_date": d_str,
                    "voucherDate": d_str,
                    "status": v.status,
                    "total_amount": str(v.total_amount),
                    "totalAmount": float(v.total_amount or 0),
                    "round_off": ro_val,
                    "roundOff": ro_val,
                    "paid_amount": paid_amt,
                    "payment_status": p_status,
                    "party_name": p_name,
                    "partyName": p_name,
                    "narration": v.narration or "",
                    "has_attachment": bool(v.has_attachment_flag),
                    "attachment_mime": v.attachment_mime or "",
                    "financial_year_id": str(v.financial_year_id) if v.financial_year_id else None,
                    "financialYearId": str(v.financial_year_id) if v.financial_year_id else None,
                })
            return Response({
                "success": True,
                "data": data,
                "pagination": {
                    "total_count": total_count,
                    "limit": limit,
                    "offset": offset,
                    "has_more": (offset + limit) < total_count,
                    "page": (offset // limit) + 1,
                    "total_pages": max(1, (total_count + limit - 1) // limit)
                }
            })
        except Exception as e:
            return Response({"success": False, "error": str(e)}, status=status.HTTP_400_BAD_REQUEST)

    def post(self, request):
        """
        Universal Voucher Creation Engine.
        Supports:
        1. Structured items provided (SALES or PURCHASE vouchers with auto-GST calculation & stock update)
        2. Generic double-entry ledger rows (entries / ledger_entries from Journal, Contra, Payment, Receipt, etc.)
        """
        data = request.data
        try:
            from apps.accounting.models import Voucher, LedgerEntry
            from apps.ledgers.models import Ledger, LedgerGroup
            from apps.accounting.services.sequence_service import InvoiceSequenceService
            from decimal import Decimal
            from django.utils import timezone
            import datetime

            company_id = data.get('company_id')
            if not company_id:
                company = Company.objects.filter(users__user=request.user).first()
            else:
                company = Company.objects.get(id=company_id, users__user=request.user)

            if not company:
                return Response({"success": False, "error": "Company not found"}, status=status.HTTP_400_BAD_REQUEST)

            voucher_type = str(data.get('voucher_type', data.get('type', 'JOURNAL'))).upper()
            voucher_date = data.get('voucher_date', data.get('date', timezone.now().date()))
            narration = data.get('narration', '')
            manual_vnum = data.get('voucher_number')

            if voucher_type in ['JOURNAL', 'CONTRA', 'CREDIT_NOTE', 'DEBIT_NOTE']:
                if not user_has_company_roles(request.user, company, ['ADMIN', 'OWNER', 'CA']):
                    return Response({
                        "success": False,
                        "error": f"Permission denied: Only Owner, Admin, or CA can create {voucher_type} entries."
                    }, status=status.HTTP_403_FORBIDDEN)

            from apps.accounting.services.deduplication_engine import TransactionDeduplicationEngine
            parse_bool = TransactionDeduplicationEngine.parse_bool_flag
            allow_dup_override = TransactionDeduplicationEngine.authorize_and_resolve_duplicate_override(request, company, data)

            with transaction.atomic():
                # Case 1: Structured Items provided (Sales or Purchase)
                if 'items' in data and len(data['items']) > 0:
                    party_ledger_id = data.get('party_ledger_id')
                    party_ledger = Ledger.objects.get(id=party_ledger_id, company=company) if party_ledger_id else None

                    if voucher_type == 'SALES':
                        # Resolve sales ledger
                        sales_ledger = None
                        sales_ledger_id = data.get('sales_ledger_id')
                        if sales_ledger_id and str(sales_ledger_id).strip():
                            try:
                                sales_ledger = Ledger.objects.filter(id=sales_ledger_id, company=company).first()
                            except Exception:
                                sales_ledger = None
                        if not sales_ledger:
                            sales_ledger = Ledger.objects.filter(company=company, ledger_type='SALES').first() or \
                                           Ledger.objects.filter(company=company, name__icontains='Sales').first()
                            if not sales_ledger:
                                income_grp, _ = LedgerGroup.objects.get_or_create(company=company, name='Sales Accounts', defaults={'nature': 'INCOME'})
                                sales_ledger, _ = Ledger.objects.get_or_create(company=company, name='Sales Account', defaults={'group': income_grp, 'ledger_type': 'SALES'})

                        cgst_ledger = None
                        cgst_id = data.get('cgst_ledger_id')
                        if cgst_id and str(cgst_id).strip():
                            try:
                                cgst_ledger = Ledger.objects.filter(id=cgst_id, company=company).first()
                            except Exception:
                                cgst_ledger = None
                        if not cgst_ledger or 'input' in cgst_ledger.name.lower():
                            cgst_ledger = SalesInvoiceService._get_or_create_output_tax_ledger(company, 'CGST')

                        sgst_ledger = None
                        sgst_id = data.get('sgst_ledger_id')
                        if sgst_id and str(sgst_id).strip():
                            try:
                                sgst_ledger = Ledger.objects.filter(id=sgst_id, company=company).first()
                            except Exception:
                                sgst_ledger = None
                        if not sgst_ledger or 'input' in sgst_ledger.name.lower():
                            sgst_ledger = SalesInvoiceService._get_or_create_output_tax_ledger(company, 'SGST')

                        igst_ledger = None
                        igst_id = data.get('igst_ledger_id')
                        if igst_id and str(igst_id).strip():
                            try:
                                igst_ledger = Ledger.objects.filter(id=igst_id, company=company).first()
                            except Exception:
                                igst_ledger = None
                        if not igst_ledger or 'input' in igst_ledger.name.lower():
                            igst_ledger = SalesInvoiceService._get_or_create_output_tax_ledger(company, 'IGST')

                        voucher = SalesInvoiceService.generate_sales_invoice(
                            company=company,
                            user=request.user,
                            party_ledger=party_ledger,
                            items_data=data['items'],
                            sales_ledger=sales_ledger,
                            cgst_ledger=cgst_ledger,
                            sgst_ledger=sgst_ledger,
                            igst_ledger=igst_ledger,
                            manual_voucher_number=manual_vnum,
                            manual_voucher_date=voucher_date,
                            buyer_name=data.get('buyer_name'),
                            buyer_address=data.get('buyer_address'),
                            buyer_gstin=data.get('buyer_gstin'),
                            buyer_state_code=data.get('buyer_state_code'),
                            buyer_phone=data.get('buyer_phone'),
                            cartage_amount=Decimal(str(data.get('cartage_amount', 0) or 0)),
                            cartage_ledger=Ledger.objects.filter(id=data.get('cartage_ledger_id'), company=company).first() if data.get('cartage_ledger_id') else None,
                            reference_number=data.get('reference_number')
                        )
                    elif voucher_type == 'PURCHASE':
                        purchase_ledger = None
                        purchase_id = data.get('purchase_ledger_id')
                        if purchase_id and str(purchase_id).strip():
                            try:
                                purchase_ledger = Ledger.objects.filter(id=purchase_id, company=company).first()
                            except Exception:
                                purchase_ledger = None
                        if not purchase_ledger:
                            purchase_ledger = Ledger.objects.filter(company=company, ledger_type='PURCHASE').first() or \
                                              Ledger.objects.filter(company=company, name__icontains='Purchase').first()
                            if not purchase_ledger:
                                exp_grp, _ = LedgerGroup.objects.get_or_create(company=company, name='Purchase Accounts', defaults={'nature': 'EXPENSE'})
                                purchase_ledger, _ = Ledger.objects.get_or_create(company=company, name='Purchase Account', defaults={'group': exp_grp, 'ledger_type': 'PURCHASE'})

                        input_cgst = None
                        input_cgst_id = data.get('input_cgst_ledger_id') or data.get('cgst_ledger_id')
                        if input_cgst_id and str(input_cgst_id).strip():
                            try:
                                input_cgst = Ledger.objects.filter(id=input_cgst_id, company=company).first()
                            except Exception:
                                input_cgst = None
                        if not input_cgst or 'output' in input_cgst.name.lower():
                            input_cgst = PurchaseInvoiceService._get_or_create_input_tax_ledger(company, 'CGST')

                        input_sgst = None
                        input_sgst_id = data.get('input_sgst_ledger_id') or data.get('sgst_ledger_id')
                        if input_sgst_id and str(input_sgst_id).strip():
                            try:
                                input_sgst = Ledger.objects.filter(id=input_sgst_id, company=company).first()
                            except Exception:
                                input_sgst = None
                        if not input_sgst or 'output' in input_sgst.name.lower():
                            input_sgst = PurchaseInvoiceService._get_or_create_input_tax_ledger(company, 'SGST')

                        input_igst = None
                        input_igst_id = data.get('input_igst_ledger_id') or data.get('igst_ledger_id')
                        if input_igst_id and str(input_igst_id).strip():
                            try:
                                input_igst = Ledger.objects.filter(id=input_igst_id, company=company).first()
                            except Exception:
                                input_igst = None
                        if not input_igst or 'output' in input_igst.name.lower():
                            input_igst = PurchaseInvoiceService._get_or_create_input_tax_ledger(company, 'IGST')

                        voucher = PurchaseInvoiceService.generate_purchase_invoice(
                            company=company,
                            user=request.user,
                            party_ledger=party_ledger,
                            items_data=data['items'],
                            purchase_ledger=purchase_ledger,
                            input_cgst_ledger=input_cgst,
                            input_sgst_ledger=input_sgst,
                            input_igst_ledger=input_igst,
                            supplier_invoice_number=data.get('supplier_invoice_number') or manual_vnum or data.get('external_invoice_number') or data.get('invoice_number'),
                            voucher_date=voucher_date,
                            cartage_amount=Decimal(str(data.get('cartage_amount', 0) or 0)),
                            cartage_ledger=Ledger.objects.filter(id=data.get('cartage_ledger_id'), company=company).first() if data.get('cartage_ledger_id') else None,
                            round_off=data.get('round_off')
                        )
                    elif voucher_type == 'CREDIT_NOTE':
                        from apps.accounting.services.credit_debit_note_service import CreditDebitNoteService
                        orig_inv = None
                        if data.get('original_invoice_id'):
                            orig_inv = Voucher.objects.filter(id=data.get('original_invoice_id'), company=company).first()
                        voucher = CreditDebitNoteService.generate_credit_note(
                            company=company,
                            user=request.user,
                            party_ledger=party_ledger,
                            items_data=data['items'],
                            reason=data.get('reason', 'Sales Return'),
                            original_invoice_number=data.get('reference_number') or data.get('original_invoice_number'),
                            voucher_date=voucher_date,
                            narration=narration,
                            original_invoice=orig_inv
                        )
                    elif voucher_type == 'DEBIT_NOTE':
                        from apps.accounting.services.credit_debit_note_service import CreditDebitNoteService
                        orig_inv = None
                        if data.get('original_invoice_id'):
                            orig_inv = Voucher.objects.filter(id=data.get('original_invoice_id'), company=company).first()
                        voucher = CreditDebitNoteService.generate_debit_note(
                            company=company,
                            user=request.user,
                            party_ledger=party_ledger,
                            items_data=data['items'],
                            reason=data.get('reason', 'Purchase Return'),
                            original_invoice_number=data.get('reference_number') or data.get('original_invoice_number'),
                            voucher_date=voucher_date,
                            narration=narration,
                            original_invoice=orig_inv
                        )

                    # Save attachment if provided (auto-compressed under 2MB)
                    att_data = data.get('attachment_data') or data.get('file_base64')
                    att_mime = data.get('attachment_mime') or data.get('mime_type', 'application/pdf')
                    if att_data:
                        compressed_data, final_mime = compress_and_clean_attachment(att_data, att_mime)
                        voucher.attachment_data = compressed_data
                        voucher.attachment_mime = final_mime
                        voucher.save(update_fields=['attachment_data', 'attachment_mime'])

                    if narration:
                        voucher.narration = narration
                        voucher.save(update_fields=['narration'])

                    voucher_items = list(voucher.items.select_related('product').all()) if voucher.voucher_type in ('SALES', 'PURCHASE') else None
                    voucher = UniversalVoucherAPIView._post_and_audit_voucher(
                        request, company, voucher, allow_dup_override, parse_bool, data, items_data=voucher_items
                    )

                    from apps.common.idempotency import IdempotencyService
                    resp_dict = {
                        "success": True,
                        "message": f"{voucher_type.title()} voucher created and posted successfully.",
                        "id": str(voucher.id),
                        "voucher_id": str(voucher.id),
                        "voucher_number": voucher.voucher_number,
                        "total_amount": str(voucher.total_amount),
                        "has_attachment": bool(voucher.attachment_mime),
                        "voucher": {
                            "id": str(voucher.id),
                            "voucher_type": voucher.voucher_type,
                            "voucher_number": voucher.voucher_number,
                            "voucher_date": str(voucher.voucher_date),
                            "due_date": str(voucher.due_date) if voucher.due_date else None,
                            "party_ledger_id": str(voucher.party_ledger_id) if voucher.party_ledger_id else None,
                            "party_name": voucher.party_ledger.name if voucher.party_ledger else '',
                            "status": voucher.status,
                            "version": getattr(voucher, 'version', 1) or 1,
                            "total_amount": str(voucher.total_amount or '0.00'),
                            "narration": voucher.narration or '',
                            "server_updated_at": int(voucher.updated_at.timestamp() * 1000) if voucher.updated_at else int(timezone.now().timestamp() * 1000),
                        }
                    }
                    IdempotencyService.commit_idempotent_operation(request, resp_dict, status_code=201)
                    return Response(resp_dict, status=status.HTTP_201_CREATED)

                # Case 2: Generic Double-Entry Rows (e.g. from AG Grid / Journal / Contra)
                entries_data = data.get('entries', data.get('ledger_entries', []))
                if not entries_data:
                    return Response({"success": False, "error": "Either 'items' or 'entries' must be provided."}, status=status.HTTP_400_BAD_REQUEST)

                v_date = voucher_date if voucher_date else timezone.now().date()
                if isinstance(v_date, str):
                    v_date = datetime.date.fromisoformat(v_date)

                if voucher_type == 'PURCHASE':
                    supp_num = data.get('supplier_invoice_number') or manual_vnum or data.get('external_invoice_number') or data.get('invoice_number')
                    if supp_num and str(supp_num).strip():
                        v_num = str(supp_num).strip()
                        fy = InvoiceSequenceService.get_or_create_active_fy(company, v_date)
                    else:
                        v_num, fy = InvoiceSequenceService.get_next_number(company, voucher_type, v_date)
                else:
                    v_num, fy = InvoiceSequenceService.get_next_number(company, voucher_type, v_date)
                    if manual_vnum and str(manual_vnum).strip():
                        v_num = str(manual_vnum).strip()

                party_ledger = None
                party_ledger_id = data.get('party_ledger_id')
                if party_ledger_id:
                    party_ledger = Ledger.objects.filter(id=party_ledger_id, company=company).first()

                voucher = Voucher.objects.create(
                    company=company,
                    financial_year=fy,
                    voucher_type=voucher_type,
                    voucher_number=v_num,
                    external_invoice_number=v_num if voucher_type == 'PURCHASE' else None,
                    reference_number=v_num if voucher_type == 'PURCHASE' else (data.get('reference_number') or None),
                    voucher_date=v_date,
                    party_ledger=party_ledger,
                    narration=narration,
                    status='DRAFT',
                    created_by=request.user
                )

                total_dr = Decimal('0.00')
                total_cr = Decimal('0.00')

                for entry in entries_data:
                    ledger_id = entry.get('ledger_id') or entry.get('ledger')
                    ledger = Ledger.objects.get(id=ledger_id, company=company)
                    dr = Decimal(str(entry.get('debit_amount', 0) or 0))
                    cr = Decimal(str(entry.get('credit_amount', 0) or 0))

                    if dr > 0 and cr > 0:
                        raise ValidationError(f"Ledger {ledger.name} cannot have both Debit and Credit amounts.")

                    total_dr += dr
                    total_cr += cr

                    LedgerEntry.objects.create(
                        voucher=voucher,
                        ledger=ledger,
                        debit_amount=dr,
                        credit_amount=cr,
                        narration=entry.get('narration', '')
                    )

                if total_dr != total_cr:
                    raise ValidationError(f"Double-entry mismatch! Total Debit ({total_dr}) must equal Total Credit ({total_cr}).")
                if total_dr == 0:
                    raise ValidationError("Total voucher amount cannot be 0.00.")

                voucher.total_amount = total_dr

                att_data = data.get('attachment_data') or data.get('file_base64')
                att_mime = data.get('attachment_mime') or data.get('mime_type', 'application/pdf')
                if att_data:
                    compressed_data, final_mime = compress_and_clean_attachment(att_data, att_mime)
                    voucher.attachment_data = compressed_data
                    voucher.attachment_mime = final_mime

                voucher.save()

                voucher = UniversalVoucherAPIView._post_and_audit_voucher(
                    request, company, voucher, allow_dup_override, parse_bool, data, items_data=None
                )

                from apps.common.idempotency import IdempotencyService
                case2_resp = {
                    "success": True,
                    "message": "Voucher created and posted successfully.",
                    "id": str(voucher.id),
                    "voucher_id": str(voucher.id),
                    "voucher_number": voucher.voucher_number,
                    "total_amount": str(voucher.total_amount),
                    "voucher": {
                        "id": str(voucher.id),
                        "voucher_type": voucher.voucher_type,
                        "voucher_number": voucher.voucher_number,
                        "voucher_date": str(voucher.voucher_date),
                        "due_date": str(voucher.due_date) if voucher.due_date else None,
                        "status": voucher.status,
                        "version": getattr(voucher, 'version', 1) or 1,
                        "total_amount": str(voucher.total_amount or '0.00'),
                        "party_name": voucher.party_ledger.name if voucher.party_ledger else '',
                        "narration": voucher.narration or '',
                        "server_updated_at": int(voucher.updated_at.timestamp() * 1000) if voucher.updated_at else int(timezone.now().timestamp() * 1000),
                    }
                }
                IdempotencyService.commit_idempotent_operation(request, case2_resp, status_code=201)
                return Response(case2_resp, status=status.HTTP_201_CREATED)

        except PermissionDenied as pd:
            return Response({"success": False, "error": str(pd)}, status=status.HTTP_403_FORBIDDEN)
        except _DuplicateConflictException as dc:
            dr = dc.dup_result
            return Response({
                "success": False,
                "is_duplicate": True,
                "requires_confirmation": True,
                "error": dr.get("reason"),
                "rule": dr.get("rule"),
                "matching_voucher": dr.get("matching_voucher"),
            }, status=status.HTTP_409_CONFLICT)
        except Exception as e:
            return Response({"success": False, "error": str(e)}, status=status.HTTP_400_BAD_REQUEST)



class SyncTaxLedgersAPIView(APIView):
    permission_classes = [IsAuthenticated, CanManageLedgers]

    def post(self, request, company_id=None):
        try:
            from apps.companies.models import Company
            from apps.accounting.services.sales_service import SalesInvoiceService
            if company_id:
                company = Company.objects.get(id=company_id, users__user=request.user)
                if not user_has_company_roles(request.user, company, ['ADMIN', 'OWNER', 'CA']):
                    return Response({"success": False, "error": "Permission denied"}, status=status.HTTP_403_FORBIDDEN)
                SalesInvoiceService.reassign_misallocated_tax_entries(company)
            else:
                user_companies = Company.objects.filter(users__user=request.user)
                for comp in user_companies:
                    if user_has_company_roles(request.user, comp, ['ADMIN', 'OWNER', 'CA']):
                        SalesInvoiceService.reassign_misallocated_tax_entries(comp)
            return Response({"success": True, "message": "All Input and Output tax ledgers successfully synchronized."})
        except Exception as e:
            return Response({"success": False, "error": str(e)}, status=status.HTTP_400_BAD_REQUEST)


class PartyRatesAPIView(APIView):
    permission_classes = [IsAuthenticated, IsCompanyMember]

    def get(self, request, company_id=None):
        """
        Returns the most recent invoiced rates for products sold to (or bought from) a specific party ledger.
        Query params:
          - party_id: UUID of party ledger (required)
          - company_id: UUID of company (optional if in path or user has active company)
          - type: 'SALES' (default) or 'PURCHASE'
        """
        party_id = request.query_params.get('party_id')
        cid = company_id or request.query_params.get('company_id')
        v_type = request.query_params.get('type', 'SALES').upper()

        if not party_id:
            return Response({"success": False, "error": "party_id query parameter is required."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            from apps.accounting.models import VoucherItem, Voucher
            from apps.ledgers.models import Ledger
            from apps.companies.models import Company

            if cid:
                company = Company.objects.get(id=cid, users__user=request.user)
            else:
                company = Company.objects.filter(users__user=request.user).first()

            if not company:
                return Response({"success": False, "error": "Company not found."}, status=status.HTTP_400_BAD_REQUEST)

            party_ledger = Ledger.objects.filter(id=party_id, company=company).first()
            if not party_ledger:
                return Response({"success": False, "error": "Party ledger not found."}, status=status.HTTP_404_NOT_FOUND)

            # Query historical voucher items for this party ordered by date desc
            items = list(VoucherItem.objects.filter(
                voucher__company=company,
                voucher__party_ledger=party_ledger,
                voucher__voucher_type=v_type,
                voucher__status__in=['POSTED', 'VALIDATING', 'DRAFT']
            ).select_related('product', 'voucher').order_by('-voucher__voucher_date', '-voucher__created_at')[:200])

            # Batch fetch recent purchase costs for products in these items
            product_ids = list({vi.product_id for vi in items if vi.product_id})
            purchase_cost_map = {}
            if product_ids:
                recent_purchases = VoucherItem.objects.filter(
                    voucher__company=company,
                    product_id__in=product_ids,
                    voucher__voucher_type='PURCHASE',
                    voucher__status__in=['POSTED', 'VALIDATING']
                ).order_by('product_id', '-voucher__voucher_date', '-voucher__created_at')
                for pi in recent_purchases:
                    pid_str = str(pi.product_id)
                    if pid_str not in purchase_cost_map and pi.rate:
                        purchase_cost_map[pid_str] = float(pi.rate)

            rates_map = {}
            for vi in items:
                if not vi.product:
                    continue
                pid = str(vi.product_id)
                pname = vi.product.name.strip().lower()
                pbrand = (vi.product.brand or '').strip().lower()
                key_brand = f"{pname}|{pbrand}"

                # Latest purchase cost from purchase invoices or product master purchase price
                purchase_cost = purchase_cost_map.get(pid, float(vi.product.purchase_price or 0))
                rate_val = float(vi.rate)
                margin_percent = round(((rate_val - purchase_cost) / rate_val) * 100, 1) if rate_val > 0 and purchase_cost > 0 else 0.0

                # First seen is the latest due to descending ordering
                if pid not in rates_map:
                    entry = {
                        "product_id": pid,
                        "product_name": vi.product.name,
                        "brand": vi.product.brand or "",
                        "rate": rate_val,
                        "discount_percent": float(vi.discount_percent),
                        "voucher_number": vi.voucher.voucher_number,
                        "voucher_date": vi.voucher.voucher_date.strftime('%Y-%m-%d') if vi.voucher.voucher_date else "",
                        "mrp": float(vi.product.selling_price or 0),
                        "purchase_cost": purchase_cost,
                        "margin_percent": margin_percent,
                    }
                    rates_map[pid] = entry
                    if key_brand not in rates_map:
                        rates_map[key_brand] = entry
                    if pbrand:
                        pname_alpha = pname.replace(' ', '').replace('-', '').replace('_', '')
                        pbrand_alpha = pbrand.replace(' ', '').replace('-', '').replace('_', '')
                        key_brand_alpha = f"{pname_alpha}|{pbrand_alpha}"
                        if key_brand_alpha not in rates_map:
                            rates_map[key_brand_alpha] = entry
                    if pname not in rates_map:
                        rates_map[pname] = entry

            return Response({"success": True, "data": rates_map})
        except Exception as e:
            return Response({"success": False, "error": str(e)}, status=status.HTTP_400_BAD_REQUEST)


class RebuildBalancesAPIView(APIView):
    permission_classes = [IsAuthenticated, CanManageLedgers]

    def post(self, request, company_id=None):
        try:
            from apps.companies.models import Company
            from apps.accounting.services.balance_rebuild import BalanceRebuildService
            if company_id:
                company = Company.objects.get(id=company_id, users__user=request.user)
            else:
                company = Company.objects.filter(users__user=request.user).first()
            if not company:
                return Response({"success": False, "error": "Company not found."}, status=status.HTTP_404_NOT_FOUND)

            if not user_has_company_roles(request.user, company, ['ADMIN', 'OWNER', 'CA']):
                return Response({"success": False, "error": "Permission denied"}, status=status.HTTP_403_FORBIDDEN)

            is_async = (request.data.get('async') is True or request.query_params.get('async', '').lower() == 'true')
            if is_async:
                from apps.accounting.tasks import rebuild_company_balances_task
                task = rebuild_company_balances_task.delay(str(company.id), str(request.user.id))
                return Response({
                    "success": True,
                    "async": True,
                    "task_id": task.id,
                    "message": "Bulk balance rebuild task dispatched to background worker."
                }, status=status.HTTP_202_ACCEPTED)

            res = BalanceRebuildService.rebuild_company_ledger_balances(company)
            return Response({
                "success": True,
                "message": f"Successfully recalculated {res['rebuilt_ledgers_count']} ledger balances.",
                "data": res
            })
        except Exception as e:
            return Response({"success": False, "error": str(e)}, status=status.HTTP_400_BAD_REQUEST)


class AgingReportAPIView(APIView):
    """
    GET /api/v1/accounting/reports/aging/<uuid:company_id>/
    Computes real-time aging analysis for debtors (receivables) or creditors (payables).
    """
    permission_classes = [IsAuthenticated, IsCompanyMember]

    def get(self, request, company_id=None):
        try:
            import datetime
            from apps.accounting.services.allocation_service import PaymentAllocationService
            from apps.accounts.permissions import get_authorized_company

            company = get_authorized_company(request, company_id)

            party_type = request.query_params.get('type', 'CUSTOMER').upper()

            from apps.accounting.models import FinancialYear
            fy_id = request.query_params.get('financial_year_id') or request.headers.get('X-Financial-Year-ID')
            as_of_str = request.query_params.get('as_of_date')
            start_str = request.query_params.get('start_date')
            end_str = request.query_params.get('end_date')

            as_of_date = None
            start_date = None
            end_date = None

            if fy_id:
                fy = FinancialYear.objects.filter(id=fy_id, company=company).first()
                if fy:
                    end_date = fy.end_date
                    if not as_of_str:
                        # For active/future FY, default aging to today; for past closed FY, age as of FY end date
                        today = datetime.date.today()
                        as_of_date = min(today, fy.end_date)

            if as_of_str:
                try:
                    as_of_date = datetime.datetime.strptime(as_of_str.strip(), '%Y-%m-%d').date()
                except (ValueError, TypeError):
                    pass
            if start_str:
                try:
                    start_date = datetime.datetime.strptime(start_str.strip(), '%Y-%m-%d').date()
                except (ValueError, TypeError):
                    pass
            if end_str:
                try:
                    end_date = datetime.datetime.strptime(end_str.strip(), '%Y-%m-%d').date()
                except (ValueError, TypeError):
                    pass

            data = PaymentAllocationService.get_aging_analysis(
                company, party_type, as_of_date=as_of_date, start_date=start_date, end_date=end_date
            )
            return Response({"success": True, "data": data})
        except Exception as e:
            return Response({"success": False, "error": str(e)}, status=status.HTTP_400_BAD_REQUEST)


class AutoFIFOReconciliationAPIView(APIView):
    """
    POST /api/v1/accounting/allocation/auto-fifo/<uuid:company_id>/
    One-click reconciliation of unallocated payments/receipts against open invoices via FIFO.
    """
    permission_classes = [IsAuthenticated, CanPostVoucher]

    def post(self, request, company_id=None):
        try:
            from apps.accounting.services.allocation_service import PaymentAllocationService
            from apps.accounts.permissions import get_authorized_company

            company = get_authorized_company(request, company_id)

            party_id = request.data.get('party_id')
            party_ledger = Ledger.objects.filter(id=party_id, company=company).first() if party_id else None

            res = PaymentAllocationService.auto_reconcile_all_unallocated(company, party_ledger)
            return Response(res)
        except Exception as e:
            return Response({"success": False, "error": str(e)}, status=status.HTTP_400_BAD_REQUEST)


class VoucherAuditHistoryAPIView(APIView):
    """
    GET /api/v1/accounting/vouchers/<uuid:voucher_id>/history/
    Retrieves MCA-compliant immutable audit version log for a voucher.
    Returns previous snapshots (v1, v2...) with timestamps, user, reasons, and diffs.
    """
    permission_classes = [IsAuthenticated, IsCompanyMember]

    def get(self, request, voucher_id):
        try:
            from apps.accounting.models import Voucher
            from apps.accounts.permissions import get_authorized_company
            voucher = Voucher.objects.select_related('company', 'created_by', 'corrected_by', 'party_ledger').defer(
                'attachment_data', 'attachment_mime', 'company__signature_data'
            ).get(id=voucher_id)
            get_authorized_company(request, company_id=voucher.company_id)
            # Find the root voucher in the revision chain
            root_v = voucher
            while root_v.revision_of:
                root_v = root_v.revision_of

            def get_uname(usr):
                if not usr:
                    return "System"
                full = f"{getattr(usr, 'first_name', '')} {getattr(usr, 'last_name', '')}".strip()
                return full or getattr(usr, 'email', 'User')

            # Collect all revisions starting from root
            revisions = []
            curr = root_v
            while curr:
                rev_data = {
                    "id": str(curr.id),
                    "version": curr.revision_number or 1,
                    "status": curr.status,
                    "voucher_number": curr.voucher_number,
                    "date": curr.voucher_date.strftime('%Y-%m-%d') if curr.voucher_date else "",
                    "party_name": curr.party_ledger.name if curr.party_ledger else (curr.buyer_name or "Counter"),
                    "total_amount": float(curr.total_amount or 0),
                    "user_name": get_uname(curr.created_by),
                    "timestamp": curr.created_at.strftime('%Y-%m-%d %H:%M:%S') if curr.created_at else "",
                    "correction_reason": curr.correction_reason or "",
                    "correction_type": curr.correction_type or ("CREATION" if curr == root_v else "MODIFICATION"),
                    "corrected_by": get_uname(curr.corrected_by) if curr.corrected_by else None,
                    "corrected_at": curr.corrected_at.strftime('%Y-%m-%d %H:%M:%S') if curr.corrected_at else None,
                    "items_count": curr.items.count(),
                }
                revisions.append(rev_data)
                curr = curr.superseded_by

            if not revisions:
                revisions = [{
                    "id": str(voucher.id),
                    "version": 1,
                    "status": voucher.status,
                    "voucher_number": voucher.voucher_number,
                    "date": voucher.voucher_date.strftime('%Y-%m-%d') if voucher.voucher_date else "",
                    "party_name": voucher.party_ledger.name if voucher.party_ledger else (voucher.buyer_name or "Counter"),
                    "total_amount": float(voucher.total_amount or 0),
                    "user_name": get_uname(voucher.created_by),
                    "timestamp": voucher.created_at.strftime('%Y-%m-%d %H:%M:%S') if voucher.created_at else "",
                    "correction_reason": "Original creation",
                    "correction_type": "CREATION",
                    "items_count": voucher.items.count(),
                }]

            return Response({"success": True, "revisions": revisions})
        except Exception as e:
            return Response({"success": False, "error": str(e)}, status=status.HTTP_400_BAD_REQUEST)


class PurchasePeriodSummaryAPIView(APIView):
    permission_classes = [IsAuthenticated, IsCompanyMember]

    def get(self, request, company_id):
        try:
            company = Company.objects.get(id=company_id, users__user=request.user)
        except Company.DoesNotExist:
            return Response({"success": False, "error": "Company not found"}, status=404)

        from apps.accounting.models import Voucher, LedgerEntry, PaymentAllocation, FinancialYear
        from django.db.models import Sum, Count
        from decimal import Decimal

        start_date = request.query_params.get('start_date')
        end_date = request.query_params.get('end_date')
        fy_id = request.query_params.get('financial_year_id')

        # Resolve date boundaries if not provided
        if not start_date or not end_date:
            if fy_id:
                fy = FinancialYear.objects.filter(id=fy_id, company=company).first()
            else:
                fy = FinancialYear.objects.filter(company=company, is_closed=False).order_by('-start_date').first()
            if fy:
                start_date = start_date or str(fy.start_date)
                end_date = end_date or str(fy.end_date)

        # Base Purchase QuerySet (strictly POSTED active purchases)
        p_qs = Voucher.objects.filter(
            company=company,
            voucher_type='PURCHASE',
            status='POSTED'
        )
        if start_date:
            p_qs = p_qs.filter(voucher_date__gte=start_date)
        if end_date:
            p_qs = p_qs.filter(voucher_date__lte=end_date)

        p_agg = p_qs.aggregate(
            tot=Sum('total_amount'),
            cnt=Count('id')
        )
        total_purchases = p_agg['tot'] or Decimal('0.00')
        purchase_count = p_agg['cnt'] or 0

        p_ids = list(p_qs.values_list('id', flat=True))

        # Input GST aggregated from double-entry LedgerEntry on tax accounts
        tax_entries = LedgerEntry.objects.filter(
            voucher_id__in=p_ids,
            ledger__ledger_type='TAX'
        ).values('ledger__name').annotate(
            tot_dr=Sum('debit_amount'),
            tot_cr=Sum('credit_amount')
        )

        input_cgst = Decimal('0.00')
        input_sgst = Decimal('0.00')
        input_igst = Decimal('0.00')

        for row in tax_entries:
            name = row['ledger__name'].lower()
            net = (row['tot_dr'] or Decimal('0.00')) - (row['tot_cr'] or Decimal('0.00'))
            if 'cgst' in name:
                input_cgst += net
            elif 'sgst' in name:
                input_sgst += net
            elif 'igst' in name:
                input_igst += net

        total_input_gst = input_cgst + input_sgst + input_igst

        from apps.accounting.services.allocation_service import PaymentAllocationService

        # Cash-settled purchases are paid at point of purchase and never have PaymentAllocation rows
        cash_paid_ids = set()
        cash_paid_total = Decimal('0.00')
        for pv in p_qs.select_related('party_ledger', 'party_ledger__group').only(
            'id', 'total_amount', 'buyer_name',
            'party_ledger__ledger_type', 'party_ledger__name', 'party_ledger__group__name',
        ):
            if PaymentAllocationService.is_cash_voucher(pv):
                cash_paid_ids.add(pv.id)
                cash_paid_total += (pv.total_amount or Decimal('0.00'))

        # Payment Allocations against non-cash purchases (avoid double-counting any cash bill)
        non_cash_p_ids = [pid for pid in p_ids if pid not in cash_paid_ids]
        alloc_agg = PaymentAllocation.objects.filter(
            invoice_voucher_id__in=non_cash_p_ids
        ).aggregate(
            tot_paid=Sum('allocated_amount'),
            cnt_paid=Count('invoice_voucher_id', distinct=True)
        )
        paid_purchases = cash_paid_total + (alloc_agg['tot_paid'] or Decimal('0.00'))
        paid_count = len(cash_paid_ids) + (alloc_agg['cnt_paid'] or 0)
        unpaid_purchases = max(Decimal('0.00'), total_purchases - paid_purchases)
        unpaid_count = max(0, purchase_count - paid_count)

        # Sales in period for comparative overview
        s_qs = Voucher.objects.filter(
            company=company,
            voucher_type='SALES',
            status='POSTED'
        )
        if start_date:
            s_qs = s_qs.filter(voucher_date__gte=start_date)
        if end_date:
            s_qs = s_qs.filter(voucher_date__lte=end_date)

        s_agg = s_qs.aggregate(
            tot=Sum('total_amount'),
            cnt=Count('id')
        )
        total_sales = s_agg['tot'] or Decimal('0.00')
        sales_count = s_agg['cnt'] or 0

        return Response({
            "success": True,
            "data": {
                "total_purchases": float(total_purchases),
                "purchase_count": purchase_count,
                "total_input_gst": float(total_input_gst),
                "input_cgst": float(input_cgst),
                "input_sgst": float(input_sgst),
                "input_igst": float(input_igst),
                "paid_purchases": float(paid_purchases),
                "paid_count": paid_count,
                "unpaid_purchases": float(unpaid_purchases),
                "unpaid_count": unpaid_count,
                "total_sales": float(total_sales),
                "sales_count": sales_count,
                "start_date": str(start_date) if start_date else None,
                "end_date": str(end_date) if end_date else None,
            }
        })


class SalesPeriodSummaryAPIView(APIView):
    permission_classes = [IsAuthenticated, IsCompanyMember]

    def get(self, request, company_id):
        try:
            company = Company.objects.get(id=company_id, users__user=request.user)
        except Company.DoesNotExist:
            return Response({"success": False, "error": "Company not found"}, status=404)

        from apps.accounting.models import Voucher, LedgerEntry, PaymentAllocation, FinancialYear
        from django.db.models import Sum, Count
        from decimal import Decimal

        start_date = request.query_params.get('start_date')
        end_date = request.query_params.get('end_date')
        fy_id = request.query_params.get('financial_year_id')

        # Resolve date boundaries if not provided
        if not start_date or not end_date:
            if fy_id:
                fy = FinancialYear.objects.filter(id=fy_id, company=company).first()
            else:
                fy = FinancialYear.objects.filter(company=company, is_closed=False).order_by('-start_date').first()
            if fy:
                start_date = start_date or str(fy.start_date)
                end_date = end_date or str(fy.end_date)

        # Base Sales QuerySet (strictly POSTED active sales)
        s_qs = Voucher.objects.filter(
            company=company,
            voucher_type='SALES',
            status='POSTED'
        )
        if start_date:
            s_qs = s_qs.filter(voucher_date__gte=start_date)
        if end_date:
            s_qs = s_qs.filter(voucher_date__lte=end_date)

        s_agg = s_qs.aggregate(
            tot=Sum('total_amount'),
            cnt=Count('id')
        )
        total_sales = s_agg['tot'] or Decimal('0.00')
        sales_count = s_agg['cnt'] or 0

        s_ids = list(s_qs.values_list('id', flat=True))

        # Output GST aggregated from double-entry LedgerEntry on tax accounts
        tax_entries = LedgerEntry.objects.filter(
            voucher_id__in=s_ids,
            ledger__ledger_type='TAX'
        ).values('ledger__name').annotate(
            tot_dr=Sum('debit_amount'),
            tot_cr=Sum('credit_amount')
        )

        output_cgst = Decimal('0.00')
        output_sgst = Decimal('0.00')
        output_igst = Decimal('0.00')

        for row in tax_entries:
            name = row['ledger__name'].lower()
            net = (row['tot_cr'] or Decimal('0.00')) - (row['tot_dr'] or Decimal('0.00'))
            if 'cgst' in name:
                output_cgst += net
            elif 'sgst' in name:
                output_sgst += net
            elif 'igst' in name:
                output_igst += net

        total_output_gst = output_cgst + output_sgst + output_igst

        # Payment Allocations against these sales
        alloc_agg = PaymentAllocation.objects.filter(
            invoice_voucher_id__in=s_ids
        ).aggregate(
            tot_paid=Sum('allocated_amount'),
            cnt_paid=Count('invoice_voucher_id', distinct=True)
        )
        paid_sales = alloc_agg['tot_paid'] or Decimal('0.00')
        paid_count = alloc_agg['cnt_paid'] or 0
        unpaid_sales = max(Decimal('0.00'), total_sales - paid_sales)
        unpaid_count = max(0, sales_count - paid_count)

        # Purchases in period for comparative overview
        p_qs = Voucher.objects.filter(
            company=company,
            voucher_type='PURCHASE',
            status='POSTED'
        )
        if start_date:
            p_qs = p_qs.filter(voucher_date__gte=start_date)
        if end_date:
            p_qs = p_qs.filter(voucher_date__lte=end_date)

        p_agg = p_qs.aggregate(
            tot=Sum('total_amount'),
            cnt=Count('id')
        )
        total_purchases = p_agg['tot'] or Decimal('0.00')
        purchase_count = p_agg['cnt'] or 0

        return Response({
            "success": True,
            "data": {
                "total_sales": float(total_sales),
                "sales_count": sales_count,
                "total_output_gst": float(total_output_gst),
                "output_cgst": float(output_cgst),
                "output_sgst": float(output_sgst),
                "output_igst": float(output_igst),
                "paid_sales": float(paid_sales),
                "paid_count": paid_count,
                "unpaid_sales": float(unpaid_sales),
                "unpaid_count": unpaid_count,
                "total_purchases": float(total_purchases),
                "purchase_count": purchase_count,
                "start_date": str(start_date) if start_date else None,
                "end_date": str(end_date) if end_date else None,
            }
        })


class CheckDuplicateVoucherAPIView(APIView):
    permission_classes = [IsAuthenticated, IsCompanyMember]

    def get(self, request, *args, **kwargs):
        """
        Real-time check to prevent duplicate vouchers before creation/submission.
        Query parameters:
        - voucher_type: str (e.g. 'RECEIPT', 'PAYMENT', 'SALES', 'PURCHASE')
        - party_id: UUID
        - amount: Decimal
        - voucher_date: YYYY-MM-DD
        - invoice_id: optional UUID
        - exclude_id: optional UUID
        """
        from apps.accounts.permissions import get_authorized_company
        from apps.accounting.services.deduplication_engine import TransactionDeduplicationEngine
        company = get_authorized_company(request)

        voucher_type = request.query_params.get('voucher_type')
        party_id = request.query_params.get('party_id')
        amount_str = request.query_params.get('amount')
        date_str = request.query_params.get('voucher_date') or request.query_params.get('date')
        invoice_id = request.query_params.get('invoice_id')
        exclude_id = request.query_params.get('exclude_id')
        reference_number = request.query_params.get('reference_number')

        if not (voucher_type and amount_str and date_str):
            return Response({"is_duplicate": False, "confidence": 0.0, "reason": "Missing required fields"}, status=status.HTTP_200_OK)

        try:
            total_amount = Decimal(str(amount_str))
            voucher_date = datetime.strptime(date_str, '%Y-%m-%d').date()
        except Exception:
            return Response({"is_duplicate": False, "confidence": 0.0, "reason": "Invalid amount or date format"}, status=status.HTTP_200_OK)

        party = Ledger.objects.filter(id=party_id, company=company).first() if party_id else None

        result = TransactionDeduplicationEngine.check_duplicate_candidate(
            company=company,
            voucher_type=voucher_type,
            party_ledger=party,
            total_amount=total_amount,
            voucher_date=voucher_date,
            preferred_invoice_id=invoice_id,
            exclude_voucher_id=exclude_id,
            reference_number=reference_number
        )

        return Response(result, status=status.HTTP_200_OK)





