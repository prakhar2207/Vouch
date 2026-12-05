from django.core.management.base import BaseCommand
from apps.billing.models import SubscriptionPlan
from apps.billing.services.entitlement_service import EntitlementService
from apps.billing.services.subscription_service import SubscriptionService


class Command(BaseCommand):
    help = "Syncs SriLekh subscription plans to the database and creates/verifies Razorpay Plan IDs."

    def add_arguments(self, parser):
        parser.add_argument(
            "--local-only",
            action="store_true",
            help="Only sync local SubscriptionPlan records without calling Razorpay POST /v1/plans.",
        )

    def handle(self, *args, **options):
        count = EntitlementService.sync_default_plans()
        self.stdout.write(self.style.SUCCESS(f"Synced {count} local SubscriptionPlan records."))

        if options.get("local_only"):
            return

        synced = 0
        for plan in SubscriptionPlan.objects.filter(is_active=True).order_by("tier_order"):
            rzp_plan_id = SubscriptionService.ensure_razorpay_plan(plan)
            synced += 1
            self.stdout.write(
                f"  - {plan.id} ({plan.billing_interval}, ₹{plan.total_amount_rupees}) -> {rzp_plan_id} [{plan.razorpay_plan_environment}]"
            )
        self.stdout.write(self.style.SUCCESS(f"Verified Razorpay Plans for {synced} active plans."))
