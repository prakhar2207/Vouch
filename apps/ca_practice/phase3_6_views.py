from datetime import date, timedelta
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import user_has_company_roles
from apps.ca_practice.compliance_models import ComplianceObligation, ComplianceRuleVersion
from apps.ca_practice.compliance_services import ComplianceEngineService, ComplianceRuleRegistryService
from apps.ca_practice.engagement_services import CADelegatedAccessService
from apps.ca_practice.models import CAPractice
from apps.ca_practice.permissions import IsVerifiedCA
from apps.ca_practice.services import CAStatusService
from apps.ca_practice.tax_models import TaxAdjustment, TaxWorkspace
from apps.ca_practice.tax_services import CARestrictedTaxAccessService, TaxWorkspaceService
from apps.ca_practice.workflow_models import (
    CAClientDocumentRequest,
    CAClientGroup,
    CAReminderPreference,
    CAWorkItem,
)
from apps.ca_practice.workflow_services import CAWorkflowService
from apps.companies.models import UserCompany


class CADashboardSummaryAPIView(APIView):
    """Real-data consolidated CA Practice Dashboard aggregates (zero fake counts)."""

    permission_classes = [IsAuthenticated, IsVerifiedCA]

    def get(self, request):
        engagements = CADelegatedAccessService.get_authorized_engagements_queryset(request.user)
        eng_ids = list(engagements.values_list('id', flat=True))
        today = timezone.localdate()
        in_30_days = today + timedelta(days=30)

        obligations = ComplianceObligation.objects.filter(engagement_id__in=eng_ids)
        pending_comp = obligations.exclude(task_status='COMPLETED').count()
        overdue_comp = obligations.exclude(task_status='COMPLETED').filter(current_effective_due_date__lt=today).count()
        upcoming_30 = obligations.exclude(task_status='COMPLETED').filter(
            current_effective_due_date__gte=today,
            current_effective_due_date__lte=in_30_days,
        ).count()

        docs_awaited = CAClientDocumentRequest.objects.filter(
            engagement_id__in=eng_ids,
            status__in=['REQUESTED', 'RE_REQUESTED'],
        ).count()

        tax_qs = TaxWorkspace.objects.filter(engagement_id__in=eng_ids)
        tax_in_prep = tax_qs.filter(status__in=['DRAFT', 'PREPARED', 'CA_REVIEWED']).count()
        awaiting_taxpayer = tax_qs.filter(status='AWAITING_TAXPAYER_ACTION').count()
        filed_confirmed = tax_qs.filter(status='FILED_CONFIRMED').count()

        return Response(
            {
                'active_clients_count': len(eng_ids),
                'pending_compliance_count': pending_comp,
                'overdue_compliance_count': overdue_comp,
                'upcoming_30d_deadlines_count': upcoming_30,
                'documents_awaited_count': docs_awaited,
                'tax_under_preparation_count': tax_in_prep,
                'awaiting_taxpayer_action_count': awaiting_taxpayer,
                'filed_confirmed_count': filed_confirmed,
            },
            status=status.HTTP_200_OK,
        )


class CAComplianceRulesAPIView(APIView):
    permission_classes = [IsAuthenticated, IsVerifiedCA]

    def get(self, request):
        if not ComplianceRuleVersion.objects.exists():
            ComplianceRuleRegistryService.sync_default_rules()
        versions = ComplianceRuleVersion.objects.select_related('rule').order_by('rule__category', 'rule__rule_code')
        return Response(
            [
                {
                    'id': str(rv.id),
                    'rule_code': rv.rule.rule_code,
                    'title': rv.rule.title,
                    'category': rv.rule.category,
                    'periodicity': rv.rule.periodicity,
                    'version_number': rv.version_number,
                    'effective_from': rv.effective_from.isoformat(),
                    'official_source': rv.official_source,
                    'verification_status': rv.verification_status,
                }
                for rv in versions
            ],
            status=status.HTTP_200_OK,
        )


class CAComplianceObligationsAPIView(APIView):
    permission_classes = [IsAuthenticated, IsVerifiedCA]

    def get(self, request):
        eng_ids = CADelegatedAccessService.get_authorized_engagements_queryset(request.user).values_list('id', flat=True)
        qs = ComplianceObligation.objects.filter(engagement_id__in=eng_ids).select_related('company', 'engagement').order_by('current_effective_due_date')
        engagement_id = request.query_params.get('engagement_id')
        if engagement_id:
            qs = qs.filter(engagement_id=engagement_id)
        return Response(
            [
                {
                    'id': str(o.id),
                    'engagement_id': str(o.engagement_id),
                    'company_name': o.company.name,
                    'compliance_code': o.compliance_code,
                    'title': o.title,
                    'gstin': o.gstin,
                    'financial_year': o.financial_year,
                    'tax_year': o.tax_year,
                    'reporting_period': o.reporting_period,
                    'applicability': o.applicability,
                    'original_due_date': o.original_due_date.isoformat() if o.original_due_date else None,
                    'current_effective_due_date': o.current_effective_due_date.isoformat() if o.current_effective_due_date else None,
                    'internal_target_date': o.internal_target_date.isoformat() if o.internal_target_date else None,
                    'official_source': o.official_source,
                    'task_status': o.task_status,
                    'filing_status': o.filing_status,
                }
                for o in qs[:200]
            ],
            status=status.HTTP_200_OK,
        )

    def post(self, request):
        engagement_id = request.data.get('engagement_id')
        if not engagement_id:
            return Response({'detail': 'engagement_id is required.'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            ctx = CADelegatedAccessService.resolve_context(request.user, engagement_id)
        except PermissionDenied as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)

        obs = ComplianceEngineService.generate_obligations_for_engagement(
            ctx.engagement,
            financial_year=request.data.get('financial_year', '2026-27'),
            tax_year=request.data.get('tax_year', '2026-27'),
            period_month=request.data.get('period_month', '2026-04'),
        )
        return Response({'generated_count': len(obs)}, status=status.HTTP_201_CREATED)


class CAComplianceObligationDetailAPIView(APIView):
    permission_classes = [IsAuthenticated, IsVerifiedCA]

    def patch(self, request, obligation_id):
        ob = get_object_or_404(ComplianceObligation, id=obligation_id)
        try:
            CADelegatedAccessService.resolve_context(request.user, ob.engagement_id)
        except PermissionDenied as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)

        if 'internal_target_date' in request.data:
            ob.internal_target_date = request.data['internal_target_date'] or None
        if 'task_status' in request.data:
            ob.task_status = request.data['task_status']
        ob.save()
        return Response(
            {
                'id': str(ob.id),
                'original_due_date': ob.original_due_date.isoformat() if ob.original_due_date else None,
                'current_effective_due_date': ob.current_effective_due_date.isoformat() if ob.current_effective_due_date else None,
                'internal_target_date': ob.internal_target_date.isoformat() if ob.internal_target_date else None,
                'task_status': ob.task_status,
            },
            status=status.HTTP_200_OK,
        )


class CAComplianceExtendAPIView(APIView):
    permission_classes = [IsAuthenticated, IsVerifiedCA]

    def post(self, request, obligation_id):
        ob = get_object_or_404(ComplianceObligation, id=obligation_id)
        try:
            CADelegatedAccessService.resolve_context(request.user, ob.engagement_id)
        except PermissionDenied as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)

        new_due_str = request.data.get('new_effective_due_date')
        if not new_due_str:
            return Response({'detail': 'new_effective_due_date is required.'}, status=status.HTTP_400_BAD_REQUEST)
        ext = ComplianceEngineService.apply_deadline_extension(
            ob,
            new_due_date=date.fromisoformat(new_due_str),
            notification_reference=request.data.get('notification_reference', 'Official Notification'),
            official_source=request.data.get('official_source', ob.official_source),
            actor=request.user,
        )
        ob.refresh_from_db()
        return Response(
            {
                'extension_id': str(ext.id),
                'original_due_date': ob.original_due_date.isoformat() if ob.original_due_date else None,
                'current_effective_due_date': ob.current_effective_due_date.isoformat() if ob.current_effective_due_date else None,
            },
            status=status.HTTP_201_CREATED,
        )


class CATaxAuditApplicabilityAPIView(APIView):
    permission_classes = [IsAuthenticated, IsVerifiedCA]

    def get(self, request, engagement_id):
        try:
            ctx = CADelegatedAccessService.resolve_context(request.user, engagement_id, required_module='ACCOUNTING')
        except PermissionDenied as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)
        fy = request.query_params.get('financial_year', '2026-27')
        presumptive = request.query_params.get('presumptive', '').lower() == 'true'
        return Response(
            ComplianceEngineService.evaluate_tax_audit_applicability(
                ctx.company, financial_year=fy, is_presumptive_44ad=presumptive
            ),
            status=status.HTTP_200_OK,
        )


# --- Phase 5: CA-Only Restricted Tax Workspace APIs ---


class CATaxWorkspaceListCreateAPIView(APIView):
    """Strictly CA-only. Business owners & accountants are blocked with 403."""

    permission_classes = [IsAuthenticated, IsVerifiedCA]

    def get(self, request):
        eng_ids = CADelegatedAccessService.get_authorized_engagements_queryset(request.user).values_list('id', flat=True)
        qs = TaxWorkspace.objects.filter(engagement_id__in=eng_ids).select_related('company', 'engagement')
        return Response(
            [
                {
                    'id': str(w.id),
                    'engagement_id': str(w.engagement_id),
                    'company_name': w.company.name,
                    'financial_year': w.financial_year,
                    'tax_year': w.tax_year,
                    'period_regime': w.period_regime,
                    'legal_regime': w.legal_regime,
                    'form_code': w.form_code,
                    'schema_version': w.schema_version,
                    'status': w.status,
                    'current_version': w.current_version,
                }
                for w in qs
            ],
            status=status.HTTP_200_OK,
        )

    def post(self, request):
        engagement_id = request.data.get('engagement_id')
        if not engagement_id:
            return Response({'detail': 'engagement_id is required.'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            ctx = CARestrictedTaxAccessService.resolve_tax_context(request.user, engagement_id)
        except PermissionDenied as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)

        try:
            ws = TaxWorkspaceService.get_or_create_workspace(
                ctx,
                financial_year=request.data.get('financial_year', '2026-27'),
                tax_year=request.data.get('tax_year', '2026-27'),
                requested_form=request.data.get('form_code'),
                period_regime=request.data.get('period_regime'),
            )
        except ValidationError as exc:
            return Response({'detail': exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        return Response(
            {
                'id': str(ws.id),
                'form_code': ws.form_code,
                'period_regime': ws.period_regime,
                'legal_regime': ws.legal_regime,
                'schema_version': ws.schema_version,
                'status': ws.status,
                'current_version': ws.current_version,
            },
            status=status.HTTP_201_CREATED,
        )


class CATaxWorkspaceDetailAPIView(APIView):
    permission_classes = [IsAuthenticated, IsVerifiedCA]

    def get(self, request, workspace_id):
        ws = get_object_or_404(TaxWorkspace.objects.select_related('company', 'engagement'), id=workspace_id)
        try:
            CARestrictedTaxAccessService.resolve_tax_context(request.user, ws.engagement_id)
        except PermissionDenied as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)

        latest_wp = ws.workpapers.first()
        adjustments = [
            {
                'id': str(a.id),
                'clause_code': a.clause_code,
                'description': a.description,
                'original_value': str(a.original_value),
                'adjustment_amount': str(a.adjustment_amount),
                'adjusted_value': str(a.adjusted_value),
                'legal_basis': a.legal_basis,
                'reason': a.reason,
            }
            for a in ws.adjustments.all()
        ]
        filing = ws.filing_records.first()
        return Response(
            {
                'id': str(ws.id),
                'engagement_id': str(ws.engagement_id),
                'company_name': ws.company.name,
                'financial_year': ws.financial_year,
                'tax_year': ws.tax_year,
                'legal_regime': ws.legal_regime,
                'form_code': ws.form_code,
                'schema_version': ws.schema_version,
                'status': ws.status,
                'current_version': ws.current_version,
                'workpaper': {
                    'version_number': latest_wp.version_number,
                    'schedule_data': latest_wp.schedule_data,
                    'source_mappings': latest_wp.source_mappings,
                    'ca_overrides': latest_wp.ca_overrides,
                    'missing_disclosures': latest_wp.missing_disclosures,
                } if latest_wp else None,
                'adjustments': adjustments,
                'filing_status': {
                    'submission_mode': filing.submission_mode if filing else 'LIVE_NOT_CONFIGURED',
                    'status': filing.status if filing else 'NOT_SUBMITTED',
                    'notes': filing.notes if filing else '',
                },
            },
            status=status.HTTP_200_OK,
        )

    def patch(self, request, workspace_id):
        ws = get_object_or_404(TaxWorkspace, id=workspace_id)
        try:
            ctx = CARestrictedTaxAccessService.resolve_tax_context(request.user, ws.engagement_id)
            wp = TaxWorkspaceService.save_workpaper_version(
                ctx,
                ws,
                schedule_data=request.data.get('schedule_data', {}),
                ca_overrides=request.data.get('ca_overrides', {}),
            )
        except PermissionDenied as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except ValidationError as exc:
            return Response({'detail': exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        return Response({'version_number': wp.version_number, 'status': ws.status}, status=status.HTTP_200_OK)


class CATaxAdjustmentCreateAPIView(APIView):
    permission_classes = [IsAuthenticated, IsVerifiedCA]

    def post(self, request, workspace_id):
        ws = get_object_or_404(TaxWorkspace, id=workspace_id)
        try:
            ctx = CARestrictedTaxAccessService.resolve_tax_context(request.user, ws.engagement_id)
        except PermissionDenied as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)
        adj = TaxWorkspaceService.add_tax_adjustment(ctx, ws, request.data)
        return Response(
            {'id': str(adj.id), 'adjusted_value': str(adj.adjusted_value)},
            status=status.HTTP_201_CREATED,
        )


class CATaxFinalizeAPIView(APIView):
    permission_classes = [IsAuthenticated, IsVerifiedCA]

    def post(self, request, workspace_id):
        ws = get_object_or_404(TaxWorkspace, id=workspace_id)
        try:
            ctx = CARestrictedTaxAccessService.resolve_tax_context(
                request.user, ws.engagement_id, require_signing_eligibility=True
            )
            ws = TaxWorkspaceService.finalize_and_sign(
                ctx,
                ws,
                udin=request.data.get('udin', ''),
                notes=request.data.get('notes', ''),
            )
        except PermissionDenied as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except ValidationError as exc:
            return Response({'detail': exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        return Response({'id': str(ws.id), 'status': ws.status}, status=status.HTTP_200_OK)


class OwnerTaxWorkspaceListAPIView(APIView):
    """Owner-side view of tax reports awaiting taxpayer acceptance (read-only summary; cannot edit)."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        owned_cids = UserCompany.objects.filter(user=request.user, role__in=['OWNER', 'ADMIN']).values_list('company_id', flat=True)
        qs = TaxWorkspace.objects.filter(company_id__in=owned_cids).select_related('company')
        return Response(
            [
                {
                    'id': str(w.id),
                    'company_name': w.company.name,
                    'tax_year': w.tax_year,
                    'form_code': w.form_code,
                    'status': w.status,
                }
                for w in qs
            ],
            status=status.HTTP_200_OK,
        )


class OwnerTaxpayerActionAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, workspace_id):
        try:
            ws = TaxWorkspaceService.record_taxpayer_action(
                request.user,
                workspace_id,
                decision=request.data.get('decision', ''),
                comment=request.data.get('comment', ''),
            )
        except TaxWorkspace.DoesNotExist:
            return Response({'detail': 'Tax workspace not found.'}, status=status.HTTP_404_NOT_FOUND)
        except PermissionDenied as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except ValidationError as exc:
            return Response({'detail': exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        return Response({'id': str(ws.id), 'status': ws.status}, status=status.HTTP_200_OK)


# --- Phase 6 & 6B: Work Items, Document Requests, Client Groups & Reminders ---


class CAWorkItemListCreateAPIView(APIView):
    permission_classes = [IsAuthenticated, IsVerifiedCA]

    def get(self, request):
        eng_ids = CADelegatedAccessService.get_authorized_engagements_queryset(request.user).values_list('id', flat=True)
        items = CAWorkItem.objects.filter(engagement_id__in=eng_ids).select_related('engagement__company').order_by('-updated_at')
        return Response(
            [
                {
                    'id': str(i.id),
                    'engagement_id': str(i.engagement_id),
                    'company_name': i.engagement.company.name if i.engagement.company else '',
                    'title': i.title,
                    'status': i.status,
                    'priority': i.priority,
                    'statutory_due_date': i.statutory_due_date.isoformat() if i.statutory_due_date else None,
                    'internal_target_date': i.internal_target_date.isoformat() if i.internal_target_date else None,
                }
                for i in items
            ],
            status=status.HTTP_200_OK,
        )

    def post(self, request):
        engagement_id = request.data.get('engagement_id')
        try:
            ctx = CADelegatedAccessService.resolve_context(request.user, engagement_id)
        except PermissionDenied as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)
        item = CAWorkItem.objects.create(
            practice=ctx.practice,
            engagement=ctx.engagement,
            title=request.data.get('title', 'Compliance Work Item'),
            description=request.data.get('description', ''),
            priority=request.data.get('priority', 'NORMAL'),
            assigned_to=request.user,
            internal_target_date=request.data.get('internal_target_date') or None,
            created_by=request.user,
        )
        return Response({'id': str(item.id), 'status': item.status}, status=status.HTTP_201_CREATED)


class CADocumentRequestListCreateAPIView(APIView):
    permission_classes = [IsAuthenticated, IsVerifiedCA]

    def get(self, request):
        eng_ids = CADelegatedAccessService.get_authorized_engagements_queryset(request.user).values_list('id', flat=True)
        reqs = CAClientDocumentRequest.objects.filter(engagement_id__in=eng_ids).select_related('company').order_by('-created_at')
        return Response(
            [
                {
                    'id': str(r.id),
                    'engagement_id': str(r.engagement_id),
                    'company_name': r.company.name,
                    'title': r.title,
                    'category': r.category,
                    'status': r.status,
                    'has_file': bool(r.uploaded_file),
                }
                for r in reqs
            ],
            status=status.HTTP_200_OK,
        )

    def post(self, request):
        engagement_id = request.data.get('engagement_id')
        try:
            doc_req = CAWorkflowService.create_document_request(request.user, engagement_id, request.data)
        except PermissionDenied as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)
        return Response({'id': str(doc_req.id), 'status': doc_req.status}, status=status.HTTP_201_CREATED)


class CADocumentRequestReviewAPIView(APIView):
    permission_classes = [IsAuthenticated, IsVerifiedCA]

    def post(self, request, request_id):
        try:
            doc_req = CAWorkflowService.review_document_request(
                request.user,
                request_id,
                decision=request.data.get('decision', ''),
                note=request.data.get('note', ''),
            )
        except PermissionDenied as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except ValidationError as exc:
            return Response({'detail': exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        return Response({'id': str(doc_req.id), 'status': doc_req.status}, status=status.HTTP_200_OK)


class OwnerDocumentRequestListAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        cids = UserCompany.objects.filter(user=request.user, role__in=['OWNER', 'ADMIN', 'ACCOUNTANT']).values_list('company_id', flat=True)
        reqs = CAClientDocumentRequest.objects.filter(company_id__in=cids).select_related('company').order_by('-created_at')
        return Response(
            [
                {
                    'id': str(r.id),
                    'company_name': r.company.name,
                    'title': r.title,
                    'category': r.category,
                    'instructions': r.instructions,
                    'status': r.status,
                }
                for r in reqs
            ],
            status=status.HTTP_200_OK,
        )


class OwnerDocumentRequestUploadAPIView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request, request_id):
        try:
            doc_req = CAWorkflowService.upload_requested_document(
                request.user,
                request_id,
                request.FILES.get('file'),
            )
        except CAClientDocumentRequest.DoesNotExist:
            return Response({'detail': 'Document request not found.'}, status=status.HTTP_404_NOT_FOUND)
        except PermissionDenied as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except ValidationError as exc:
            return Response({'detail': exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        return Response({'id': str(doc_req.id), 'status': doc_req.status}, status=status.HTTP_200_OK)


class CAClientGroupListCreateAPIView(APIView):
    permission_classes = [IsAuthenticated, IsVerifiedCA]

    def get(self, request):
        pids = CAStatusService.get_active_memberships(request.user).values_list('practice_id', flat=True)
        groups = CAClientGroup.objects.filter(practice_id__in=pids)
        return Response(
            [
                {
                    'id': str(g.id),
                    'name': g.name,
                    'description': g.description,
                    'clients_count': g.engagements.count(),
                }
                for g in groups
            ],
            status=status.HTTP_200_OK,
        )

    def post(self, request):
        practice_id = request.data.get('practice_id')
        practice = get_object_or_404(CAPractice, id=practice_id)
        if not CAStatusService.is_active_practice_member(request.user, practice):
            return Response({'detail': 'Not an active member of this practice.'}, status=status.HTTP_403_FORBIDDEN)
        group = CAClientGroup.objects.create(
            practice=practice,
            name=request.data.get('name', 'Client Group'),
            description=request.data.get('description', ''),
            created_by=request.user,
        )
        return Response({'id': str(group.id), 'name': group.name}, status=status.HTTP_201_CREATED)


class CAReminderPreferenceAPIView(APIView):
    permission_classes = [IsAuthenticated, IsVerifiedCA]

    def get(self, request):
        pref, _ = CAReminderPreference.objects.get_or_create(
            user=request.user,
            defaults={'reminder_days_before': [30, 15, 7, 3, 1, 0]},
        )
        return Response(
            {
                'reminder_days_before': pref.reminder_days_before,
                'overdue_followup_enabled': pref.overdue_followup_enabled,
                'notify_on_document_upload': pref.notify_on_document_upload,
                'notify_on_deadline_extension': pref.notify_on_deadline_extension,
            },
            status=status.HTTP_200_OK,
        )

    def patch(self, request):
        pref, _ = CAReminderPreference.objects.get_or_create(user=request.user)
        for field in (
            'reminder_days_before',
            'overdue_followup_enabled',
            'notify_on_document_upload',
            'notify_on_deadline_extension',
        ):
            if field in request.data:
                setattr(pref, field, request.data[field])
        pref.save()
        return Response({'reminder_days_before': pref.reminder_days_before}, status=status.HTTP_200_OK)
