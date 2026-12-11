from django.urls import path
from apps.billing.views import (
    SubscriptionPlanListView,
    SubscriptionPlanDetailView,
    CompanySubscriptionView,
    CheckoutCreateOrderAPIView,
    CheckoutVerifyAPIView,
    CompanyPaymentsAPIView,
    CompanyInvoicesAPIView,
    InvoiceDownloadAPIView,
    RecordInvoiceAsPurchaseAPIView,
    CancelSubscriptionAPIView,
    SubscriptionCreateAPIView,
    SubscriptionVerifyAPIView,
    SubscriptionChangePlanAPIView,
    SubscriptionCancelPendingChangeAPIView,
    SubscriptionPauseAPIView,
    SubscriptionResumeAPIView,
    SubscriptionReconcileAPIView,
    RazorpayWebhookAPIView,
)

urlpatterns = [
    # Plans
    path('plans/', SubscriptionPlanListView.as_view(), name='billing-plans-list'),
    path('plans/<str:plan_id>/', SubscriptionPlanDetailView.as_view(), name='billing-plan-detail'),

    # Company Subscription & Entitlements
    path('subscription/', CompanySubscriptionView.as_view(), name='billing-subscription'),
    path('subscription/cancel/', CancelSubscriptionAPIView.as_view(), name='billing-subscription-cancel'),

    # Recurring Razorpay Subscriptions Lifecycle
    path('subscriptions/create/', SubscriptionCreateAPIView.as_view(), name='billing-subscriptions-create'),
    path('subscriptions/verify/', SubscriptionVerifyAPIView.as_view(), name='billing-subscriptions-verify'),
    path('subscriptions/change-plan/', SubscriptionChangePlanAPIView.as_view(), name='billing-subscriptions-change-plan'),
    path('subscriptions/cancel-pending-change/', SubscriptionCancelPendingChangeAPIView.as_view(), name='billing-subscriptions-cancel-pending'),
    path('subscriptions/pause/', SubscriptionPauseAPIView.as_view(), name='billing-subscriptions-pause'),
    path('subscriptions/resume/', SubscriptionResumeAPIView.as_view(), name='billing-subscriptions-resume'),
    path('subscriptions/reconcile/', SubscriptionReconcileAPIView.as_view(), name='billing-subscriptions-reconcile'),

    # Legacy One-Time Orders Checkout & Verification
    path('checkout/create-order/', CheckoutCreateOrderAPIView.as_view(), name='billing-checkout-create-order'),
    path('checkout/verify/', CheckoutVerifyAPIView.as_view(), name='billing-checkout-verify'),

    # Payments & Invoices
    path('payments/', CompanyPaymentsAPIView.as_view(), name='billing-payments-list'),
    path('invoices/', CompanyInvoicesAPIView.as_view(), name='billing-invoices-list'),
    path('invoices/<uuid:invoice_id>/download/', InvoiceDownloadAPIView.as_view(), name='billing-invoice-download'),
    path('invoices/<uuid:invoice_id>/record-purchase/', RecordInvoiceAsPurchaseAPIView.as_view(), name='billing-invoice-record-purchase'),

    # Webhook
    path('webhooks/razorpay/', RazorpayWebhookAPIView.as_view(), name='billing-razorpay-webhook'),
]
