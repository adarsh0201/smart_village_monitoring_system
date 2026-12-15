# Generated manually to align default registry_status with verified-provenance policy

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('villages', '0003_registryimportlog'),
    ]

    operations = [
        migrations.AlterField(
            model_name='village',
            name='registry_status',
            field=models.CharField(
                choices=[
                    ('verified', 'Verified'),
                    ('pending_review', 'Pending Review'),
                    ('duplicate_flagged', 'Duplicate Flagged'),
                    ('unverified', 'Unverified'),
                ],
                db_index=True,
                default='unverified',
                help_text='Administrative registry verification status',
                max_length=32,
            ),
        ),
    ]
