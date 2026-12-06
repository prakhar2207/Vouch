from django.db import migrations
from apps.billing.constants import APPROVED_PLANS


def revoke_enterprise_and_sync_plans(apps, schema_editor):
    Company = apps.get_model('companies', 'Company')
    Subscription = apps.get_model('billing', 'Subscription')
    SubscriptionPlan = apps.get_model('billing', 'SubscriptionPlan')

    # 1. Idempotently synchronize all 12 approved commercial plans
    for plan_data in APPROVED_PLANS:
        SubscriptionPlan.objects.update_or_create(
            id=plan_data["id"],
            defaults={
                "plan_code": plan_data.get("plan_code", plan_data["id"]),
                "name": plan_data["name"],
                "tagline": plan_data["tagline"],
                "description": plan_data["description"],
                "target_persona": plan_data["target_persona"],
                "billing_interval": plan_data["billing_interval"],
                "billing_period": plan_data.get("billing_period", "yearly"),
                "billing_interval_count": plan_data.get("billing_interval_count", 1),
                "default_total_count": plan_data.get("default_total_count", 10),
                "base_amount_paise": plan_data["base_amount_paise"],
                "tax_rate": plan_data["tax_rate"],
                "tax_amount_paise": plan_data["tax_amount_paise"],
                "total_amount_paise": plan_data["total_amount_paise"],
                "currency": plan_data["currency"],
                "tier_order": plan_data["tier_order"],
                "features": plan_data["features"],
                "limits": plan_data["limits"],
                "is_active": True,
            },
        )

    # 2. Revert Maa Annapurna Belting Store to clean non-subscriber baseline
    target_uuid = "5d2e5dea-ff86-4871-b2af-fe1c5a05c03c"
    matching_companies = Company.objects.filter(id=target_uuid)
    if not matching_companies.exists():
        matching_companies = Company.objects.filter(name__icontains="Maa Annapurna")

    if not matching_companies.exists():
        print("[MIGRATION 0006] Synced 12 plans. Maa Annapurna Belting Store not present in current DB; skipping revocation.")
        return

    for company in matching_companies:
        _, deleted_details = Subscription.objects.filter(company=company).delete()
        removed_count = int(deleted_details.get('billing.Subscription', 0))
        print(
            f"[MIGRATION 0006] Synced 12 plans and put '{company.name}' ({company.id}) under non-subscriber status "
            f"(removed {removed_count} subscription record(s))."
        )


class Migration(migrations.Migration):

    dependencies = [
        ('billing', '0005_invoicesequence'),
    ]

    operations = [
        migrations.RunPython(revoke_enterprise_and_sync_plans, reverse_code=migrations.RunPython.noop),
    ]

