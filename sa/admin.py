from django.contrib import admin
from django.contrib.gis import forms

from .models import (
    Analyse,
    Espece,
    EspeceConcernee,
    EvenementAnimal,
    Import,
    Laboratoire,
    Maladie,
    MethodeAnalyse,
    SituationUniteRegle,
    Typage,
)


class EvenementAnimalAdminForm(forms.ModelForm):
    class Meta:
        from .models import EvenementAnimal

        model = EvenementAnimal
        fields = "__all__"
        widgets = {
            "coordinates": forms.TextInput(),
        }


@admin.register(EvenementAnimal)
class EvenementAnimalAdmin(admin.ModelAdmin):
    form = EvenementAnimalAdminForm


@admin.register(Maladie)
class MaladieAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "get_description_type_display",
        "acronym",
        "needs_arrete",
        "needs_date_nd",
        "needs_dates_desinfection",
    )
    filter_horizontal = ("especes_concernees", "laboratoires_frequents")


@admin.register(Laboratoire)
class LaboratoireAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "external_id",
        "code",
        "get_laboratoire_type_display",
    )


@admin.register(MethodeAnalyse)
class MethodeAnalyseAdmin(admin.ModelAdmin):
    list_display = ("libelle",)
    filter_horizontal = ("laboratoires",)


@admin.register(Analyse)
class AnalyseAdmin(admin.ModelAdmin):
    list_display = (
        "evenement",
        "maladie",
        "laboratoire",
        "methode",
        "get_resultat_display",
        "date_prelevement",
    )


@admin.register(EspeceConcernee)
class EspeceConcerneeAdmin(admin.ModelAdmin):
    pass


@admin.register(Espece)
class EspeceAdmin(admin.ModelAdmin):
    list_display = ("name", "is_highlighted")
    list_editable = ("is_highlighted",)
    search_fields = ("name",)


@admin.register(Typage)
class TypageAdmin(admin.ModelAdmin):
    list_display = (
        "maladie",
        "valeur_niveau_2",
        "valeur_niveau_3",
    )
    list_filter = ("maladie",)
    search_fields = ("maladie__name", "valeur_niveau_2", "valeur_niveau_3")


@admin.register(SituationUniteRegle)
class SituationUniteRegleAdmin(admin.ModelAdmin):
    list_display = ("espece", "type_lieu", "mode_elevage", "type_production", "type_elevage")
    list_filter = ("espece", "type_lieu")
    search_fields = ("espece__name",)


@admin.register(Import)
class ImportAdmin(admin.ModelAdmin):
    raw_id_fields = ("createur_agent",)
    list_display = ("nom_fichier", "createur_structure", "date_creation")
