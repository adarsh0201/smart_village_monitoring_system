from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("satellite", "0007_monitoringrun"),
    ]

    operations = [
        migrations.AddConstraint(
            model_name="monitoringrun",
            constraint=models.UniqueConstraint(
                fields=("run_id", "village"),
                name="unique_monitoring_run_id_village",
            ),
        ),
    ]
