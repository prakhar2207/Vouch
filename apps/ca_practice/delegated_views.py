import base64
from decimal import Decimal
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.http import HttpResponse
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounting.models import FinancialYear, Voucher
from apps.accounting.services.report_service import ReportService
from apps.ca_practice.engagement_models import CAEngagementAuditLog
from apps.ca_practice.engagement_serializers import CAClientEngagementSerializer
from apps.ca_practice.engagement_services import CADelegatedAccessService
from apps.ca_practice.permissions import IsVerifiedCA
from apps.gst.models import CompanyGSTConfig, GSTFilingRecord
from apps.gst.services.gstr_report_service import GSTRReportService
from apps.inventory.models import Product
from apps.ledgers.models import Ledger


def _client_ip(request):
    xff = request.META.get('HTTP_X_FORWARDED_FOR')
    return xff.split(',')[0].strip() if xff else request.META.get('REMOTE_ADDR')


def _voucher_to_doc_category(voucher_type: str) -> str:
    mapping = {
        'SALES': 'SALES_INVOICE',
        'PURCHASE': 'PURCHASE_INVOICE',
        'PAYMENT': 'EXPENSE_BILL',
        'CONTRA': 'BANK_STATEMENT',
    }
    return mapping.get(voucher_type, 'SUPPORTING_DOCUMENT')


def _resolve_fy_dates(company, fy_code: str):
    if not fy_code:
        return None, None
    fy = FinancialYear.objects.filter(company=company).filter(Q(code=fy_code) | Q(name=fy_code)).first()
    if fy:
        return fy.start_date, fy.end_date
    return None, None


class CAClientOverviewAPIView(APIView):
    """Client engagement workspace overview for the assigned verified CA."""

    permission_classes = [IsAuthenticated, IsVerifiedCA]

    def get(self, request, engagement_id):
        try:
            ctx = CADelegatedAccessService.resolve_context(
                request.user,
                engagement_id,
                ip_address=_client_ip(request),
            )
        except PermissionDenied as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)

        ctx.engagement.last_accessed_at = timezone.now()
        ctx.engagement.save(update_fields=['last_accessed_at'])

        fys = [
            {
                'id': str(f.id),
                'label': f.name,
                'code': f.code,
                'start_date': f.start_date,
                'end_date': f.end_date,
                'is_closed': f.is_closed,
            }
            for f in FinancialYear.objects.filter(company=ctx.company).order_by('-start_date')
        ]
        if ctx.scope.restrict_financial_years and ctx.scope.allowed_financial_years:
            allowed_set = set(ctx.scope.allowed_financial_years)
            fys = [f for f in fys if f['label'] in allowed_set or f['code'] in allowed_set]

        return Response(
            {
                'engagement': CAClientEngagementSerializer(ctx.engagement).data,
                'company_summary': {
                    'id': str(ctx.company.id),
                    'name': ctx.company.name,
                    'legal_name': ctx.company.legal_name,
                    'city': ctx.company.city,
                    'state_name': ctx.company.state_name,
                    'gstin': ctx.company.gstin if not ctx.scope.restrict_gstins else (ctx.scope.allowed_gstins[0] if ctx.scope.allowed_gstins else ''),
                    'pan_masked': ctx.engagement.client_pan_masked,
                },
                'financial_years': fys,
                'actor_context': {
                    'actor_type': 'DELEGATED_CA',
                    'ca_name': ctx.ca_profile.professional_name,
                    'icai_membership_number': ctx.ca_profile.icai_membership_number,
                    'practice_name': ctx.practice.name,
                    'read_only': True,
                },
            },
            status=status.HTTP_200_OK,
        )


class CAClientLedgersAPIView(APIView):
    permission_classes = [IsAuthenticated, IsVerifiedCA]

    def get(self, request, engagement_id):
        fy = request.query_params.get('financial_year')
        try:
            ctx = CADelegatedAccessService.resolve_context(
                request.user,
                engagement_id,
                required_module='ACCOUNTING',
                financial_year=fy,
                ip_address=_client_ip(request),
            )
        except PermissionDenied as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)

        qs = Ledger.objects.filter(company=ctx.company).select_related('group').order_by('name')
        search = (request.query_params.get('search') or '').strip()
        if search:
            qs = qs.filter(Q(name__icontains=search) | Q(group__name__icontains=search))
        if not ctx.scope.can_view_banking:
            qs = qs.exclude(group__name__icontains='Bank')

        rows = [
            {
                'id': str(l.id),
                'name': l.name,
                'group': l.group.name if l.group else '',
                'nature': l.group.nature if l.group else '',
                'opening_balance': str(l.opening_balance),
                'opening_balance_type': l.opening_balance_type,
                'current_balance': str(l.current_balance),
                'gstin': l.gstin,
            }
            for l in qs[:250]
        ]
        return Response({'count': qs.count(), 'results': rows}, status=status.HTTP_200_OK)


class CAClientTrialBalanceAPIView(APIView):
    permission_classes = [IsAuthenticated, IsVerifiedCA]

    def get(self, request, engagement_id):
        fy = request.query_params.get('financial_year')
        try:
            ctx = CADelegatedAccessService.resolve_context(
                request.user,
                engagement_id,
                required_module='ACCOUNTING',
                financial_year=fy,
                ip_address=_client_ip(request),
            )
        except PermissionDenied as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)

        from_date = request.query_params.get('from_date')
        to_date = request.query_params.get('to_date')
        if fy and not (from_date or to_date):
            from_date, to_date = _resolve_fy_dates(ctx.company, fy)

        report = ReportService.generate_trial_balance(
            ctx.company,
            from_date=from_date,
            to_date=to_date,
            auto_reconcile=False,
        )
        return Response(report, status=status.HTTP_200_OK)


class CAClientFinancialStatementsAPIView(APIView):
    """Derives P&L and Balance Sheet directly from authoritative ReportService.generate_trial_balance."""

    permission_classes = [IsAuthenticated, IsVerifiedCA]

    def get(self, request, engagement_id):
        fy = request.query_params.get('financial_year')
        try:
            ctx = CADelegatedAccessService.resolve_context(
                request.user,
                engagement_id,
                required_module='ACCOUNTING',
                financial_year=fy,
                ip_address=_client_ip(request),
            )
        except PermissionDenied as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)

        from_date = request.query_params.get('from_date')
        to_date = request.query_params.get('to_date')
        if fy and not (from_date or to_date):
            from_date, to_date = _resolve_fy_dates(ctx.company, fy)

        tb = ReportService.generate_trial_balance(
            ctx.company,
            from_date=from_date,
            to_date=to_date,
            auto_reconcile=False,
        )

        income_items, expense_items = [], []
        asset_items, liability_items, equity_items = [], [], []
        total_income = Decimal('0.00')
        total_expense = Decimal('0.00')

        for row in tb.get('trial_balance', []):
            nature = (row.get('nature') or '').upper()
            dr = Decimal(str(row.get('closing_debit') or row.get('debit') or '0'))
            cr = Decimal(str(row.get('closing_credit') or row.get('credit') or '0'))
            net_cr = cr - dr
            net_dr = dr - cr

            if nature == 'INCOME':
                income_items.append({'ledger': row.get('ledger_name'), 'amount': str(net_cr)})
                total_income += net_cr
            elif nature == 'EXPENSE':
                expense_items.append({'ledger': row.get('ledger_name'), 'amount': str(net_dr)})
                total_expense += net_dr
            elif nature == 'ASSET':
                asset_items.append({'ledger': row.get('ledger_name'), 'amount': str(net_dr)})
            elif nature == 'LIABILITY':
                liability_items.append({'ledger': row.get('ledger_name'), 'amount': str(net_cr)})
            elif nature == 'EQUITY':
                equity_items.append({'ledger': row.get('ledger_name'), 'amount': str(net_cr)})

        return Response(
            {
                'profit_and_loss': {
                    'total_income': str(total_income),
                    'total_expense': str(total_expense),
                    'net_profit': str(total_income - total_expense),
                    'income_items': income_items,
                    'expense_items': expense_items,
                },
                'balance_sheet': {
                    'assets': asset_items,
                    'liabilities': liability_items,
                    'equity': equity_items,
                },
            },
            status=status.HTTP_200_OK,
        )


class CAClientVouchersAPIView(APIView):
    """Read-only voucher listing; mutations are strictly blocked."""

    permission_classes = [IsAuthenticated, IsVerifiedCA]

    def get(self, request, engagement_id):
        fy = request.query_params.get('financial_year')
        try:
            ctx = CADelegatedAccessService.resolve_context(
                request.user,
                engagement_id,
                required_module='ACCOUNTING',
                financial_year=fy,
                ip_address=_client_ip(request),
            )
        except PermissionDenied as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)

        qs = (
            Voucher.objects.filter(company=ctx.company)
            .select_related('party_ledger')
            .defer('attachment_data', 'attachment_mime')
            .order_by('-voucher_date', '-created_at')
        )
        v_type = (request.query_params.get('voucher_type') or '').strip()
        if v_type:
            qs = qs.filter(voucher_type=v_type)
        search = (request.query_params.get('search') or '').strip()
        if search:
            qs = qs.filter(Q(voucher_number__icontains=search) | Q(narration__icontains=search))

        try:
            page = max(1, int(request.query_params.get('page', 1)))
            page_size = min(100, max(1, int(request.query_params.get('page_size', 25))))
        except (TypeError, ValueError):
            page, page_size = 1, 25

        total = qs.count()
        start = (page - 1) * page_size
        items = qs[start : start + page_size]

        results = [
            {
                'id': str(v.id),
                'voucher_number': v.voucher_number,
                'voucher_type': v.voucher_type,
                'voucher_date': v.voucher_date.isoformat() if v.voucher_date else None,
                'party_name': v.party_ledger.name if v.party_ledger else '',
                'total_amount': str(v.total_amount),
                'status': v.status,
                'narration': v.narration,
            }
            for v in items
        ]
        return Response({'count': total, 'page': page, 'page_size': page_size, 'results': results}, status=status.HTTP_200_OK)

    def post(self, request, engagement_id):
        try:
            CADelegatedAccessService.resolve_context(
                request.user,
                engagement_id,
                required_action='WRITE_VOUCHER',
                ip_address=_client_ip(request),
            )
        except PermissionDenied as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)
        return Response({'detail': 'Read-only access.'}, status=status.HTTP_403_FORBIDDEN)


class CAClientVoucherDetailAPIView(APIView):
    permission_classes = [IsAuthenticated, IsVerifiedCA]

    def get(self, request, engagement_id, voucher_id):
        try:
            ctx = CADelegatedAccessService.resolve_context(
                request.user,
                engagement_id,
                required_module='ACCOUNTING',
                ip_address=_client_ip(request),
            )
        except PermissionDenied as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)

        voucher = (
            Voucher.objects.filter(id=voucher_id, company=ctx.company)
            .select_related('party_ledger')
            .prefetch_related('entries__ledger', 'items__product')
            .defer('attachment_data')
            .first()
        )
        if not voucher:
            return Response({'detail': 'Voucher not found.'}, status=status.HTTP_404_NOT_FOUND)

        return Response(
            {
                'id': str(voucher.id),
                'voucher_number': voucher.voucher_number,
                'voucher_type': voucher.voucher_type,
                'voucher_date': voucher.voucher_date.isoformat() if voucher.voucher_date else None,
                'party_name': voucher.party_ledger.name if voucher.party_ledger else '',
                'total_amount': str(voucher.total_amount),
                'status': voucher.status,
                'narration': voucher.narration,
                'entries': [
                    {
                        'ledger': e.ledger.name if e.ledger else '',
                        'debit_amount': str(e.debit_amount),
                        'credit_amount': str(e.credit_amount),
                    }
                    for e in voucher.entries.all()
                ],
                'items': [
                    {
                        'product': it.product.name if it.product else '',
                        'quantity': str(it.quantity),
                        'rate': str(it.rate),
                        'amount': str(it.amount),
                    }
                    for it in voucher.items.all()
                ],
            },
            status=status.HTTP_200_OK,
        )

    def patch(self, request, engagement_id, voucher_id):
        try:
            CADelegatedAccessService.resolve_context(
                request.user, engagement_id, required_action='WRITE_VOUCHER', ip_address=_client_ip(request)
            )
        except PermissionDenied as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)
        return Response({'detail': 'Read-only access.'}, status=status.HTTP_403_FORBIDDEN)

    def delete(self, request, engagement_id, voucher_id):
        try:
            CADelegatedAccessService.resolve_context(
                request.user, engagement_id, required_action='DELETE_RECORD', ip_address=_client_ip(request)
            )
        except PermissionDenied as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)
        return Response({'detail': 'Read-only access.'}, status=status.HTTP_403_FORBIDDEN)


class CAClientInventoryAPIView(APIView):
    permission_classes = [IsAuthenticated, IsVerifiedCA]

    def get(self, request, engagement_id):
        try:
            ctx = CADelegatedAccessService.resolve_context(
                request.user,
                engagement_id,
                required_module='INVENTORY',
                ip_address=_client_ip(request),
            )
        except PermissionDenied as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)

        products = Product.objects.filter(company=ctx.company).order_by('name')[:250]
        return Response(
            {
                'count': products.count(),
                'results': [
                    {
                        'id': str(p.id),
                        'name': p.name,
                        'sku': getattr(p, 'sku', ''),
                        'hsn_code': getattr(p, 'hsn_code', ''),
                        'current_stock': str(getattr(p, 'current_stock', 0)),
                        'unit': getattr(p, 'unit', ''),
                        'purchase_price': str(getattr(p, 'purchase_price', 0)),
                        'sale_price': str(getattr(p, 'sale_price', 0)),
                    }
                    for p in products
                ],
            },
            status=status.HTTP_200_OK,
        )


class CAClientBankingAPIView(APIView):
    permission_classes = [IsAuthenticated, IsVerifiedCA]

    def get(self, request, engagement_id):
        try:
            ctx = CADelegatedAccessService.resolve_context(
                request.user,
                engagement_id,
                required_module='BANKING',
                ip_address=_client_ip(request),
            )
        except PermissionDenied as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)

        bank_ledgers = Ledger.objects.filter(
            company=ctx.company,
            group__name__icontains='Bank',
        ).select_related('group')
        return Response(
            {
                'bank_accounts': [
                    {
                        'id': str(l.id),
                        'name': l.name,
                        'bank_account_number': l.bank_account_number,
                        'bank_ifsc': l.bank_ifsc,
                        'current_balance': str(l.current_balance),
                    }
                    for l in bank_ledgers
                ]
            },
            status=status.HTTP_200_OK,
        )


class CAClientGSTAPIView(APIView):
    """Scoped GST data view (and preparation readiness); preserves GST-return exception without exposing restricted direct tax."""

    permission_classes = [IsAuthenticated, IsVerifiedCA]

    def get(self, request, engagement_id):
        gstin = request.query_params.get('gstin')
        try:
            ctx = CADelegatedAccessService.resolve_context(
                request.user,
                engagement_id,
                required_module='GST_VIEW',
                gstin=gstin,
                ip_address=_client_ip(request),
            )
        except PermissionDenied as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)

        config = CompanyGSTConfig.objects.filter(company=ctx.company).first()
        filings = GSTFilingRecord.objects.filter(company=ctx.company).order_by('-return_period')[:24]

        start_date = request.query_params.get('start_date')
        end_date = request.query_params.get('end_date')
        gstr_exceptions = None
        if start_date and end_date:
            gstr_exceptions = GSTRReportService.get_return_exceptions(ctx.company, start_date, end_date)

        return Response(
            {
                'company_gstin': ctx.company.gstin if not ctx.scope.restrict_gstins else (ctx.scope.allowed_gstins[0] if ctx.scope.allowed_gstins else ''),
                'allowed_gstins': ctx.scope.allowed_gstins if ctx.scope.restrict_gstins else ([ctx.company.gstin] if ctx.company.gstin else []),
                'can_prepare_gst_returns': ctx.scope.can_prepare_gst_returns,
                'can_submit_gst_returns': ctx.scope.can_submit_gst_returns,
                'gst_config': {
                    'filing_frequency': getattr(config, 'filing_frequency', ''),
                    'gst_type': getattr(config, 'gst_type', ''),
                } if config else None,
                'filings': [
                    {
                        'id': str(f.id),
                        'return_type': f.return_type,
                        'period': f.return_period,
                        'status': f.status,
                    }
                    for f in filings
                ],
                'return_exceptions': gstr_exceptions,
            },
            status=status.HTTP_200_OK,
        )


class CAClientDocumentsAPIView(APIView):
    permission_classes = [IsAuthenticated, IsVerifiedCA]

    def get(self, request, engagement_id):
        category = request.query_params.get('category')
        try:
            ctx = CADelegatedAccessService.resolve_context(
                request.user,
                engagement_id,
                required_module='DOCUMENTS_VIEW',
                document_category=category,
                ip_address=_client_ip(request),
            )
        except PermissionDenied as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)

        qs = (
            Voucher.objects.filter(company=ctx.company)
            .filter(Q(attachment_data__isnull=False) & ~Q(attachment_data=''))
            .defer('attachment_data')
            .order_by('-voucher_date')
        )
        allowed_cats = ctx.scope.allowed_document_categories or []
        docs = []
        for v in qs[:100]:
            doc_cat = _voucher_to_doc_category(v.voucher_type)
            if allowed_cats and doc_cat not in allowed_cats:
                continue
            if category and doc_cat != category:
                continue
            docs.append(
                {
                    'voucher_id': str(v.id),
                    'document_number': v.voucher_number,
                    'document_category': doc_cat,
                    'voucher_date': v.voucher_date.isoformat() if v.voucher_date else None,
                    'mime_type': v.attachment_mime or 'application/octet-stream',
                    'can_download': ctx.scope.can_download_documents,
                }
            )
        return Response({'count': len(docs), 'results': docs}, status=status.HTTP_200_OK)


class CAClientDocumentDownloadAPIView(APIView):
    permission_classes = [IsAuthenticated, IsVerifiedCA]

    def get(self, request, engagement_id, voucher_id):
        voucher = Voucher.objects.filter(id=voucher_id).defer('attachment_data').first()
        doc_cat = _voucher_to_doc_category(voucher.voucher_type) if voucher else None
        try:
            ctx = CADelegatedAccessService.resolve_context(
                request.user,
                engagement_id,
                required_module='DOCUMENTS_DOWNLOAD',
                document_category=doc_cat,
                ip_address=_client_ip(request),
            )
        except PermissionDenied as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)

        if not voucher or voucher.company_id != ctx.company.id or not voucher.attachment_data:
            return Response({'detail': 'Document not found or outside authorized company.'}, status=status.HTTP_404_NOT_FOUND)

        CAEngagementAuditLog.objects.create(
            actor=request.user,
            actor_type='CA',
            practice=ctx.practice,
            company=ctx.company,
            engagement=ctx.engagement,
            action='DOCUMENT_ACCESSED',
            scope_summary={'voucher_id': str(voucher.id), 'document_category': doc_cat},
            ip_address=_client_ip(request),
        )

        raw_b64 = voucher.attachment_data
        if ',' in raw_b64:
            raw_b64 = raw_b64.split(',', 1)[1]
        content = base64.b64decode(raw_b64)
        resp = HttpResponse(content, content_type=voucher.attachment_mime or 'application/octet-stream')
        resp['Content-Disposition'] = f'attachment; filename="{voucher.voucher_number or voucher.id}"'
        return resp
