import logging
from django.conf import settings
from django.http import HttpResponse
from django.utils import timezone
from django.db.models import Case, When, Value, IntegerField

from rest_framework import status
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import user_has_company_roles
from apps.companies.models import Company, UserCompany
from .models import (
    PushSubscription,
    Notification,
    NotificationPreference,
    SecureInvoiceAccessToken,
    EmailDeliveryLog,
)

logger = logging.getLogger(__name__)


def _resolve_authorized_company(request):
    """
    Strictly resolves the target company from X-Company-ID or ?company_id.
    Never falls back to another tenant when an explicit company_id is supplied:
    - Invalid UUID or header/query mismatch -> 400 Bad Request
    - Unauthorized / inactive company -> 403 Forbidden
    - Unknown company UUID -> 404 Not Found
    When omitted, resolves the caller's default active membership.
    """
    import uuid as _uuid

    header_cid = (request.headers.get('X-Company-ID') or '').strip()
    query_cid = (request.query_params.get('company_id') or '').strip()
    if header_cid and query_cid and header_cid != query_cid:
        return None, Response(
            {"success": False, "error": "Conflicting company identifiers in X-Company-ID header and company_id query parameter."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    company_id = header_cid or query_cid
    if company_id:
        try:
            parsed_id = _uuid.UUID(str(company_id))
        except (ValueError, TypeError, AttributeError):
            return None, Response(
                {"success": False, "error": "Invalid company ID format."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        uc = (
            UserCompany.objects
            .filter(user=request.user, company_id=parsed_id, company__is_active=True)
            .select_related('company')
            .first()
        )
        if uc:
            return uc.company, None

        if Company.objects.filter(id=parsed_id).exists():
            logger.warning("Notification tenant access denied (user_id=%s requested_company_id=%s)", request.user.pk, parsed_id)
            return None, Response(
                {"success": False, "error": "Permission denied: You do not belong to the requested company."},
                status=status.HTTP_403_FORBIDDEN,
            )
        return None, Response(
            {"success": False, "error": "Company not found."},
            status=status.HTTP_404_NOT_FOUND,
        )

    uc = (
        UserCompany.objects
        .filter(user=request.user, company__is_active=True)
        .select_related('company')
        .order_by('id')
        .first()
    )
    if not uc:
        logger.warning("Notification tenant access denied (user_id=%s reason=no_active_membership)", request.user.pk)
        return None, Response(
            {"success": False, "error": "No company associated with this account."},
            status=status.HTTP_400_BAD_REQUEST,
        )
    return uc.company, None


def _get_target_company(request):
    """Backward-compatible wrapper returning company or None for internal callers."""
    company, _ = _resolve_authorized_company(request)
    return company


# =============================================================================
# Push & In-App Notifications
# =============================================================================

class PushSubscriptionAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        import re
        sub_info = request.data
        endpoint = sub_info.get('endpoint')
        keys = sub_info.get('keys', {})
        p256dh = keys.get('p256dh')
        auth = keys.get('auth')

        if (not isinstance(endpoint, str) or not endpoint.startswith('https://') or len(endpoint) > 500
                or not isinstance(p256dh, str) or not re.fullmatch(r'[A-Za-z0-9_-]{40,120}', p256dh)
                or not isinstance(auth, str) or not re.fullmatch(r'[A-Za-z0-9_-]{16,80}', auth)):
            return Response({'error': 'Invalid subscription info'}, status=status.HTTP_400_BAD_REQUEST)

        sub, created = PushSubscription.objects.update_or_create(
            user=request.user,
            endpoint=endpoint,
            defaults={'p256dh': p256dh, 'auth': auth, 'is_active': True}
        )
        return Response({'success': True, 'created': created})

    def delete(self, request):
        endpoint = request.data.get('endpoint')
        if not endpoint:
            return Response({'error': 'endpoint is required'}, status=status.HTTP_400_BAD_REQUEST)
        PushSubscription.objects.filter(user=request.user, endpoint=endpoint).update(is_active=False)
        return Response({'success': True})


class NotificationListAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        company, err_resp = _resolve_authorized_company(request)
        if err_resp:
            return err_resp
        base = Notification.objects.filter(user=request.user, company=company).select_related('company')
        try:
            page = max(1, int(request.query_params.get('page', 1)))
        except (TypeError, ValueError):
            page = 1
        try:
            page_size = min(max(int(request.query_params.get('page_size', 30)), 1), 100)
        except (TypeError, ValueError):
            page_size = 30
        total = base.count()
        unread_count = base.filter(is_read=False, dismissed_at__isnull=True).count()
        notifs = base.order_by(
            Case(When(dismissed_at__isnull=True, then=Value(0)), default=Value(1), output_field=IntegerField()),
            Case(When(resolved_at__isnull=True, then=Value(0)), default=Value(1), output_field=IntegerField()),
            Case(When(severity='critical', then=Value(0)), When(severity='warning', then=Value(1)), default=Value(2), output_field=IntegerField()),
            '-created_at', '-id',
        )[(page - 1) * page_size:page * page_size]
        data = [{
            'id': n.id,
            'company_id': str(n.company_id),
            'company_name': n.company.name,
            'event_type': n.event_type,
            'severity': n.severity,
            'category': n.category,
            'related_object_type': n.related_object_type,
            'related_object_id': n.related_object_id,
            'title': n.title,
            'message': n.message,
            'link': n.link if isinstance(n.link, str) and n.link.startswith('/') and not n.link.startswith('//') and '\\' not in n.link else '/dashboard',
            'is_read': n.is_read,
            'read_at': n.read_at.isoformat() if n.read_at else None,
            'resolved_at': n.resolved_at.isoformat() if n.resolved_at else None,
            'dismissed_at': n.dismissed_at.isoformat() if n.dismissed_at else None,
            'push_status': n.push_status,
            'created_at': n.created_at.isoformat(),
        } for n in notifs]
        return Response({'count': total, 'unread_count': unread_count, 'page': page, 'page_size': page_size, 'results': data})


class NotificationMarkReadAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk=None):
        company, err_resp = _resolve_authorized_company(request)
        if err_resp:
            return err_resp
        now = timezone.now()
        if pk:
            updated = Notification.objects.filter(user=request.user, company=company, id=pk).update(is_read=True, read_at=now)
            if not updated:
                logger.warning("Notification object access denied (user_id=%s company_id=%s notification_id=%s action=mark_read)", request.user.pk, company.pk, pk)
                return Response({'error': 'Notification not found'}, status=status.HTTP_404_NOT_FOUND)
        else:
            Notification.objects.filter(user=request.user, company=company, is_read=False).update(is_read=True, read_at=now)
        return Response({'success': True})


class NotificationLifecycleAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk, action):
        company, err_resp = _resolve_authorized_company(request)
        if err_resp:
            return err_resp
        notification = Notification.objects.filter(pk=pk, user=request.user, company=company).first()
        if not notification:
            logger.warning("Notification object access denied (user_id=%s company_id=%s notification_id=%s action=%s)", request.user.pk, company.pk, pk, action)
            return Response({'error': 'Notification not found'}, status=status.HTTP_404_NOT_FOUND)
        now = timezone.now()
        if action == 'resolve':
            return Response(
                {'error': 'Resolution is managed by the source system after the underlying issue is fixed.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        elif action == 'dismiss':
            notification.dismissed_at = now
            notification.save(update_fields=['dismissed_at'])
        else:
            return Response({'error': 'Unsupported lifecycle action'}, status=status.HTTP_400_BAD_REQUEST)
        return Response({'success': True})


# =============================================================================
# Company Email Notification Preferences API
# =============================================================================

class NotificationPreferencesAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        company, err_resp = _resolve_authorized_company(request)
        if err_resp:
            return err_resp

        pref, _ = NotificationPreference.objects.get_or_create(company=company)
        return Response({
            "success": True,
            "data": {
                "company_id": str(company.id),
                "send_invoice_email_on_post": pref.send_invoice_email_on_post,
                "attach_invoice_pdf": pref.attach_invoice_pdf,
                "send_payment_receipt_email": pref.send_payment_receipt_email,
                "send_credit_note_email": pref.send_credit_note_email,
                "send_revised_invoice_email": pref.send_revised_invoice_email,
                "send_overdue_reminder_email": pref.send_overdue_reminder_email,
                "updated_at": pref.updated_at.isoformat() if pref.updated_at else None,
                "updated_by": pref.updated_by.email if pref.updated_by else None,
            }
        })

    def patch(self, request):
        company, err_resp = _resolve_authorized_company(request)
        if err_resp:
            return err_resp

        if not user_has_company_roles(request.user, company, ['ADMIN', 'OWNER']):
            return Response({
                "success": False,
                "error": "Only Administrators and Owners can modify notification preferences."
            }, status=status.HTTP_403_FORBIDDEN)

        pref, _ = NotificationPreference.objects.get_or_create(company=company)
        data = request.data

        toggles = [
            'send_invoice_email_on_post',
            'attach_invoice_pdf',
            'send_payment_receipt_email',
            'send_credit_note_email',
            'send_revised_invoice_email',
            'send_overdue_reminder_email',
        ]

        for toggle in toggles:
            if toggle in data:
                val = data[toggle]
                if isinstance(val, str):
                    val = val.lower() in ('true', '1', 'yes')
                setattr(pref, toggle, bool(val))

        pref.updated_by = request.user
        pref.save()

        return Response({
            "success": True,
            "message": "Notification preferences updated successfully.",
            "data": {
                "company_id": str(company.id),
                "send_invoice_email_on_post": pref.send_invoice_email_on_post,
                "attach_invoice_pdf": pref.attach_invoice_pdf,
                "send_payment_receipt_email": pref.send_payment_receipt_email,
                "send_credit_note_email": pref.send_credit_note_email,
                "send_revised_invoice_email": pref.send_revised_invoice_email,
                "send_overdue_reminder_email": pref.send_overdue_reminder_email,
                "updated_at": pref.updated_at.isoformat(),
                "updated_by": request.user.email,
            }
        })


def _apply_invoice_security_headers(response):
    """Enforces strict caching, referrer, and framing controls to prevent token leakage."""
    response['Cache-Control'] = 'no-store, no-cache, must-revalidate, private'
    response['Pragma'] = 'no-cache'
    response['Expires'] = '0'
    response['Referrer-Policy'] = 'no-referrer'
    response['X-Content-Type-Options'] = 'nosniff'
    response['X-Frame-Options'] = 'DENY'
    return response


# =============================================================================
# Secure Public Invoice View & Download API (IDOR Protected)
# =============================================================================

class SecureInvoicePublicView(APIView):
    """
    Public, cryptographically tokenized endpoint for viewing/downloading invoices.
    IDOR-safe: completely eliminates predictable ID traversal.
    Minimizes PII exposure by withholding personal buyer phone and email.
    """
    permission_classes = [AllowAny]

    def get(self, request):
        # Support token via header or query parameter
        token = request.headers.get('X-Invoice-Token') or request.query_params.get('token')
        if not token:
            return _apply_invoice_security_headers(
                Response({"success": False, "error": "Access token is required."}, status=status.HTTP_400_BAD_REQUEST)
            )

        access_token = (
            SecureInvoiceAccessToken.objects
            .select_related('voucher__company', 'voucher__party_ledger')
            .filter(token=token)
            .first()
        )

        if not access_token or access_token.is_revoked:
            return _apply_invoice_security_headers(
                Response(
                    {"success": False, "error": "Invoice access link is invalid or has been revoked."},
                    status=status.HTTP_404_NOT_FOUND
                )
            )

        if not access_token.is_valid():
            return _apply_invoice_security_headers(
                Response(
                    {"success": False, "error": "This invoice access link has expired."},
                    status=status.HTTP_410_GONE
                )
            )

        # Record access forensics safely
        client_ip = request.META.get('HTTP_X_FORWARDED_FOR', '').split(',')[0].strip() or request.META.get('REMOTE_ADDR')
        user_agent = (request.META.get('HTTP_USER_AGENT') or '')[:500]

        access_token.view_count += 1
        access_token.last_accessed_at = timezone.now()
        access_token.last_accessed_ip = client_ip if client_ip and len(client_ip) <= 45 else None
        access_token.user_agent = user_agent
        access_token.save(update_fields=['view_count', 'last_accessed_at', 'last_accessed_ip', 'user_agent'])

        voucher = access_token.voucher
        company = voucher.company
        party = voucher.party_ledger

        # Stream PDF if requested
        if request.query_params.get('format') == 'pdf':
            from apps.accounting.services.invoice_pdf_service import InvoicePDFService
            pdf_bytes = InvoicePDFService.generate_invoice_pdf(voucher)
            clean_inv_no = str(voucher.voucher_number).replace('/', '_').replace('-', '_')
            filename = f"Invoice_{clean_inv_no}.pdf"
            response = HttpResponse(pdf_bytes, content_type='application/pdf')
            response['Content-Disposition'] = f'inline; filename="{filename}"'
            return _apply_invoice_security_headers(response)

        # Return structured invoice payload (minimizing buyer PII disclosure)
        items = list(voucher.items.all()) if hasattr(voucher, 'items') else []
        taxable_amt = sum(getattr(i, 'taxable_amount', 0) for i in items) if items else voucher.total_amount
        cgst_amt = sum(getattr(i, 'cgst_amount', 0) for i in items) if items else 0
        sgst_amt = sum(getattr(i, 'sgst_amount', 0) for i in items) if items else 0
        igst_amt = sum(getattr(i, 'igst_amount', 0) for i in items) if items else 0

        res_data = {
            "success": True,
            "data": {
                "invoice_number": voucher.voucher_number,
                "invoice_date": voucher.voucher_date.isoformat() if hasattr(voucher.voucher_date, 'isoformat') else str(voucher.voucher_date),
                "due_date": voucher.due_date.isoformat() if getattr(voucher, 'due_date', None) and hasattr(voucher.due_date, 'isoformat') else None,
                "total_amount": float(voucher.total_amount),
                "taxable_amount": float(taxable_amt),
                "cgst_amount": float(cgst_amt),
                "sgst_amount": float(sgst_amt),
                "igst_amount": float(igst_amt),
                "status": voucher.status,
                "seller": {
                    "name": company.name,
                    "gstin": company.gstin,
                    "address": company.address,
                    "phone": company.phone,
                    "email": company.email,
                },
                "buyer": {
                    "name": voucher.buyer_name or (party.name if party else 'Valued Customer'),
                    "gstin": voucher.buyer_gstin or (party.gstin if party else None),
                    "address": voucher.buyer_address or (party.address if party else None),
                    "state_code": voucher.buyer_state_code or (party.state_code if party else None),
                },
                "items": [
                    {
                        "item_name": item.product.name if getattr(item, 'product', None) else (getattr(item, 'description', '') or "Custom Item"),
                        "quantity": float(item.quantity),
                        "unit_price": float(getattr(item, 'rate', 0)),
                        "total_amount": float(item.total_amount),
                    }
                    for item in items
                ],
            }
        }
        response = Response(res_data)
        return _apply_invoice_security_headers(response)


# =============================================================================
# Delivery Logs Inspection & Manual Retry API (RBAC Protected: OWNER / ADMIN)
# =============================================================================

class EmailDeliveryLogListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        company, err_resp = _resolve_authorized_company(request)
        if err_resp:
            return err_resp

        # Enforce strict RBAC: Only OWNER and ADMIN can inspect company email delivery logs
        if not user_has_company_roles(request.user, company, ['OWNER', 'ADMIN']):
            return Response(
                {"success": False, "error": "Permission denied: Only company Owners and Administrators can inspect notification logs."},
                status=status.HTTP_403_FORBIDDEN
            )

        logs = EmailDeliveryLog.objects.filter(company=company)[:50]
        data = [
            {
                "id": str(log.id),
                "recipient_email": log.recipient_email,
                "sender_email": log.sender_email,
                "subject": log.subject,
                "email_type": log.email_type,
                "status": log.status,
                "attempts": log.attempts,
                "provider_message_id": log.provider_message_id,
                "reconciliation_notes": log.reconciliation_notes,
                "sent_at": log.sent_at.isoformat() if log.sent_at else None,
                "created_at": log.created_at.isoformat(),
                "error_message": (log.error_message or '')[:200],  # Sanitize to prevent credential/trace exposure
            }
            for log in logs
        ]
        return Response({"success": True, "data": data})


class EmailDeliveryLogRetryAPIView(APIView):
    """
    Manual authorized retry endpoint for failed or retry-pending email deliveries.
    Strictly restricted to company OWNER and ADMIN roles.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, log_id):
        company, err_resp = _resolve_authorized_company(request)
        if err_resp:
            return err_resp

        if not user_has_company_roles(request.user, company, ['OWNER', 'ADMIN']):
            return Response(
                {"success": False, "error": "Permission denied: Only company Owners and Administrators can trigger delivery retries."},
                status=status.HTTP_403_FORBIDDEN
            )

        log = EmailDeliveryLog.objects.filter(id=log_id, company=company).first()
        if not log:
            return Response({"success": False, "error": "Delivery log entry not found."}, status=status.HTTP_404_NOT_FOUND)

        if log.status in ('SENT', 'DELIVERY_ACCEPTED'):
            return Response({"success": False, "error": "This message has already been successfully delivered."}, status=status.HTTP_400_BAD_REQUEST)

        # Reset log status and retry
        log.status = 'PENDING'
        log.attempts = 0
        log.claim_token = None
        log.claim_expires_at = None
        log.error_message = None
        log.reconciliation_notes = f"Manually retried by {request.user.email} at {timezone.now().isoformat()}"
        log.save()

        # If there is a corresponding outbox event, reset and re-dispatch it
        from apps.notifications.models import TransactionalOutboxEvent
        from apps.notifications.outbox_service import OutboxService

        if log.idempotency_key:
            outbox_ev = TransactionalOutboxEvent.objects.filter(idempotency_key=log.idempotency_key).first()
            if outbox_ev:
                outbox_ev.status = 'PENDING'
                outbox_ev.retry_count = 0
                outbox_ev.claim_token = None
                outbox_ev.lease_expires_at = None
                outbox_ev.next_retry_at = timezone.now()
                outbox_ev.save()
                OutboxService.dispatch_outbox_event_async(outbox_ev.id)
                return Response({
                    "success": True,
                    "message": "Outbox event and delivery retry dispatched successfully."
                }, status=status.HTTP_200_OK)

        return Response({
            "success": True,
            "message": "Delivery log status reset to PENDING for retry."
        }, status=status.HTTP_200_OK)
