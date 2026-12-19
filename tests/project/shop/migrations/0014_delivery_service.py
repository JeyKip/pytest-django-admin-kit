from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("shop", "0013_order"),
    ]

    operations = [
        migrations.AddField(
            model_name="delivery",
            name="service",
            field=models.CharField(
                choices=[("standard", "Standard"), ("express", "Express")],
                default="standard",
                max_length=20,
            ),
        ),
        migrations.AlterField(
            model_name="delivery",
            name="address",
            field=models.CharField(help_text="Where the parcel goes.", max_length=200),
        ),
    ]
