import base64
import os
import uuid
import logging
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework import status
from rest_framework.exceptions import ValidationError as DRFValidationError
from django.shortcuts import get_object_or_404
from django.core.exceptions import ValidationError

logger = logging.getLogger(__name__)

MAX_STATEMENT_FILE_SIZE = 15 * 1024 * 1024  # 15 MB
ALLOWED_STATEMENT_EXTENSIONS = {'.csv', '.xlsx', '.xls', '.pdf', '.ofx', '.qif'}

from apps.companies.models import Company
from apps.ledgers.models import Ledger
from apps.accounting.models import BankStatementImport, BankTransaction, PartyMapping
from apps.accounting.services.bank_statement_service import BankStatementService
from apps.accounting.services.bank_reconciliation_service import BankReconciliationService
from apps.accounts.permissions import get_authorized_company, IsCompanyMember, CanManageLedgers
from apps.billing.permissions import require_feature

RequireBankingFeature = require_feature("banking_reconciliation", "Bank Statement Parsing & Auto-Reconciliation", "Starter")

class BankStatementUploadAPIView(APIView):
    permission_classes = [IsAuthenticated, CanManageLedgers, RequireBankingFeature]

    def post(self, request, *args, **kwargs):
        """
        Uploads and parses a bank statement (CSV, XLSX, XLS, PDF, Image).
        Accepts multipart/form-data 'file' or JSON 'file_base64' + 'filename'.
        Enforces strict file size and format validation with sanitized error reporting.
        """
        company = get_authorized_company(request)

        bank_ledger_id = request.data.get('bank_ledger_id')
        if not bank_ledger_id:
            return Response({"error": "bank_ledger_id is required."}, status=status.HTTP_400_BAD_REQUEST)
        bank_ledger = get_object_or_404(Ledger, id=bank_ledger_id, company=company)

        file_bytes = None
        filename = "statement.csv"

        if 'file' in request.FILES:
            uploaded_file = request.FILES['file']
            file_bytes = uploaded_file.read()
            filename = uploaded_file.name
        elif 'file_base64' in request.data:
            b64_str = request.data['file_base64']
            if ',' in b64_str:
                b64_str = b64_str.split(',', 1)[1]
            try:
                file_bytes = base64.b64decode(b64_str)
            except Exception:
                return Response({"error": "Invalid base64 encoding for 'file_base64'."}, status=status.HTTP_400_BAD_REQUEST)
            filename = request.data.get('filename', 'statement.csv')
        else:
            return Response({"error": "No file uploaded. Provide 'file' multipart or 'file_base64'."}, status=status.HTTP_400_BAD_REQUEST)

        # 1. Enforce strict file size limits (15 MB)
        if len(file_bytes) > MAX_STATEMENT_FILE_SIZE:
            mb_size = len(file_bytes) / (1024 * 1024)
            return Response(
                {"error": f"File size exceeds the 15MB limit ({mb_size:.1f}MB uploaded)."},
                status=status.HTTP_400_BAD_REQUEST
            )

        # 2. Enforce allowed file extensions
        _, ext = os.path.splitext(filename.lower())
        if ext not in ALLOWED_STATEMENT_EXTENSIONS:
            return Response(
                {"error": f"Unsupported file format '{ext}'. Allowed formats: CSV, Excel (.xlsx, .xls), PDF, OFX, and QIF."},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            summary = BankStatementService.parse_statement(
                company=company,
                bank_ledger=bank_ledger,
                file_bytes=file_bytes,
                filename=filename,
                user=request.user
            )
            res_status = status.HTTP_200_OK if summary.get("is_duplicate_file") else status.HTTP_201_CREATED
            return Response(summary, status=res_status)
        except (ValidationError, DRFValidationError) as e:
            msg = e.message if hasattr(e, 'message') else (e.detail if hasattr(e, 'detail') else str(e))
            return Response({"error": str(msg)}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            correlation_id = str(uuid.uuid4())[:8]
            logger.exception("Bank statement parsing failed [ref=%s]: %s", correlation_id, e)
            return Response({
                "error": "An internal error occurred while parsing the bank statement.",
                "correlation_id": correlation_id
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        finally:
            try:
                del file_bytes
            except Exception:
                pass
            import gc
            gc.collect()
            try:
                import ctypes
                ctypes.CDLL('libc.so.6').malloc_trim(0)
            except Exception:
                pass


from decimal import Decimal
from django.db.models import Q
import json
import ast

class BankStatementBatchIngestAPIView(APIView):
    permission_classes = [IsAuthenticated, CanManageLedgers, RequireBankingFeature]

    def post(self, request, *args, **kwargs):
        """
        Accepts pre-parsed JSON transactions from client-side parser.
        Ingests in lightweight batches without holding or parsing any binary PDF files on server.
        Eliminates Gunicorn worker timeouts and 512MB RAM exhaustion.
        """
        company = get_authorized_company(request)
        bank_ledger_id = request.data.get('bank_ledger_id')
        if not bank_ledger_id:
            return Response({"error": "bank_ledger_id is required."}, status=status.HTTP_400_BAD_REQUEST)
        bank_ledger = get_object_or_404(Ledger, id=bank_ledger_id, company=company)

        batch = request.data.get('transactions', [])
        statement_info = request.data.get('statement_info', {})

        if not batch:
            return Response({"error": "No transactions provided in batch."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            res = BankStatementService.ingest_preparsed_batch(
                company=company,
                bank_ledger=bank_ledger,
                transactions=batch,
                statement_info=statement_info,
                user=request.user
            )
            return Response(res, status=status.HTTP_200_OK)
        except Exception as e:
            logger.exception("Batch ingest failed: %s", e)
            return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        finally:
            import gc
            gc.collect()

class BankTransactionListAPIView(APIView):
    permission_classes = [IsAuthenticated, IsCompanyMember, RequireBankingFeature]

    def get(self, request, *args, **kwargs):
        company = get_authorized_company(request)

        qs = BankTransaction.objects.filter(company=company).select_related(
            'bank_ledger', 'matched_party', 'matched_voucher'
        ).only(
            'id', 'transaction_date', 'value_date', 'description', 'normalized_narration',
            'reference_number', 'debit_amount', 'credit_amount', 'balance', 'status',
            'is_excluded', 'exclusion_reason', 'excluded_at',
            'match_confidence', 'match_notes',
            'bank_ledger__id', 'bank_ledger__name',
            'matched_party__id', 'matched_party__name', 'matched_party__ledger_type',
            'matched_voucher__id', 'matched_voucher__voucher_number',
        )

        # Status filter
        st = request.query_params.get('status')
        raw_statuses = []
        if st:
            raw_statuses = [s.strip().upper() for s in st.split(',') if s.strip()]
            resolved_statuses = []
            for s in raw_statuses:
                if s == 'NEEDS_REVIEW':
                    resolved_statuses.extend(['MATCHED_SUGGESTED', 'MATCHED_AUTO', 'NEEDS_REVIEW'])
                elif s in ['MATCHED', 'RECONCILED']:
                    resolved_statuses.extend(['RECONCILED', 'MATCHED'])
                elif s == 'UNRESOLVED':
                    resolved_statuses.extend(['UNRESOLVED', 'UNPROCESSED'])
                else:
                    resolved_statuses.append(s)
            qs = qs.filter(status__in=list(set(resolved_statuses)))

        # Excluded filter
        is_excluded_param = request.query_params.get('is_excluded')
        if is_excluded_param is not None:
            is_exc = is_excluded_param.strip().lower() in ['true', '1']
            if is_exc:
                qs = qs.filter(Q(is_excluded=True) | Q(statement_import__is_excluded=True))
            else:
                qs = qs.filter(is_excluded=False).exclude(statement_import__is_excluded=True)
        elif 'EXCLUDED' in raw_statuses:
            qs = qs.filter(Q(is_excluded=True) | Q(statement_import__is_excluded=True))
        else:
            qs = qs.filter(is_excluded=False).exclude(statement_import__is_excluded=True)

        # Direction filter (Money IN vs Money OUT)
        direction = request.query_params.get('direction', '').strip().upper()
        if direction in ['IN', 'CREDIT']:
            qs = qs.filter(credit_amount__gt=Decimal('0.00'))
        elif direction in ['OUT', 'DEBIT']:
            qs = qs.filter(debit_amount__gt=Decimal('0.00'))

        # Date range & Financial Year filters
        start_date = request.query_params.get('start_date')
        end_date = request.query_params.get('end_date')
        financial_year_id = request.query_params.get('financial_year_id') or request.headers.get('X-Financial-Year-ID')

        if financial_year_id and (not start_date or not end_date):
            from apps.accounting.models import FinancialYear
            fy = FinancialYear.objects.filter(id=financial_year_id, company=company).first()
            if fy:
                if not start_date:
                    start_date = str(fy.start_date)
                if not end_date:
                    end_date = str(fy.end_date)

        if start_date:
            qs = qs.filter(transaction_date__gte=start_date)
        if end_date:
            qs = qs.filter(transaction_date__lte=end_date)

        # Bank ledger filter
        bank_ledger_id = request.query_params.get('bank_ledger_id')
        if bank_ledger_id and str(bank_ledger_id).strip().lower() not in ['null', 'undefined', 'all', 'none', '']:
            try:
                import uuid
                uuid.UUID(str(bank_ledger_id).strip())
                qs = qs.filter(bank_ledger_id=str(bank_ledger_id).strip())
            except (ValueError, TypeError, AttributeError):
                pass

        # Multi-field search (narration, description, reference, party name, voucher, or amount)
        search = request.query_params.get('search')
        if search and search.strip():
            s = search.strip()
            search_filter = (
                Q(normalized_narration__icontains=s) |
                Q(description__icontains=s) |
                Q(reference_number__icontains=s) |
                Q(matched_party__name__icontains=s) |
                Q(matched_voucher__voucher_number__icontains=s) |
                Q(bank_ledger__name__icontains=s)
            )
            # Check if search is numeric amount
            clean_amt = s.replace(',', '').replace('₹', '').replace('+', '').replace('-', '').replace(' ', '')
            try:
                if clean_amt:
                    amt_val = Decimal(clean_amt)
                    search_filter |= Q(debit_amount=amt_val) | Q(credit_amount=amt_val)
            except Exception:
                pass
            qs = qs.filter(search_filter)

        # Pagination
        try:
            page = max(1, int(request.query_params.get('page', 1)))
            page_size = min(500, max(1, int(request.query_params.get('page_size', 50))))
        except ValueError:
            page = 1
            page_size = 50

        total_count = qs.count()
        offset = (page - 1) * page_size
        results = qs[offset:offset + page_size]

        data = []
        for tx in results:
            # Clean match_notes to guarantee a valid dict
            raw_notes = tx.match_notes
            if isinstance(raw_notes, str):
                try:
                    notes = json.loads(raw_notes)
                except Exception:
                    notes = {"notes": raw_notes}
            elif isinstance(raw_notes, dict):
                notes = raw_notes
            else:
                notes = {}

            data.append({
                "id": str(tx.id),
                "transaction_date": tx.transaction_date.isoformat(),
                "value_date": tx.value_date.isoformat() if tx.value_date else None,
                "description": tx.description,
                "normalized_narration": tx.normalized_narration,
                "reference_number": tx.reference_number,
                "debit_amount": str(tx.debit_amount),
                "credit_amount": str(tx.credit_amount),
                "raw_debit_amount": str(tx.raw_debit_amount or tx.debit_amount),
                "raw_credit_amount": str(tx.raw_credit_amount or tx.credit_amount),
                "user_classification": tx.user_classification,
                "is_refund": tx.is_refund,
                "balance": str(tx.balance) if tx.balance is not None else None,
                "status": tx.status,
                "is_excluded": tx.is_excluded,
                "exclusion_reason": tx.exclusion_reason,
                "excluded_at": tx.excluded_at.isoformat() if tx.excluded_at else None,
                "bank_ledger": {
                    "id": str(tx.bank_ledger.id),
                    "name": tx.bank_ledger.name
                },
                "matched_party": {
                    "id": str(tx.matched_party.id),
                    "name": tx.matched_party.name,
                    "ledger_type": tx.matched_party.ledger_type
                } if tx.matched_party else None,
                "matched_voucher": {
                    "id": str(tx.matched_voucher.id),
                    "voucher_number": tx.matched_voucher.voucher_number
                } if tx.matched_voucher else None,
                "match_confidence": tx.match_confidence,
                "match_notes": notes
            })

        return Response({
            "total_count": total_count,
            "page": page,
            "page_size": page_size,
            "results": data
        }, status=status.HTTP_200_OK)


class BankTransactionResolveAPIView(APIView):
    permission_classes = [IsAuthenticated, CanManageLedgers, RequireBankingFeature]

    def post(self, request, pk, *args, **kwargs):
        """
        Executes an action to reconcile/resolve a bank transaction.
        Action types:
        - MATCH_PARTY / RECORD_PAYMENT / CONFIRM_RECEIPT / CONFIRM_PAYMENT
        - CONFIRM_CUSTOMER_RECEIPT / CONFIRM_SUPPLIER_PAYMENT
        - CONFIRM_SUPPLIER_REFUND / CONFIRM_CUSTOMER_REFUND
        - RECORD_EXPENSE / RECORD_TRANSFER / OWNER_DRAWING
        - IGNORE / EXCLUDE
        """
        company = get_authorized_company(request)
        tx = get_object_or_404(BankTransaction, id=pk, company=company)
        action = request.data.get('action')
        payload = request.data.get('payload', {})
        idempotency_key = request.headers.get('Idempotency-Key') or request.data.get('idempotency_key') or payload.get('idempotency_key')

        if not action:
            return Response({"error": "'action' is required."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            res = BankReconciliationService.resolve_transaction(
                bank_tx=tx,
                action_type=action,
                payload=payload,
                user=request.user,
                idempotency_key=idempotency_key
            )
            return Response(res, status=status.HTTP_200_OK)
        except (ValidationError, DRFValidationError) as e:
            msg = e.message if hasattr(e, 'message') else (e.detail if hasattr(e, 'detail') else str(e))
            return Response({"error": str(msg)}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            correlation_id = str(uuid.uuid4())[:8]
            logger.exception("Bank transaction resolution failed [ref=%s]: %s", correlation_id, e)
            return Response({"error": "Failed to resolve transaction.", "correlation_id": correlation_id}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


class BankTransactionBulkResolveAPIView(APIView):
    permission_classes = [IsAuthenticated, CanManageLedgers, RequireBankingFeature]

    def post(self, request, *args, **kwargs):
        """
        Bulk resolves all qualifying bank transactions in an atomic transaction.
        Payload options:
        - transaction_ids: list of UUIDs to resolve
        - min_confidence: threshold (default 85) to auto-select suggested matches
        """
        company = get_authorized_company(request)
        tx_ids = request.data.get('transaction_ids', [])
        min_confidence = float(request.data.get('min_confidence', 80))

        from django.db import transaction
        from decimal import Decimal

        qs = BankTransaction.objects.filter(
            company=company,
            is_excluded=False
        ).exclude(status__in=['MATCHED', 'RECONCILED'])

        if tx_ids:
            qs = qs.filter(id__in=tx_ids)
        else:
            confidence_threshold = min_confidence / 100.0 if min_confidence > 1 else min_confidence
            qs = qs.filter(
                matched_party__isnull=False,
                match_confidence__gte=confidence_threshold
            )

        transactions_to_resolve = list(qs)
        if not transactions_to_resolve:
            return Response({
                "success": True,
                "resolved_count": 0,
                "total_amount": "0.00",
                "message": "No matching transactions eligible for bulk reconciliation."
            }, status=status.HTTP_200_OK)

        resolved_count = 0
        total_amount = Decimal('0.00')
        errors = []

        with transaction.atomic():
            for tx in transactions_to_resolve:
                try:
                    action_type = "RECORD_EXPENSE" if tx.matched_party.ledger_type == "EXPENSE" else "MATCH_PARTY"
                    payload = {}
                    if action_type == "RECORD_EXPENSE":
                        payload["expense_ledger_id"] = str(tx.matched_party.id)
                    else:
                        payload["party_id"] = str(tx.matched_party.id)

                    res = BankReconciliationService.resolve_transaction(
                        bank_tx=tx,
                        action_type=action_type,
                        payload=payload,
                        user=request.user
                    )
                    resolved_count += 1
                    amount_val = tx.credit_amount if tx.credit_amount > Decimal('0.00') else tx.debit_amount
                    total_amount += amount_val
                except Exception as e:
                    errors.append(f"Tx {tx.id}: {str(e)}")

        return Response({
            "success": True,
            "resolved_count": resolved_count,
            "total_amount": str(total_amount),
            "errors": errors if errors else None,
            "message": f"Successfully auto-confirmed {resolved_count} transactions (Total: ₹{total_amount:.2f})."
        }, status=status.HTTP_200_OK)


class PartyMappingListAPIView(APIView):
    permission_classes = [IsAuthenticated, CanManageLedgers, RequireBankingFeature]

    def get(self, request, *args, **kwargs):
        company = get_authorized_company(request)

        mappings = PartyMapping.objects.filter(company=company).select_related('party').order_by('-usage_count', '-last_used')
        data = [
            {
                "id": str(m.id),
                "pattern": m.pattern,
                "normalized_pattern": m.normalized_pattern,
                "mapping_type": m.mapping_type,
                "party": {
                    "id": str(m.party.id),
                    "name": m.party.name,
                    "ledger_type": m.party.ledger_type
                },
                "confirmed_by_user": m.confirmed_by_user,
                "confidence": m.confidence,
                "usage_count": m.usage_count,
                "last_used": m.last_used.isoformat()
            } for m in mappings
        ]
        return Response(data, status=status.HTTP_200_OK)

    def delete(self, request, pk, *args, **kwargs):
        company = get_authorized_company(request)
        mapping = get_object_or_404(PartyMapping, id=pk, company=company)
        mapping.delete()
        return Response({"status": "SUCCESS", "message": "Learned mapping deleted."}, status=status.HTTP_200_OK)


class BankSummaryAPIView(APIView):
    permission_classes = [IsAuthenticated, IsCompanyMember, RequireBankingFeature]

    def get(self, request, *args, **kwargs):
        company = get_authorized_company(request)

        bank_ledger_id = request.query_params.get('bank_ledger_id')
        if bank_ledger_id and str(bank_ledger_id).strip().lower() in ['null', 'undefined', 'all', 'none', '']:
            bank_ledger_id = None
        elif bank_ledger_id:
            try:
                import uuid
                uuid.UUID(str(bank_ledger_id).strip())
                bank_ledger_id = str(bank_ledger_id).strip()
            except (ValueError, TypeError, AttributeError):
                bank_ledger_id = None

        start_date = request.query_params.get('start_date')
        end_date = request.query_params.get('end_date')
        financial_year_id = request.query_params.get('financial_year_id') or request.headers.get('X-Financial-Year-ID')

        if financial_year_id and (not start_date or not end_date):
            from apps.accounting.models import FinancialYear
            fy = FinancialYear.objects.filter(id=financial_year_id, company=company).first()
            if fy:
                if not start_date:
                    start_date = str(fy.start_date)
                if not end_date:
                    end_date = str(fy.end_date)

        summary = BankReconciliationService.get_reconciliation_summary(
            company,
            bank_ledger_id=bank_ledger_id,
            start_date=start_date,
            end_date=end_date
        )
        return Response(summary, status=status.HTTP_200_OK)


class BankTransactionDetailAPIView(APIView):
    permission_classes = [IsAuthenticated, CanManageLedgers, RequireBankingFeature]

    def post(self, request, pk, *args, **kwargs):
        """
        Excludes an individual bank transaction with an audit reason.
        If a voucher was generated, canonically reverses it.
        """
        company = get_authorized_company(request)
        tx = get_object_or_404(BankTransaction, id=pk, company=company)
        reason = request.data.get('reason', 'User requested transaction exclusion')
        try:
            res = BankReconciliationService.exclude_transaction(tx, reason=reason, user=request.user)
            return Response(res, status=status.HTTP_200_OK)
        except (ValidationError, DRFValidationError) as e:
            msg = e.message if hasattr(e, 'message') else str(e)
            return Response({"error": str(msg)}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            correlation_id = str(uuid.uuid4())[:8]
            logger.exception("Failed to exclude transaction [ref=%s]: %s", correlation_id, e)
            return Response({"error": "Failed to exclude transaction.", "correlation_id": correlation_id}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    def delete(self, request, pk, *args, **kwargs):
        """
        Safe non-destructive exclusion handler for DELETE requests.
        """
        company = get_authorized_company(request)
        tx = get_object_or_404(BankTransaction, id=pk, company=company)
        reason = request.query_params.get('reason') or request.data.get('reason', 'User requested transaction exclusion')
        try:
            res = BankReconciliationService.exclude_transaction(tx, reason=reason, user=request.user)
            return Response(res, status=status.HTTP_200_OK)
        except (ValidationError, DRFValidationError) as e:
            msg = e.message if hasattr(e, 'message') else str(e)
            return Response({"error": str(msg)}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            correlation_id = str(uuid.uuid4())[:8]
            logger.exception("Failed to exclude transaction [ref=%s]: %s", correlation_id, e)
            return Response({"error": "Failed to exclude transaction.", "correlation_id": correlation_id}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


class BankStatementImportListAPIView(APIView):
    permission_classes = [IsAuthenticated, IsCompanyMember, RequireBankingFeature]

    def get(self, request, *args, **kwargs):
        """
        Lists uploaded statements for the company, excluding voided/excluded statements unless requested.
        """
        company = get_authorized_company(request)
        qs = BankStatementImport.objects.filter(company=company).select_related('bank_ledger', 'created_by').order_by('-created_at')

        include_excluded = request.query_params.get('include_excluded', 'false').lower() in ['true', '1']
        if not include_excluded:
            qs = qs.filter(is_excluded=False)

        bank_ledger_id = request.query_params.get('bank_ledger_id')
        if bank_ledger_id and str(bank_ledger_id).strip().lower() not in ['null', 'undefined', 'all', 'none', '']:
            try:
                import uuid
                uuid.UUID(str(bank_ledger_id).strip())
                qs = qs.filter(bank_ledger_id=str(bank_ledger_id).strip())
            except (ValueError, TypeError, AttributeError):
                pass

        data = []
        for imp in qs[:50]:
            data.append({
                "id": str(imp.id),
                "source_file_name": imp.source_file_name,
                "file_format": imp.file_format,
                "status": imp.status,
                "is_excluded": imp.is_excluded,
                "exclusion_reason": imp.exclusion_reason,
                "statement_start_date": imp.statement_start_date.isoformat() if imp.statement_start_date else None,
                "statement_end_date": imp.statement_end_date.isoformat() if imp.statement_end_date else None,
                "total_rows": imp.total_rows,
                "successful_rows": imp.successful_rows,
                "failed_rows": imp.failed_rows,
                "opening_balance": str(imp.opening_balance) if imp.opening_balance is not None else None,
                "closing_balance": str(imp.closing_balance) if imp.closing_balance is not None else None,
                "balance_chain_valid": imp.balance_chain_valid,
                "bank_ledger": {
                    "id": str(imp.bank_ledger.id),
                    "name": imp.bank_ledger.name
                },
                "created_at": imp.created_at.isoformat()
            })
        return Response(data, status=status.HTTP_200_OK)


class BankStatementImportDetailAPIView(APIView):
    permission_classes = [IsAuthenticated, CanManageLedgers, RequireBankingFeature]

    def post(self, request, pk, *args, **kwargs):
        """
        Excludes an entire statement import with audit reason, reversing any generated vouchers.
        """
        company = get_authorized_company(request)
        statement_import = get_object_or_404(BankStatementImport, id=pk, company=company)
        reason = request.data.get('reason', 'User requested statement exclusion')
        try:
            count = BankReconciliationService.exclude_statement_import(statement_import, reason=reason, user=request.user)
            return Response({
                "status": "SUCCESS",
                "message": f"Statement '{statement_import.source_file_name}' and {count} transactions excluded.",
                "excluded_count": count
            }, status=status.HTTP_200_OK)
        except (ValidationError, DRFValidationError) as e:
            msg = e.message if hasattr(e, 'message') else str(e)
            return Response({"error": str(msg)}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            correlation_id = str(uuid.uuid4())[:8]
            logger.exception("Failed to exclude statement import [ref=%s]: %s", correlation_id, e)
            return Response({"error": "Failed to exclude statement.", "correlation_id": correlation_id}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    def delete(self, request, pk, *args, **kwargs):
        """
        Safe non-destructive exclusion handler for DELETE requests.
        """
        company = get_authorized_company(request)
        statement_import = get_object_or_404(BankStatementImport, id=pk, company=company)
        reason = request.query_params.get('reason') or request.data.get('reason', 'User requested statement exclusion')
        try:
            count = BankReconciliationService.exclude_statement_import(statement_import, reason=reason, user=request.user)
            return Response({
                "status": "SUCCESS",
                "message": f"Statement '{statement_import.source_file_name}' and {count} transactions excluded.",
                "excluded_count": count
            }, status=status.HTTP_200_OK)
        except (ValidationError, DRFValidationError) as e:
            msg = e.message if hasattr(e, 'message') else str(e)
            return Response({"error": str(msg)}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            correlation_id = str(uuid.uuid4())[:8]
            logger.exception("Failed to exclude statement import [ref=%s]: %s", correlation_id, e)
            return Response({"error": "Failed to exclude statement.", "correlation_id": correlation_id}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


class BankTransactionUnreconcileAPIView(APIView):
    permission_classes = [IsAuthenticated, CanManageLedgers, RequireBankingFeature]

    def post(self, request, pk, *args, **kwargs):
        """
        Un-reconciles a reconciled bank transaction without altering original bank evidence.
        Reverses any auto-created voucher and returns transaction to UNRESOLVED state.
        """
        company = get_authorized_company(request)
        tx = get_object_or_404(BankTransaction, id=pk, company=company)
        reason = request.data.get('reason', 'User un-reconciled transaction')
        try:
            res = BankReconciliationService.unreconcile_transaction(tx, reason=reason, user=request.user)
            return Response(res, status=status.HTTP_200_OK)
        except (ValidationError, DRFValidationError) as e:
            msg = e.messages[0] if hasattr(e, 'messages') else str(e)
            return Response({"error": msg}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            logger.exception("Failed to unreconcile transaction: %s", e)
            return Response({"error": "Failed to unreconcile transaction."}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


class BankTransactionRestoreAPIView(APIView):
    permission_classes = [IsAuthenticated, CanManageLedgers, RequireBankingFeature]

    def post(self, request, pk, *args, **kwargs):
        """
        Restores a previously excluded bank transaction.
        """
        company = get_authorized_company(request)
        tx = get_object_or_404(BankTransaction, id=pk, company=company)
        try:
            res = BankReconciliationService.restore_transaction(tx, user=request.user)
            return Response(res, status=status.HTTP_200_OK)
        except Exception as e:
            logger.exception("Failed to restore transaction: %s", e)
            return Response({"error": "Failed to restore transaction."}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


class BankStatementImportRestoreAPIView(APIView):
    permission_classes = [IsAuthenticated, CanManageLedgers, RequireBankingFeature]

    def post(self, request, pk, *args, **kwargs):
        """
        Restores a previously excluded statement import and all associated transactions.
        """
        company = get_authorized_company(request)
        statement_import = get_object_or_404(BankStatementImport, id=pk, company=company)
        try:
            count = BankReconciliationService.restore_statement_import(statement_import, user=request.user)
            return Response({
                "status": "SUCCESS",
                "message": f"Statement '{statement_import.source_file_name}' and {count} transactions restored to books.",
                "restored_count": count
            }, status=status.HTTP_200_OK)
        except Exception as e:
            logger.exception("Failed to restore statement import: %s", e)
            return Response({"error": "Failed to restore statement."}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


class BankTransactionToggleDirectionAPIView(APIView):
    permission_classes = [IsAuthenticated, CanManageLedgers, RequireBankingFeature]

    def post(self, request, pk, *args, **kwargs):
        """
        Allows the user to flip or explicitly set transaction direction between
        Withdrawal (Debit) and Deposit (Credit) if AI or statement parser classified it incorrectly.
        Re-evaluates party/expense matching heuristics accordingly.
        """
        company = get_authorized_company(request)
        tx = get_object_or_404(BankTransaction, id=pk, company=company)

        if tx.status in ['MATCHED', 'RECONCILED']:
            return Response(
                {"error": "Cannot flip direction of an already reconciled transaction. Exclude or unmatch it first."},
                status=status.HTTP_400_BAD_REQUEST
            )

        requested_dir = request.data.get('direction')
        old_debit = tx.debit_amount
        old_credit = tx.credit_amount

        if requested_dir == 'DEBIT':
            if tx.debit_amount > Decimal('0.00') and tx.credit_amount == Decimal('0.00'):
                pass  # Already debit
            else:
                amt = tx.credit_amount if tx.credit_amount > Decimal('0.00') else tx.debit_amount
                tx.debit_amount = amt
                tx.credit_amount = Decimal('0.00')
        elif requested_dir == 'CREDIT':
            if tx.credit_amount > Decimal('0.00') and tx.debit_amount == Decimal('0.00'):
                pass  # Already credit
            else:
                amt = tx.debit_amount if tx.debit_amount > Decimal('0.00') else tx.credit_amount
                tx.credit_amount = amt
                tx.debit_amount = Decimal('0.00')
        else:
            # Simple toggle
            if tx.credit_amount > Decimal('0.00'):
                tx.debit_amount = tx.credit_amount
                tx.credit_amount = Decimal('0.00')
            else:
                tx.credit_amount = tx.debit_amount
                tx.debit_amount = Decimal('0.00')

        # Re-evaluate heuristics with the new direction
        from apps.accounting.services.party_intelligence_service import PartyIntelligenceService
        match_res = PartyIntelligenceService.match_transaction(
            company=company,
            narration=tx.normalized_narration or tx.description,
            debit_amount=tx.debit_amount,
            credit_amount=tx.credit_amount
        )
        tx.matched_party = match_res.get('matched_party')
        tx.matched_invoice = match_res.get('matched_invoice')
        tx.match_confidence = match_res.get('confidence', 0.0)
        notes = tx.match_notes if isinstance(tx.match_notes, dict) else {}
        notes['signals'] = match_res.get('signals', [])
        notes['suggested_matches'] = match_res.get('suggested_matches', [])
        notes['is_bank_expense'] = match_res.get('is_bank_expense', False)
        from django.utils import timezone
        notes.setdefault('source_corrections', []).append({
            'timestamp': timezone.now().isoformat(),
            'old_debit': str(old_debit),
            'old_credit': str(old_credit),
            'new_debit': str(tx.debit_amount),
            'new_credit': str(tx.credit_amount),
            'user': request.user.email if request.user.is_authenticated else 'SYSTEM',
            'reason': request.data.get('reason', 'User corrected parser/OCR column inversion')
        })
        tx.match_notes = notes

        if tx.matched_party and tx.status == 'UNRESOLVED':
            tx.status = 'NEEDS_REVIEW'

        tx.save(update_fields=['debit_amount', 'credit_amount', 'matched_party', 'matched_invoice', 'match_confidence', 'match_notes', 'status', 'updated_at'])

        # Audit log entry
        from apps.audit.models import AuditLog
        new_direction = "DEBIT" if tx.debit_amount > Decimal('0.00') else "CREDIT"
        AuditLog.objects.create(
            company=company,
            user=request.user if request.user.is_authenticated else None,
            action='UPDATE',
            model_name='BankTransaction',
            record_id=str(tx.id),
            changes={
                "action": "TOGGLE_DIRECTION",
                "old_debit": str(old_debit),
                "old_credit": str(old_credit),
                "new_debit": str(tx.debit_amount),
                "new_credit": str(tx.credit_amount),
                "direction": new_direction,
                "narration": tx.description
            }
        )

        direction_label = "Withdrawal (Debit)" if new_direction == "DEBIT" else "Deposit (Credit)"
        confidence_val = int(tx.match_confidence * 100) if tx.match_confidence <= 1.0 else int(tx.match_confidence)

        return Response({
            "status": "SUCCESS",
            "message": f"Switched to {direction_label}",
            "transaction": {
                "id": str(tx.id),
                "transaction_date": str(tx.transaction_date),
                "value_date": str(tx.value_date) if tx.value_date else None,
                "description": tx.description,
                "normalized_narration": tx.normalized_narration,
                "reference_number": tx.reference_number,
                "debit_amount": str(tx.debit_amount),
                "credit_amount": str(tx.credit_amount),
                "balance": str(tx.balance) if tx.balance else None,
                "status": tx.status,
                "is_excluded": tx.is_excluded,
                "exclusion_reason": tx.exclusion_reason,
                "bank_ledger": {
                    "id": str(tx.bank_ledger.id),
                    "name": tx.bank_ledger.name
                },
                "matched_party": {
                    "id": str(tx.matched_party.id),
                    "name": tx.matched_party.name,
                    "ledger_type": tx.matched_party.ledger_type
                } if tx.matched_party else None,
                "matched_voucher": {
                    "id": str(tx.matched_voucher.id),
                    "voucher_number": tx.matched_voucher.voucher_number
                } if tx.matched_voucher else None,
                "match_confidence": confidence_val,
                "match_notes": tx.match_notes
            }
        }, status=status.HTTP_200_OK)


class BankReconciliationStatementAPIView(APIView):
    """
    Statutory Bank Reconciliation Statement (BRS) Endpoint.
    Generates classical 2-column BRS report for any bank ledger as of a specific date.
    """
    permission_classes = [IsAuthenticated, RequireBankingFeature]

    def get(self, request, bank_ledger_id=None):
        company = get_authorized_company(request)
        target_bank_id = bank_ledger_id or request.query_params.get('bank_ledger_id')

        if not target_bank_id:
            first_bank = Ledger.objects.filter(company=company, ledger_type__in=['BANK', 'BANK_OD', 'BANK_OCC', 'OD', 'CC'], is_active=True).first()
            if not first_bank:
                return Response({"success": False, "error": "No bank accounts found for this company."}, status=status.HTTP_404_NOT_FOUND)
            target_bank_id = str(first_bank.id)

        as_of_date = request.query_params.get('as_of_date') or request.query_params.get('date')

        try:
            brs_data = BankReconciliationService.generate_statutory_brs(
                company=company,
                bank_ledger_id=target_bank_id,
                as_of_date=as_of_date
            )
            return Response({"success": True, "data": brs_data}, status=status.HTTP_200_OK)
        except Ledger.DoesNotExist:
            return Response({"success": False, "error": "Bank ledger not found."}, status=status.HTTP_404_NOT_FOUND)
        except (ValidationError, DRFValidationError) as e:
            msg = e.message if hasattr(e, 'message') else str(e)
            return Response({"success": False, "error": str(msg)}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            correlation_id = str(uuid.uuid4())[:8]
            logger.exception("Failed to generate statutory BRS [ref=%s]: %s", correlation_id, e)
            return Response({
                "success": False,
                "error": "Failed to generate statutory BRS report.",
                "correlation_id": correlation_id
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
