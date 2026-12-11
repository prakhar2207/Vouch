import json
import logging
import os
from django.conf import settings
from django.http import HttpResponse, FileResponse, Http404
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from rest_framework import status
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.exceptions import PermissionDenied, NotFound, ValidationError

from apps.accounts.permissions import get_authorized_company, user_has_company_roles
from apps.billing.models import (
    SubscriptionPlan,
    Subscription,
    SubscriptionPeriod,
    PlanChangeHistory,
    PaymentTransaction,
    BillingInvoice,
)
from apps.billing.serializers import (
    SubscriptionPlanSerializer,
    SubscriptionSerializer,
    SubscriptionPeriodSerializer,
    PlanChangeHistorySerializer,
    PaymentTransactionSerializer,
    BillingInvoiceSerializer,
    CheckoutOrderRequestSerializer,
    CheckoutVerifyRequestSerializer,
    CancelSubscriptionRequestSerializer,
    SubscriptionCreateRequestSerializer,
    SubscriptionVerifyRequestSerializer,
    ChangePlanRequestSerializer,
    CompanyActionRequestSerializer,
)
from apps.billing.services.entitlement_service import EntitlementService
from apps.billing.services.subscription_service import SubscriptionService
from apps.billing.services.invoice_service import InvoiceService
from apps.billing.services.razorpay_service import RazorpayAuthError, RazorpayAPIError

logger = logging.getLogger(__name__)


class SubscriptionPlanListView(APIView):
    """
    Public API: List available commercial plans.
    """
    permission_classes = [AllowAny]

    def get(self, request):
        # Ensure full approved plan catalog (annual + monthly + quarterly) and trial_days are synced
        if SubscriptionPlan.objects.count() < 12 or SubscriptionPlan.objects.filter(is_active=True, trial_days=0).exists():
            EntitlementService.sync_default_plans()

        plans = SubscriptionPlan.objects.filter(is_active=True).order_by('tier_order')
        serializer = SubscriptionPlanSerializer(plans, many=True)
        return Response({
            "success": True,
            "plans": serializer.data
        })


class SubscriptionPlanDetailView(APIView):
    """
    Public API: Retrieve a single subscription plan by ID.
    """
    permission_classes = [AllowAny]

    def get(self, request, plan_id):
        try:
            plan = SubscriptionPlan.objects.get(id=plan_id, is_active=True)
        except SubscriptionPlan.DoesNotExist:
            raise NotFound(f"Plan '{plan_id}' does not exist.")

        serializer = SubscriptionPlanSerializer(plan)
        return Response({
            "success": True,
            "plan": serializer.data
        })


class CompanySubscriptionView(APIView):
    """
    Authenticated API: Get current active subscription and entitlements for company workspace.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        company = get_authorized_company(request)
        entitlements = EntitlementService.get_company_entitlements(company.id)
        sub = EntitlementService.get_company_subscription(company.id)
        latest_sub = EntitlementService.get_latest_company_subscription(company.id)

        target_sub = sub or latest_sub
        periods = (
            SubscriptionPeriod.objects.filter(subscription=target_sub).select_related('plan', 'invoice').order_by('-cycle_number')[:24]
            if target_sub else []
        )
        plan_changes = (
            PlanChangeHistory.objects.filter(subscription=target_sub).select_related('from_plan', 'to_plan').order_by('-created_at')[:10]
            if target_sub else []
        )

        # Also provide current daily usage counts
        fast_usage = EntitlementService.get_daily_usage(company.id, "ocr_fast_scans")
        deep_usage = EntitlementService.get_daily_usage(company.id, "ocr_deep_scans")

        return Response({
            "success": True,
            "company_id": str(company.id),
            "company_name": company.name,
            "subscription": SubscriptionSerializer(sub).data if sub else None,
            "latest_subscription": SubscriptionSerializer(latest_sub).data if latest_sub else None,
            "periods": SubscriptionPeriodSerializer(periods, many=True).data,
            "plan_changes": PlanChangeHistorySerializer(plan_changes, many=True).data,
            "entitlements": entitlements,
            "trial_eligible": SubscriptionService.is_company_trial_eligible(company),
            "daily_usage": {
                "ocr_fast_scans": fast_usage,
                "ocr_deep_scans": deep_usage,
            }
        })


class CheckoutCreateOrderAPIView(APIView):
    """
    Authenticated API: Create a Razorpay Order for purchasing a plan subscription.
    Restricted to company Owner or Admin.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = CheckoutOrderRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        company_id = serializer.validated_data.get('company_id')
        company = get_authorized_company(request, company_id=company_id)

        if not user_has_company_roles(request.user, company, ['OWNER', 'ADMIN']):
            raise PermissionDenied("Only company Owners or Admins can purchase subscriptions.")

        plan_id = serializer.validated_data['plan_id']
        try:
            checkout_data = SubscriptionService.create_checkout_order(
                company=company,
                user=request.user,
                plan_id=plan_id
            )
        except RazorpayAuthError as e:
            return Response(
                {"success": False, "error": str(e.detail)},
                status=status.HTTP_401_UNAUTHORIZED
            )
        except RazorpayAPIError as e:
            return Response(
                {"success": False, "error": str(e.detail)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

        return Response({
            "success": True,
            "order_id": checkout_data["order_id"],
            "amount": checkout_data["amount"],
            "currency": checkout_data["currency"],
            "key_id": checkout_data["key_id"],
            "checkout": checkout_data
        }, status=status.HTTP_201_CREATED)


class CheckoutVerifyAPIView(APIView):
    """
    Authenticated API: Verifies Razorpay payment signature and activates the subscription.
    Restricted to company Owner or Admin.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = CheckoutVerifyRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        company_id = serializer.validated_data.get('company_id')
        company = get_authorized_company(request, company_id=company_id)

        if not user_has_company_roles(request.user, company, ['OWNER', 'ADMIN']):
            raise PermissionDenied("Only company Owners or Admins can activate subscriptions.")

        result = SubscriptionService.verify_and_activate_checkout(
            company=company,
            user=request.user,
            razorpay_order_id=serializer.validated_data['razorpay_order_id'],
            razorpay_payment_id=serializer.validated_data['razorpay_payment_id'],
            razorpay_signature=serializer.validated_data['razorpay_signature'],
        )

        return Response(result, status=status.HTTP_200_OK)


class CompanyPaymentsAPIView(APIView):
    """
    Authenticated API: List payment transactions for the authorized company.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        company = get_authorized_company(request)
        txns = PaymentTransaction.objects.filter(company=company).order_by('-created_at')
        serializer = PaymentTransactionSerializer(txns, many=True)
        return Response({
            "success": True,
            "transactions": serializer.data
        })


class CompanyInvoicesAPIView(APIView):
    """
    Authenticated API: List billing tax invoices for the authorized company.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        from apps.accounting.models import Voucher
        company = get_authorized_company(request)
        invoices = list(
            BillingInvoice.objects.filter(company=company).order_by('-invoice_date', '-created_at')
        )
        inv_numbers = [inv.invoice_number for inv in invoices if inv.invoice_number]
        recorded_vouchers_map = {}
        if inv_numbers:
            for vch in (
                Voucher.objects.filter(
                    company=company,
                    voucher_type='PURCHASE',
                    reference_number__in=inv_numbers,
                )
                .exclude(status__in=['CANCELLED', 'REVERSED', 'SUPERSEDED'])
                .only('id', 'voucher_number', 'reference_number')
            ):
                recorded_vouchers_map[vch.reference_number] = vch

        serializer = BillingInvoiceSerializer(
            invoices,
            many=True,
            context={'recorded_vouchers_map': recorded_vouchers_map},
        )
        return Response({
            "success": True,
            "invoices": serializer.data
        })


class RecordInvoiceAsPurchaseAPIView(APIView):
    """
    Authenticated API: Opt-in action to record a paid SriLekh subscription BillingInvoice
    as a PURCHASE expense voucher in the company's accounting books.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, invoice_id):
        from django.core.exceptions import ValidationError as DjangoValidationError
        company = get_authorized_company(request)
        if not user_has_company_roles(request.user, company, ['OWNER', 'ADMIN', 'ACCOUNTANT']):
            raise PermissionDenied("Only company Owners, Admins, or Accountants can record purchase bills.")

        try:
            invoice = BillingInvoice.objects.get(id=invoice_id, company=company)
        except BillingInvoice.DoesNotExist:
            raise NotFound("Invoice not found or not accessible for this company.")

        try:
            voucher, created = InvoiceService.record_invoice_as_purchase_voucher(invoice, request.user)
        except DjangoValidationError as e:
            return Response(
                {"success": False, "error": e.messages[0] if hasattr(e, 'messages') else str(e)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(
            {
                "success": True,
                "already_recorded": not created,
                "voucher_id": str(voucher.id),
                "voucher_number": voucher.voucher_number,
                "message": (
                    f"Recorded as Purchase Bill {voucher.voucher_number}."
                    if created
                    else f"Already recorded as Purchase Bill {voucher.voucher_number}."
                ),
            },
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class InvoiceDownloadAPIView(APIView):
    """
    Authenticated API: Download official PDF for a subscription billing invoice.
    Enforces strict tenant authorization.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request, invoice_id):
        company = get_authorized_company(request)
        try:
            invoice = BillingInvoice.objects.get(id=invoice_id, company=company)
        except BillingInvoice.DoesNotExist:
            raise NotFound("Invoice not found or not accessible for this company.")

        # If PDF exists on disk, stream it; otherwise render on the fly
        file_path = os.path.join(settings.MEDIA_ROOT, invoice.pdf_path) if invoice.pdf_path else None
        if file_path and os.path.exists(file_path):
            response = FileResponse(open(file_path, 'rb'), content_type='application/pdf')
            response['Content-Disposition'] = f'attachment; filename="{invoice.invoice_number}.pdf"'
            return response

        # Re-render on the fly
        pdf_bytes = InvoiceService.render_invoice_pdf(invoice)
        response = HttpResponse(pdf_bytes, content_type='application/pdf')
        response['Content-Disposition'] = f'attachment; filename="{invoice.invoice_number}.pdf"'
        return response


class CancelSubscriptionAPIView(APIView):
    """
    Authenticated API: Cancel company subscription.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = CancelSubscriptionRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        company_id = serializer.validated_data.get('company_id')
        company = get_authorized_company(request, company_id=company_id)

        if not user_has_company_roles(request.user, company, ['OWNER', 'ADMIN']):
            raise PermissionDenied("Only company Owners or Admins can cancel subscriptions.")

        reason = serializer.validated_data.get('reason', '')
        cancel_at_cycle_end = serializer.validated_data.get('cancel_at_cycle_end', True)
        try:
            result = SubscriptionService.cancel_subscription(
                company=company,
                user=request.user,
                reason=reason,
                cancel_at_cycle_end=cancel_at_cycle_end,
            )
        except RazorpayAuthError as e:
            return Response({"success": False, "error": str(e.detail)}, status=status.HTTP_401_UNAUTHORIZED)
        except RazorpayAPIError as e:
            return Response({"success": False, "error": str(e.detail)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        return Response(result, status=status.HTTP_200_OK)


class SubscriptionCreateAPIView(APIView):
    """
    Authenticated API: Creates a real Razorpay Subscription via POST /v1/subscriptions.
    Restricted to company Owner or Admin.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = SubscriptionCreateRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        company_id = serializer.validated_data.get('company_id')
        company = get_authorized_company(request, company_id=company_id)
        if not user_has_company_roles(request.user, company, ['OWNER', 'ADMIN']):
            raise PermissionDenied("Only company Owners or Admins can purchase subscriptions.")

        try:
            checkout_data = SubscriptionService.create_subscription_checkout(
                company=company,
                user=request.user,
                plan_id=serializer.validated_data['plan_id'],
                quantity=serializer.validated_data.get('quantity', 1),
                start_at=serializer.validated_data.get('start_at'),
                start_trial=serializer.validated_data.get('start_trial', False),
                offer_id=serializer.validated_data.get('offer_id') or None,
            )
        except RazorpayAuthError as e:
            return Response({"success": False, "error": str(e.detail)}, status=status.HTTP_401_UNAUTHORIZED)
        except RazorpayAPIError as e:
            return Response({"success": False, "error": str(e.detail)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        return Response({
            "success": True,
            "subscription_id": checkout_data["subscription_id"],
            "local_subscription_id": checkout_data["local_subscription_id"],
            "amount": checkout_data["amount"],
            "currency": checkout_data["currency"],
            "key_id": checkout_data["key_id"],
            "checkout": checkout_data,
        }, status=status.HTTP_201_CREATED)


class SubscriptionVerifyAPIView(APIView):
    """
    Authenticated API: Verifies Razorpay Subscription Checkout callback signature and activates mandate/cycle.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = SubscriptionVerifyRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        company_id = serializer.validated_data.get('company_id')
        company = get_authorized_company(request, company_id=company_id)
        if not user_has_company_roles(request.user, company, ['OWNER', 'ADMIN']):
            raise PermissionDenied("Only company Owners or Admins can verify subscriptions.")

        try:
            result = SubscriptionService.verify_subscription_checkout(
                company=company,
                user=request.user,
                razorpay_subscription_id=serializer.validated_data['razorpay_subscription_id'],
                razorpay_payment_id=serializer.validated_data['razorpay_payment_id'],
                razorpay_signature=serializer.validated_data['razorpay_signature'],
            )
        except RazorpayAuthError as e:
            return Response(
                {"success": False, "verification_pending": True, "error": str(e.detail)},
                status=status.HTTP_401_UNAUTHORIZED,
            )
        except RazorpayAPIError as e:
            return Response(
                {"success": False, "verification_pending": True, "error": str(e.detail)},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        return Response(result, status=status.HTTP_200_OK)


class SubscriptionChangePlanAPIView(APIView):
    """
    Authenticated API: Upgrades, downgrades, or switches billing interval on an active recurring subscription.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = ChangePlanRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        company = get_authorized_company(request, company_id=serializer.validated_data.get('company_id'))
        if not user_has_company_roles(request.user, company, ['OWNER', 'ADMIN']):
            raise PermissionDenied("Only company Owners or Admins can change subscription plans.")

        try:
            result = SubscriptionService.change_subscription_plan(
                company=company,
                user=request.user,
                new_plan_id=serializer.validated_data['new_plan_id'],
                schedule_mode=serializer.validated_data.get('schedule_mode', 'cycle_end'),
                quantity=serializer.validated_data.get('quantity'),
            )
        except RazorpayAuthError as e:
            return Response({"success": False, "error": str(e.detail)}, status=status.HTTP_401_UNAUTHORIZED)
        except RazorpayAPIError as e:
            return Response({"success": False, "error": str(e.detail)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        return Response(result, status=status.HTTP_200_OK)


class SubscriptionCancelPendingChangeAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = CompanyActionRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        company = get_authorized_company(request, company_id=serializer.validated_data.get('company_id'))
        if not user_has_company_roles(request.user, company, ['OWNER', 'ADMIN']):
            raise PermissionDenied("Only company Owners or Admins can manage subscription changes.")

        try:
            result = SubscriptionService.cancel_pending_plan_change(company=company, user=request.user)
        except RazorpayAuthError as e:
            return Response({"success": False, "error": str(e.detail)}, status=status.HTTP_401_UNAUTHORIZED)
        except RazorpayAPIError as e:
            return Response({"success": False, "error": str(e.detail)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        return Response(result, status=status.HTTP_200_OK)


class SubscriptionPauseAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = CompanyActionRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        company = get_authorized_company(request, company_id=serializer.validated_data.get('company_id'))
        if not user_has_company_roles(request.user, company, ['OWNER', 'ADMIN']):
            raise PermissionDenied("Only company Owners or Admins can pause subscriptions.")

        try:
            result = SubscriptionService.pause_subscription(company=company, user=request.user)
        except RazorpayAuthError as e:
            return Response({"success": False, "error": str(e.detail)}, status=status.HTTP_401_UNAUTHORIZED)
        except RazorpayAPIError as e:
            return Response({"success": False, "error": str(e.detail)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        return Response(result, status=status.HTTP_200_OK)


class SubscriptionResumeAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = CompanyActionRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        company = get_authorized_company(request, company_id=serializer.validated_data.get('company_id'))
        if not user_has_company_roles(request.user, company, ['OWNER', 'ADMIN']):
            raise PermissionDenied("Only company Owners or Admins can resume subscriptions.")

        try:
            result = SubscriptionService.resume_subscription(company=company, user=request.user)
        except RazorpayAuthError as e:
            return Response({"success": False, "error": str(e.detail)}, status=status.HTTP_401_UNAUTHORIZED)
        except RazorpayAPIError as e:
            return Response({"success": False, "error": str(e.detail)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        return Response(result, status=status.HTTP_200_OK)


class SubscriptionReconcileAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = CompanyActionRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        company = get_authorized_company(request, company_id=serializer.validated_data.get('company_id'))
        if not user_has_company_roles(request.user, company, ['OWNER', 'ADMIN']):
            raise PermissionDenied("Only company Owners or Admins can reconcile subscriptions.")

        sub = EntitlementService.get_latest_company_subscription(company.id)
        if not sub or not sub.razorpay_subscription_id:
            return Response({"success": True, "reconciled": False, "reason": "no_recurring_subscription"})

        try:
            result = SubscriptionService.reconcile_subscription(sub)
        except RazorpayAuthError as e:
            return Response({"success": False, "error": str(e.detail)}, status=status.HTTP_401_UNAUTHORIZED)
        except RazorpayAPIError as e:
            return Response({"success": False, "error": str(e.detail)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        return Response({"success": True, **result}, status=status.HTTP_200_OK)


@method_decorator(csrf_exempt, name='dispatch')
class RazorpayWebhookAPIView(APIView):
    """
    Public Webhook: Receives and securely verifies Razorpay webhook events.
    Verifies raw body signature and prevents replay attacks.
    """
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        signature = request.headers.get('X-Razorpay-Signature', '')
        raw_body = request.body

        if not signature:
            logger.warning("Webhook received without X-Razorpay-Signature header.")
            return Response(
                {"error": "Missing X-Razorpay-Signature header"},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            payload = json.loads(raw_body.decode('utf-8'))
        except Exception:
            return Response(
                {"error": "Invalid JSON body"},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            header_event_id = request.headers.get('X-Razorpay-Event-Id', '').strip()
            result = SubscriptionService.process_webhook_event(
                event_payload=payload,
                signature=signature,
                raw_body=raw_body,
                header_event_id=header_event_id,
            )
            return Response(result, status=status.HTTP_200_OK)
        except ValidationError as e:
            return Response(
                {"error": str(e.detail if hasattr(e, 'detail') else e)},
                status=status.HTTP_400_BAD_REQUEST
            )
        except Exception as e:
            logger.error(f"Unexpected webhook processing error: {e}", exc_info=True)
            return Response(
                {"error": "Internal processing error"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )
