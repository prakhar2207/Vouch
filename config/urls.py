"""
URL configuration for backend project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import path, include
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from django.conf import settings
from django.conf.urls.static import static
from django.urls import re_path
from django.views.static import serve

from django.http import JsonResponse
from apps.accounting.views import UniversalVoucherAPIView, VoucherDetailAPIView, VoucherAttachmentAPIView
from apps.accounting.ocr_views import OCRExtractAPIView
from apps.analytics.views import InsightsAPIView
from apps.accounting.b2b_views import (
    InwardVoucherInboxView, InwardVoucherDetailView, InwardVoucherAcceptView, InwardVoucherRejectView
)
from apps.accounting.tally_views import TallyExportAPIView
import apps.accounting.fy_views
import apps.accounting.period_views
import apps.accounting.sync_views

def root_health_view(request):
    import os
    commit_sha = os.environ.get('RENDER_GIT_COMMIT') or os.environ.get('GIT_COMMIT') or os.environ.get('VERCEL_GIT_COMMIT_SHA')
    if not commit_sha:
        try:
            import subprocess
            commit_sha = subprocess.check_output(['git', 'rev-parse', '--short', 'HEAD'], stderr=subprocess.DEVNULL).decode('ascii').strip()
        except Exception:
            commit_sha = "unknown"
    else:
        commit_sha = commit_sha[:7]

    return JsonResponse({
        "status": "healthy",
        "service": "SriLekh ERP Backend API",
        "version": "1.0.2",
        "commit": commit_sha if settings.DEBUG else "protected",
        "environment": getattr(settings, "ENVIRONMENT", "production" if not settings.DEBUG else "development"),
        "endpoints": {
            "auth": "/api/v1/auth/",
            "companies": "/api/v1/companies/",
            "accounting": "/api/v1/accounting/",
            "vouchers": "/api/vouchers/",
            "ocr": "/api/ocr/extract/",
            "b2b": "/api/b2b/inbox/",
            "tally_export": "/api/export/tally/xml/",
            "environment": "/api/v1/health/environment/"
        }
    })

def environment_identity_view(request):
    from config.environment_guard import get_environment_identity_metadata
    return JsonResponse(get_environment_identity_metadata(settings))

urlpatterns = [
    path('', root_health_view, name='root_health'),
    path('api/health/', root_health_view, name='api_health'),
    path('api/health/environment/', environment_identity_view, name='api_environment_identity'),
    path('api/v1/health/environment/', environment_identity_view, name='api_v1_environment_identity'),
    path('admin/', admin.site.urls),
    # Top-Level Direct API Endpoints
    path('api/vouchers/', UniversalVoucherAPIView.as_view(), name='api_vouchers_root'),
    path('api/vouchers/<uuid:voucher_id>/', VoucherDetailAPIView.as_view(), name='api_voucher_detail_root'),
    path('api/vouchers/<uuid:voucher_id>/attachment/', VoucherAttachmentAPIView.as_view(), name='api_voucher_attachment_root'),
    path('api/vouchers/detail/<uuid:voucher_id>/', VoucherDetailAPIView.as_view(), name='api_voucher_detail_nested_root'),
    path('api/voucher-detail/<uuid:voucher_id>/', VoucherDetailAPIView.as_view(), name='api_voucher_detail_alias_root'),
    path('api/ocr/extract/', OCRExtractAPIView.as_view(), name='api_ocr_extract_root'),
    path('api/insights/', InsightsAPIView.as_view(), name='api_insights_root'),
    
    # B2B EDI Network Handshake Endpoints
    path('api/b2b/inbox/', InwardVoucherInboxView.as_view(), name='api_b2b_inbox'),
    path('api/b2b/inbox/<uuid:pk>/', InwardVoucherDetailView.as_view(), name='api_b2b_inbox_detail'),
    path('api/b2b/inbox/<uuid:pk>/accept/', InwardVoucherAcceptView.as_view(), name='api_b2b_inbox_accept'),
    path('api/b2b/inbox/<uuid:pk>/reject/', InwardVoucherRejectView.as_view(), name='api_b2b_inbox_reject'),

    # Tally XML Export Bridge
    path('api/export/tally/xml/', TallyExportAPIView.as_view(), name='api_tally_export_xml'),
    
    # Standard v1 Namespaced Endpoints
    path('api/v1/vouchers/', UniversalVoucherAPIView.as_view(), name='api_v1_vouchers'),
    path('api/v1/vouchers/<uuid:voucher_id>/', VoucherDetailAPIView.as_view(), name='api_v1_voucher_detail'),
    path('api/v1/vouchers/<uuid:voucher_id>/attachment/', VoucherAttachmentAPIView.as_view(), name='api_v1_voucher_attachment'),
    path('api/v1/ocr/extract/', OCRExtractAPIView.as_view(), name='api_v1_ocr_extract'),
    path('api/v1/b2b/inbox/', InwardVoucherInboxView.as_view(), name='api_v1_b2b_inbox'),
    path('api/v1/b2b/inbox/<uuid:pk>/', InwardVoucherDetailView.as_view(), name='api_v1_b2b_inbox_detail'),
    path('api/v1/b2b/inbox/<uuid:pk>/accept/', InwardVoucherAcceptView.as_view(), name='api_v1_b2b_inbox_accept'),
    path('api/v1/b2b/inbox/<uuid:pk>/reject/', InwardVoucherRejectView.as_view(), name='api_v1_b2b_inbox_reject'),
    path('api/v1/export/tally/xml/', TallyExportAPIView.as_view(), name='api_v1_tally_export_xml'),
    path('api/v1/auth/', include('apps.accounts.urls')),
    path('api/v1/companies/', include('apps.companies.urls')),
    path('api/v1/accounting/', include('apps.accounting.urls')),
    path('api/v1/analytics/', include('apps.analytics.urls')),
    path('api/v1/inventory/', include('apps.inventory.urls')),
    path('api/inventory/', include('apps.inventory.urls')),
    path('api/v1/ledgers/', include('apps.ledgers.urls')),
    path('api/v1/audit/', include('apps.audit.urls')),
    path('api/v1/gst/', include('apps.gst.urls')),
    path('api/v1/documents/', include('apps.documents.urls')),
    path('api/v1/superadmin/', include('apps.superadmin.urls')),
    path('api/v1/notifications/', include('apps.notifications.urls')),
    path('api/v1/invoices/public/view/', apps.notifications.views.SecureInvoicePublicView.as_view(), name='api_v1_invoice_public_view'),
    path('api/v1/protocol/', include('apps.protocol.urls')),
    path('api/v1/billing/', include('apps.billing.urls')),
    path('api/v1/payments/', include('apps.payments.urls')),
    path('api/v1/ca/', include('apps.ca_practice.urls')),

    # Offline-First Batch Sync Endpoints
    path('api/v1/sync/bootstrap/', apps.accounting.sync_views.SyncBootstrapAPIView.as_view(), name='api_sync_bootstrap'),
    path('api/v1/sync/pull/', apps.accounting.sync_views.SyncPullAPIView.as_view(), name='api_sync_pull'),
    path('api/v1/sync/push/', apps.accounting.sync_views.SyncPushAPIView.as_view(), name='api_sync_push'),
    path('api/v1/sync/stream-ticket/', apps.accounting.sync_views.SyncStreamTicketAPIView.as_view(), name='api_sync_stream_ticket'),
    path('api/v1/sync/stream/', apps.accounting.sync_views.SyncStreamAPIView.as_view(), name='api_sync_stream'),


    # Direct Financial Years & Ledger Statement Routes
    path('api/v1/financial-years/', include([
        path('', apps.accounting.fy_views.FinancialYearListCreateAPIView.as_view(), name='financial_years_list_create'),
        path('create-next/', apps.accounting.fy_views.FinancialYearListCreateAPIView.as_view(), name='financial_years_create_next'),
        path('sequence-preview/', apps.accounting.fy_views.SequencePreviewAPIView.as_view(), name='sequence_preview'),
        path('<uuid:pk>/audit/', apps.accounting.fy_views.FinancialYearPreCloseAuditAPIView.as_view(), name='financial_year_audit'),
        path('<uuid:pk>/close/', apps.accounting.fy_views.FinancialYearCloseAPIView.as_view(), name='financial_year_close'),
    ])),
    path('api/v1/ledgers/<uuid:ledger_id>/statement/', apps.accounting.views.LedgerStatementAPIView.as_view(), name='ledger_statement_detail'),
    path('api/v1/accounting/ledgers/<uuid:ledger_id>/statement/', apps.accounting.views.LedgerStatementAPIView.as_view(), name='accounting_ledger_statement_detail'),

    # Tally-Style Continuous Period & Split Company Endpoints
    path('api/v1/accounting/period-statement/<uuid:ledger_id>/', apps.accounting.period_views.PeriodLedgerStatementAPIView.as_view(), name='period_statement'),
    path('api/v1/accounting/period-trial-balance/', apps.accounting.period_views.PeriodTrialBalanceAPIView.as_view(), name='period_trial_balance'),
    path('api/v1/accounting/split-company/audit/', apps.accounting.period_views.SplitCompanyAuditAPIView.as_view(), name='split_company_audit'),
    path('api/v1/accounting/split-company/', apps.accounting.period_views.SplitCompanyExecuteAPIView.as_view(), name='split_company_execute'),
]

if settings.DEBUG:
    urlpatterns += [
        re_path(r'^media/(?P<path>.*)$', serve, {'document_root': settings.MEDIA_ROOT}),
    ] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
