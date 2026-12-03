from django.db import migrations, models
from django.db.models import OuterRef, Subquery
import django.db.models.deletion


def link_analyses_to_first_espece_concernee(apps, schema_editor):
    Analyse = apps.get_model("sa", "Analyse")
    EspeceConcernee = apps.get_model("sa", "EspeceConcernee")
    first_espece_concernee = (
        EspeceConcernee.objects.filter(evenement_id=OuterRef("evenement_id")).order_by("pk").values("pk")[:1]
    )
    Analyse.objects.update(espece_concernee_id=Subquery(first_espece_concernee))


class Migration(migrations.Migration):
    dependencies = [
        ("sa", "0056_import_nom_fichier_evenementanimal_csv_import"),
    ]

    operations = [
        migrations.AddField(
            model_name="analyse",
            name="espece_concernee",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="analyses",
                to="sa.espececoncernee",
                verbose_name="Espèce concernée",
            ),
        ),
        migrations.RunPython(link_analyses_to_first_espece_concernee, migrations.RunPython.noop),
    ]
