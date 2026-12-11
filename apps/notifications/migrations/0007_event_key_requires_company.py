from django.db import migrations, models


def clear_unscoped_event_keys(apps, schema_editor):
    Notification = apps.get_model("notifications", "Notification")
    Notification.objects.using(schema_editor.connection.alias).filter(
        company__isnull=True
    ).exclude(event_key="").update(event_key="")


class Migration(migrations.Migration):
    dependencies = [
        ("notifications", "0006_push_delivery_sending_state"),
    ]

    operations = [
        migrations.RunPython(clear_unscoped_event_keys, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="notification",
            name="company",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=models.CASCADE,
                related_name="notifications",
                to="companies.company",
            ),
        ),
        migrations.AddConstraint(
            model_name="notification",
            constraint=models.CheckConstraint(
                condition=models.Q(event_key="") | models.Q(company__isnull=False),
                name="notification_event_requires_company",
            ),
        ),
    ]
