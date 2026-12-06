from django.core.management.base import BaseCommand, CommandError
from apps.companies.models import Company
from apps.billing.services.entitlement_service import EntitlementService


class Command(BaseCommand):
    help = "Revokes subscription access for a company workspace so it returns to non-subscriber (Free Starter) status."

    def add_arguments(self, parser):
        parser.add_argument(
            '--company-id',
            type=str,
            default='5d2e5dea-ff86-4871-b2af-fe1c5a05c03c',
            help='Company UUID (default: 5d2e5dea-ff86-4871-b2af-fe1c5a05c03c for Maa Annapurna Belting Store)',
        )
        parser.add_argument(
            '--company-name',
            type=str,
            default='',
            help='Lookup company by name substring if ID not provided',
        )
        parser.add_argument(
            '--reset-usage',
            action='store_true',
            default=False,
            help='Also clear daily OCR usage trackers for the company',
        )

    def handle(self, *args, **options):
        company_id = options.get('company_id')
        company_name = options.get('company_name')
        reset_usage = options.get('reset_usage', False)

        company = None
        if company_id:
            try:
                company = Company.objects.filter(id=company_id).first()
            except Exception:
                pass

        if not company and company_name:
            company = Company.objects.filter(name__icontains=company_name).first()

        if not company:
            raise CommandError(f"Company could not be found with id={company_id} or name={company_name}")

        removed = EntitlementService.revoke_to_non_subscriber(
            company_id=company.id,
            reset_usage=reset_usage,
        )
        entitlements = EntitlementService.get_company_entitlements(company.id)

        self.stdout.write(self.style.SUCCESS(
            f"SUCCESS: Company '{company.name}' ({company.id}) set to non-subscriber status.\n"
            f"  Removed Subscriptions: {removed}\n"
            f"  Plan: {entitlements['plan_name']} ({entitlements['plan_id']})\n"
            f"  Active Subscription: {entitlements['has_active_subscription']}\n"
            f"  Access State: {entitlements['access_state']}\n"
            f"  OCR Fast Daily Limit: {entitlements['limits'].get('ocr_fast_daily')}\n"
            f"  OCR Deep Daily Limit: {entitlements['limits'].get('ocr_deep_daily')}"
        ))
