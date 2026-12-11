from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.accounts.permissions import user_has_company_roles
from apps.ca_practice.engagement_services import CADelegatedAccessService
from apps.ca_practice.services import CAStatusService
from apps.ca_practice.workflow_models import (
    CAClientDocumentRequest,
    CAClientGroup,
    CAReminderPreference,
    CAWorkItem,
)
from apps.notifications.models import Notification


class CANotificationService:
    """Idempotent CA notification dispatcher backed by apps.notifications.Notification."""

    @staticmethod
    def send_idempotent(
        *,
        user,
        event_type: str,
        event_key: str,
        title: str,
        message: str,
        company=None,
        severity: str = 'info',
        link: str = '/ca',
    ):
        if not user:
            return None
        existing = Notification.objects.filter(user=user, event_key=event_key).first()
        if existing:
            return existing
        try:
            return Notification.objects.create(
                user=user,
                company=company,
                event_type=event_type,
                event_key=event_key,
                severity=severity,
                category='ca_practice',
                title=title,
                message=message,
                link=link,
            )
        except IntegrityError:
            return Notification.objects.filter(user=user, event_key=event_key).first()


class CAWorkflowService:
    """Handles CA work items, document requests, client uploads, and CA review."""

    @staticmethod
    @transaction.atomic
    def create_document_request(ca_user, engagement_id, data: dict) -> CAClientDocumentRequest:
        ctx = CADelegatedAccessService.resolve_context(ca_user, engagement_id)
        doc_req = CAClientDocumentRequest.objects.create(
            engagement=ctx.engagement,
            company=ctx.company,
            title=data.get('title', 'Supporting Document Request'),
            category=data.get('category', 'OTHER'),
            financial_year=data.get('financial_year', ''),
            instructions=data.get('instructions', ''),
            requested_by=ca_user,
        )
        owner_uc = ctx.company.users.filter(role='OWNER').select_related('user').first()
        if owner_uc:
            CANotificationService.send_idempotent(
                user=owner_uc.user,
                company=ctx.company,
                event_type='CA_DOCUMENT_REQUESTED',
                event_key=f'ca_doc_req:{doc_req.id}',
                title=f'CA Document Request: {doc_req.title}',
                message=f'{ctx.practice.name} requested "{doc_req.title}" for {ctx.company.name}.',
                link='/settings/tax-approvals',
            )
        return doc_req

    @staticmethod
    @transaction.atomic
    def upload_requested_document(client_user, request_id, uploaded_file) -> CAClientDocumentRequest:
        doc_req = CAClientDocumentRequest.objects.select_for_update().select_related('company', 'engagement').get(id=request_id)
        if not user_has_company_roles(client_user, doc_req.company, ['OWNER', 'ADMIN', 'ACCOUNTANT']):
            raise PermissionDenied("You are not authorized to upload documents for this company.")
        if not uploaded_file:
            raise ValidationError("A document file is required.")

        doc_req.uploaded_file = uploaded_file
        doc_req.uploaded_by = client_user
        doc_req.uploaded_at = timezone.now()
        doc_req.status = 'UPLOADED'
        doc_req.save()

        if doc_req.requested_by:
            CANotificationService.send_idempotent(
                user=doc_req.requested_by,
                company=doc_req.company,
                event_type='CA_DOCUMENT_UPLOADED',
                event_key=f'ca_doc_upload:{doc_req.id}:{doc_req.uploaded_at.isoformat()}',
                title=f'Client Uploaded: {doc_req.title}',
                message=f'{doc_req.company.name} uploaded "{doc_req.title}".',
                link='/ca/work',
            )
        return doc_req

    @staticmethod
    @transaction.atomic
    def review_document_request(ca_user, request_id, *, decision: str, note: str = '') -> CAClientDocumentRequest:
        doc_req = CAClientDocumentRequest.objects.select_for_update().get(id=request_id)
        CADelegatedAccessService.resolve_context(ca_user, doc_req.engagement_id)
        if decision not in ('ACCEPTED', 'REJECTED', 'RE_REQUESTED'):
            raise ValidationError("Decision must be ACCEPTED, REJECTED, or RE_REQUESTED.")
        doc_req.status = decision
        doc_req.review_note = note
        doc_req.save(update_fields=['status', 'review_note', 'updated_at'])
        return doc_req
