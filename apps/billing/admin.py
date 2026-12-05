from django.contrib import admin
from apps.billing.models import (
    SubscriptionPlan,
    Subscription,
    SubscriptionPeriod,
    PlanChangeHistory,
    PaymentTransaction,
    BillingInvoice,
    WebhookEvent,
    DailyUsageTracker,
)


@admin.register(SubscriptionPlan)
class SubscriptionPlanAdmin(admin.ModelAdmin):
    list_display = ('id', 'plan_code', 'name', 'billing_interval', 'total_amount_rupees', 'razorpay_plan_id', 'razorpay_plan_environment', 'is_active', 'tier_order')
    list_filter = ('is_active', 'billing_interval', 'razorpay_plan_environment')
    search_fields = ('id', 'plan_code', 'name', 'razorpay_plan_id')


@admin.register(Subscription)
class SubscriptionAdmin(admin.ModelAdmin):
    list_display = ('id', 'company', 'plan', 'subscription_mode', 'status', 'gateway_status', 'current_period_end', 'is_currently_active')
    list_filter = ('status', 'subscription_mode', 'billing_interval')
    search_fields = ('company__name', 'company__id', 'plan__name', 'razorpay_subscription_id')
    raw_id_fields = ('company', 'user', 'pending_plan')


@admin.register(SubscriptionPeriod)
class SubscriptionPeriodAdmin(admin.ModelAdmin):
    list_display = ('subscription', 'cycle_number', 'plan', 'status', 'period_start', 'period_end', 'razorpay_payment_id')
    list_filter = ('status',)
    search_fields = ('razorpay_invoice_id', 'razorpay_payment_id', 'company__name')
    raw_id_fields = ('subscription', 'company', 'transaction', 'invoice')


@admin.register(PlanChangeHistory)
class PlanChangeHistoryAdmin(admin.ModelAdmin):
    list_display = ('subscription', 'from_plan', 'to_plan', 'change_type', 'schedule_mode', 'status', 'effective_at')
    list_filter = ('change_type', 'status', 'schedule_mode')
    raw_id_fields = ('subscription', 'company', 'user')


@admin.register(PaymentTransaction)
class PaymentTransactionAdmin(admin.ModelAdmin):
    list_display = ('transaction_number', 'company', 'amount_rupees', 'status', 'signature_verified', 'created_at')
    list_filter = ('status', 'signature_verified')
    search_fields = ('transaction_number', 'company__name', 'razorpay_order_id', 'razorpay_payment_id')
    raw_id_fields = ('company', 'user', 'subscription')


@admin.register(BillingInvoice)
class BillingInvoiceAdmin(admin.ModelAdmin):
    list_display = ('invoice_number', 'company', 'plan_name', 'total_amount_rupees', 'status', 'invoice_date')
    list_filter = ('status', 'invoice_date')
    search_fields = ('invoice_number', 'company__name', 'customer_name', 'customer_gstin')
    raw_id_fields = ('company', 'user', 'subscription', 'transaction')


@admin.register(WebhookEvent)
class WebhookEventAdmin(admin.ModelAdmin):
    list_display = ('event_id', 'event_type', 'signature_verified', 'processing_status', 'created_at')
    list_filter = ('processing_status', 'event_type', 'signature_verified')
    search_fields = ('event_id', 'event_type')


@admin.register(DailyUsageTracker)
class DailyUsageTrackerAdmin(admin.ModelAdmin):
    list_display = ('company', 'metric', 'date', 'count')
    list_filter = ('metric', 'date')
    search_fields = ('company__name', 'metric')
    raw_id_fields = ('company',)
