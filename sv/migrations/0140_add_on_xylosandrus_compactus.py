from django.db import migrations


def add_on(apps, schema_editor):
    OrganismeNuisible = apps.get_model("sv", "OrganismeNuisible")
    OrganismeNuisible.objects.get_or_create(
        code_oepp="XYLSCO",
        libelle_court="Xylosandrus compactus",
        defaults={
            "libelle_long": "Xylosandrus compactus",
        },
    )


def reverse_add_on(apps, schema_editor):
    OrganismeNuisible = apps.get_model("sv", "OrganismeNuisible")
    OrganismeNuisible.objects.filter(code_oepp="XYLSCO", libelle_court="Xylosandrus compactus").delete()


class Migration(migrations.Migration):
    dependencies = [
        ("sv", "0139_add_on_podontia"),
    ]

    operations = [
        migrations.RunPython(add_on, reverse_add_on),
    ]
