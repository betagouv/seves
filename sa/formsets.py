from functools import cached_property

from django import forms
from django.forms import Media
from django.forms.models import BaseInlineFormSet, inlineformset_factory

from core.form_mixins import js_module
from sa.forms.analyse import AnalyseForm
from sa.forms.especes_concernees import EspeceConcerneeForm
from sa.forms.veterinaire import VeterinaireForm
from sa.models import Analyse, Espece, EvenementAnimal
from sa.models.especes_concernees import EspeceConcernee
from sa.models.evenement import StatutAnimal
from sa.models.veterinaire import Veterinaire
from sa.referentiels import situation_unite


class WithExtraFormsForInitialMixin:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.is_bound and self.initial_extra:
            self.extra = max(self.extra, len(self.initial_extra))


MAX_ANALYSES = 5


class AnalyseBaseFormSet(WithExtraFormsForInitialMixin, BaseInlineFormSet):
    template_name = "sa/forms/analyse_base_set.html"
    deletion_widget = forms.HiddenInput

    @property
    def media(self):
        return super().media + Media(
            js=(js_module("sa/analyse.mjs"),),
        )


AnalyseFormSet = inlineformset_factory(
    EvenementAnimal,
    Analyse,
    form=AnalyseForm,
    formset=AnalyseBaseFormSet,
    extra=0,
    can_delete=True,
    max_num=MAX_ANALYSES,
    validate_max=True,
)

MAX_VETERINAIRES = 5


class VeterinaireBaseFormSet(WithExtraFormsForInitialMixin, BaseInlineFormSet):
    template_name = "sa/forms/veterinaire_base_set.html"
    deletion_widget = forms.HiddenInput

    @property
    def media(self):
        return super().media + Media(
            js=(js_module("sa/veterinaire.mjs"),),
        )


VeterinaireFormSet = inlineformset_factory(
    EvenementAnimal,
    Veterinaire,
    form=VeterinaireForm,
    formset=VeterinaireBaseFormSet,
    extra=0,
    can_delete=True,
    max_num=MAX_VETERINAIRES,
    validate_max=True,
)


class EspeceConcerneeBaseFormSet(WithExtraFormsForInitialMixin, BaseInlineFormSet):
    template_name = "sa/forms/especes_concernees_base_set.html"
    deletion_widget = forms.HiddenInput

    @property
    def media(self):
        return super().media + Media(
            js=(
                js_module("sa/espece_autres.mjs"),
                js_module("sa/especes_concernees.mjs"),
                js_module("sa/situation_unite.mjs"),
            ),
        )

    def __init__(self, *args, statut_animal=None, **kwargs):
        self.statut_animal = statut_animal
        if not self.can_add_especes:
            self.max_num = 1
            self.validate_max = True
        super().__init__(*args, **kwargs)
        if self.forms:
            first_form = self.forms[0]
            first_form.fields["espece"].disabled = True
            first_form.fields["DELETE"].disabled = True
            first_form.empty_permitted = False
            first_form.always_save = True

    @property
    def show_detenu_fields(self):
        return self.statut_animal != StatutAnimal.SAUVAGE

    @property
    def can_add_especes(self):
        return self.statut_animal != StatutAnimal.SAUVAGE

    @cached_property
    def _situation_unite_rows(self):
        return situation_unite.fetch_rows()

    @cached_property
    def identifiant_placeholders(self):
        if self.statut_animal == StatutAnimal.SAUVAGE:
            return {}
        return Espece.identifiant_placeholders()

    @property
    def default_identifiant_placeholder(self):
        if self.statut_animal == StatutAnimal.SAUVAGE:
            return Espece.IDENTIFIANT_PLACEHOLDER_SAUVAGE
        return Espece.IDENTIFIANT_PLACEHOLDER_DETENU

    def get_form_kwargs(self, index):
        kwargs = super().get_form_kwargs(index)
        kwargs["situation_unite_rows"] = self._situation_unite_rows
        kwargs["show_detenu_fields"] = self.show_detenu_fields
        kwargs["identifiant_placeholders"] = self.identifiant_placeholders
        kwargs["default_identifiant_placeholder"] = self.default_identifiant_placeholder
        return kwargs

    @property
    def situation_unite_tree_json(self):
        return situation_unite.build_tree_json_for_especes(self._situation_unite_rows)

    @property
    def autres_especes(self):
        return Espece.autres_for_virtual_list()

    @cached_property
    def espece_concernee_choices(self):
        rows = [(form.prefix, str(form["espece"].value() or ""), form["identifiant"].value()) for form in self.forms]
        especes = Espece.objects.in_bulk([espece_id for _, espece_id, _ in rows if espece_id.isdigit()])
        return [
            (prefix, f"{espece.name} ({identifiant})" if identifiant else espece.name)
            for prefix, espece_id, identifiant in rows
            if espece_id.isdigit() and (espece := especes.get(int(espece_id)))
        ]

    @cached_property
    def prefixes_by_pk(self):
        return {form.instance.pk: form.prefix for form in self.forms if form.instance.pk}

    @property
    def saved_instances_by_prefix(self):
        return {form.prefix: form.instance for form in self.forms if form.instance.pk}

    @property
    def deleted_prefixes(self):
        return {form.prefix for form in self.deleted_forms}


EspeceConcerneeFormSet = inlineformset_factory(
    EvenementAnimal,
    EspeceConcernee,
    form=EspeceConcerneeForm,
    formset=EspeceConcerneeBaseFormSet,
    extra=0,
    can_delete=True,
)
