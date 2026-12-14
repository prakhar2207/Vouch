from django.db import migrations
from django.db.models import F
from django.utils import timezone


def restore_unrefunded_cancelled_subscriptions(apps, schema_editor):
    Subscription = apps.get_model("billing", "Subscription")
    PaymentTransaction = apps.get_model("billing", "PaymentTransaction")
    now = timezone.now()

    affected = Subscription.objects.filter(
        status="cancelled",
        current_period_end__gte=now,
        ended_at__isnull=False,
        ended_at__lt=F("current_period_end"),
    )
    restored = 0
    for sub in affected:
        meta = sub.metadata if isinstance(sub.metadata, dict) else {}
        if meta.get("refunded") or meta.get("refund_id"):
            continue
        if PaymentTransaction.objects.filter(subscription_id=sub.id, status="refunded").exists():
            continue
        sub.ended_at = sub.current_period_end
        sub.save(update_fields=["ended_at", "updated_at"])
        restored += 1

    print(f"[MIGRATION 0007] Restored ended_at=current_period_end for {restored} unrefunded cancelled subscription(s).")


class Migration(migrations.Migration):

    dependencies = [
        ("billing", "0006_revoke_enterprise_maa_annapurna"),
    ]

    operations = [
        migrations.RunPython(
            restore_unrefunded_cancelled_subscriptions,
            migrations.RunPython.noop,
        ),
    ]
