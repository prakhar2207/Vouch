from rest_framework import serializers
from decimal import Decimal
from apps.billing.models import (
    SubscriptionPlan,
    Subscription,
    SubscriptionPeriod,
    PlanChangeHistory,
    PaymentTransaction,
    BillingInvoice,
)


class SubscriptionPlanSerializer(serializers.ModelSerializer):
    base_amount_rupees = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)
    tax_amount_rupees = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)
    total_amount_rupees = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)

    class Meta:
        model = SubscriptionPlan
        fields = [
            'id',
            'plan_code',
            'name',
            'tagline',
            'description',
            'target_persona',
            'billing_interval',
            'billing_period',
            'billing_interval_count',
            'default_total_count',
            'trial_days',
            'base_amount_paise',
            'base_amount_rupees',
            'tax_rate',
            'tax_amount_paise',
            'tax_amount_rupees',
            'total_amount_paise',
            'total_amount_rupees',
            'currency',
            'tier_order',
            'version',
            'features',
            'limits',
            'is_active',
        ]


class SubscriptionSerializer(serializers.ModelSerializer):
    plan = SubscriptionPlanSerializer(read_only=True)
    pending_plan = SubscriptionPlanSerializer(read_only=True)
    company_name = serializers.CharField(source='company.name', read_only=True)
    is_currently_active = serializers.BooleanField(read_only=True)

    class Meta:
        model = Subscription
        fields = [
            'id',
            'company_id',
            'company_name',
            'plan',
            'pending_plan',
            'pending_change_effective_at',
            'billing_interval',
            'subscription_mode',
            'razorpay_subscription_id',
            'gateway_status',
            'status',
            'total_count',
            'paid_count',
            'remaining_count',
            'quantity',
            'current_period_start',
            'current_period_end',
            'next_billing_at',
            'start_at',
            'charge_at',
            'trial_end_at',
            'grace_until',
            'cancel_at_cycle_end',
            'cancelled_at',
            'paused_at',
            'ended_at',
            'payment_method_type',
            'mandate_status',
            'short_url',
            'is_currently_active',
            'created_at',
        ]


class SubscriptionPeriodSerializer(serializers.ModelSerializer):
    plan_name = serializers.CharField(source='plan.name', read_only=True)
    amount_rupees = serializers.SerializerMethodField()
    invoice_number = serializers.CharField(source='invoice.invoice_number', read_only=True, default=None)
    invoice_id = serializers.UUIDField(source='invoice.id', read_only=True, default=None)

    class Meta:
        model = SubscriptionPeriod
        fields = [
            'id',
            'cycle_number',
            'plan_name',
            'period_start',
            'period_end',
            'amount_paise',
            'amount_rupees',
            'currency',
            'status',
            'razorpay_invoice_id',
            'razorpay_payment_id',
            'invoice_id',
            'invoice_number',
            'paid_at',
        ]

    def get_amount_rupees(self, obj) -> Decimal:
        return Decimal(obj.amount_paise) / Decimal(100)


class PlanChangeHistorySerializer(serializers.ModelSerializer):
    from_plan_name = serializers.CharField(source='from_plan.name', read_only=True)
    to_plan_name = serializers.CharField(source='to_plan.name', read_only=True)

    class Meta:
        model = PlanChangeHistory
        fields = [
            'id',
            'from_plan_id',
            'from_plan_name',
            'to_plan_id',
            'to_plan_name',
            'change_type',
            'schedule_mode',
            'status',
            'effective_at',
            'created_at',
        ]


class PaymentTransactionSerializer(serializers.ModelSerializer):
    amount_rupees = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)

    class Meta:
        model = PaymentTransaction
        fields = [
            'id',
            'transaction_number',
            'transaction_type',
            'razorpay_order_id',
            'razorpay_subscription_id',
            'razorpay_invoice_id',
            'razorpay_payment_id',
            'amount_paise',
            'amount_rupees',
            'currency',
            'status',
            'payment_method',
            'signature_verified',
            'failure_reason',
            'created_at',
        ]


class BillingInvoiceSerializer(serializers.ModelSerializer):
    taxable_amount_rupees = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)
    cgst_amount_rupees = serializers.SerializerMethodField()
    sgst_amount_rupees = serializers.SerializerMethodField()
    igst_amount_rupees = serializers.SerializerMethodField()
    total_amount_rupees = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)
    recorded_voucher_id = serializers.SerializerMethodField()
    recorded_voucher_number = serializers.SerializerMethodField()

    class Meta:
        model = BillingInvoice
        fields = [
            'id',
            'invoice_number',
            'customer_name',
            'customer_email',
            'customer_address',
            'customer_gstin',
            'plan_name',
            'plan_description',
            'billing_period_start',
            'billing_period_end',
            'razorpay_invoice_id',
            'razorpay_subscription_id',
            'razorpay_payment_id',
            'cycle_number',
            'refunded_amount_paise',
            'credit_note_number',
            'taxable_amount_paise',
            'taxable_amount_rupees',
            'cgst_amount_rupees',
            'sgst_amount_rupees',
            'igst_amount_rupees',
            'total_amount_paise',
            'total_amount_rupees',
            'currency',
            'status',
            'invoice_date',
            'pdf_path',
            'recorded_voucher_id',
            'recorded_voucher_number',
            'created_at',
        ]

    def get_cgst_amount_rupees(self, obj) -> Decimal:
        return Decimal(obj.cgst_amount_paise) / Decimal(100)

    def get_sgst_amount_rupees(self, obj) -> Decimal:
        return Decimal(obj.sgst_amount_paise) / Decimal(100)

    def get_igst_amount_rupees(self, obj) -> Decimal:
        return Decimal(obj.igst_amount_paise) / Decimal(100)

    def _get_recorded_voucher(self, obj):
        v_map = self.context.get('recorded_vouchers_map')
        if v_map is not None:
            return v_map.get(obj.invoice_number)
        from apps.accounting.models import Voucher
        return (
            Voucher.objects.filter(
                company=obj.company,
                voucher_type='PURCHASE',
                reference_number=obj.invoice_number,
            )
            .exclude(status__in=['CANCELLED', 'REVERSED', 'SUPERSEDED'])
            .only('id', 'voucher_number')
            .first()
        )

    def get_recorded_voucher_id(self, obj):
        vch = self._get_recorded_voucher(obj)
        return str(vch.id) if vch else None

    def get_recorded_voucher_number(self, obj):
        vch = self._get_recorded_voucher(obj)
        return vch.voucher_number if vch else None


class CheckoutOrderRequestSerializer(serializers.Serializer):
    plan_id = serializers.CharField(max_length=50)
    company_id = serializers.UUIDField(required=False)


class CheckoutVerifyRequestSerializer(serializers.Serializer):
    razorpay_order_id = serializers.CharField(max_length=100)
    razorpay_payment_id = serializers.CharField(max_length=100)
    razorpay_signature = serializers.CharField(max_length=255)
    company_id = serializers.UUIDField(required=False)


class CancelSubscriptionRequestSerializer(serializers.Serializer):
    reason = serializers.CharField(required=False, allow_blank=True, max_length=500)
    cancel_at_cycle_end = serializers.BooleanField(required=False, default=True)
    company_id = serializers.UUIDField(required=False)


class SubscriptionCreateRequestSerializer(serializers.Serializer):
    plan_id = serializers.CharField(max_length=50)
    company_id = serializers.UUIDField(required=False)
    quantity = serializers.IntegerField(required=False, default=1, min_value=1, max_value=100)
    start_at = serializers.DateTimeField(required=False, allow_null=True)
    start_trial = serializers.BooleanField(required=False, default=False)
    offer_id = serializers.CharField(required=False, allow_blank=True, max_length=100)


class SubscriptionVerifyRequestSerializer(serializers.Serializer):
    razorpay_subscription_id = serializers.CharField(max_length=100)
    razorpay_payment_id = serializers.CharField(max_length=100)
    razorpay_signature = serializers.CharField(max_length=255)
    company_id = serializers.UUIDField(required=False)


class ChangePlanRequestSerializer(serializers.Serializer):
    new_plan_id = serializers.CharField(max_length=50)
    schedule_mode = serializers.ChoiceField(choices=['cycle_end', 'now'], required=False, default='cycle_end')
    quantity = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=100)
    company_id = serializers.UUIDField(required=False)


class CompanyActionRequestSerializer(serializers.Serializer):
    company_id = serializers.UUIDField(required=False)
