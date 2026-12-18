from functools import cached_property
import json
import re

from django import forms
from django.conf import settings
from django.contrib.postgres.forms import SimpleArrayField
from django.forms import Media, MultipleChoiceField
from django.utils import timezone
from django.utils.safestring import mark_safe
from dsfr.forms import DsfrBaseForm

from core.fields import ContactModelMultipleChoiceField, MultiModelChoiceField, SEVESChoiceField
from core.form_mixins import WithFreeLinksMixin, WithLatestVersionLocking, js_module
from core.forms import BaseCompteRenduDemandeInterventionForm, BaseEtablissementForm
from core.mixins import WithEtatMixin
from core.models import Contact, Departement, Structure
from core.widgets import NumericTextInput, TreeselectCheckbox, TreeselectRadio
from ssa.constants import CategorieDanger, CategorieProduit
from ssa.models import EvenementProduit
from tiac.constants import (
    DANGERS_COURANTS,
    DangersSyndromiques,
    EtatPrelevement,
    EvenementFollowUp,
    EvenementOrigin,
    ModaliteDeclarationEvenement,
    Motif,
    MotifAliment,
    SuspicionConclusion,
    TypeAliment,
    TypeCollectivite,
    TypeRepas,
)
from tiac.fields import SelectConclusionWithAttributeField, SelectWithAttributeField
from tiac.models import (
    AlimentSuspect,
    AnalyseAlimentaire,
    Analyses,
    Etablissement,
    EvenementSimple,
    InvestigationFollowUp,
    InvestigationTiac,
    RepasSuspect,
    validate_resytal,
)


class EvenementSimpleForm(DsfrBaseForm, WithFreeLinksMixin, WithLatestVersionLocking, forms.ModelForm):
    date_reception = forms.DateField(
        label="Date de réception",
        widget=forms.DateInput(
            format="%Y-%m-%d",
            attrs={"type": "date"},
        ),
    )
    numero_rasff = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={"placeholder": "0000.0000 ou 000000"}),
        label="N° RASFF/AAC",
    )
    evenement_origin = SEVESChoiceField(
        choices=EvenementOrigin.choices,
        label="Signalement déclaré par",
        required=False,
    )
    nb_sick_persons = forms.IntegerField(
        required=False, min_value=0, widget=NumericTextInput, label="Nombre de malades total"
    )
    follow_up = SEVESChoiceField(choices=EvenementFollowUp.choices, label="Suite donnée", required=True)
    modalites_declaration = forms.ChoiceField(
        required=False,
        choices=ModaliteDeclarationEvenement.choices,
        widget=forms.RadioSelect,
        label="Modalités de déclaration",
    )

    class Meta:
        model = EvenementSimple
        fields = (
            "date_reception",
            "evenement_origin",
            "modalites_declaration",
            "numero_rasff",
            "contenu",
            "notify_ars",
            "nb_sick_persons",
            "follow_up",
            "latest_version",
        )

        widgets = {
            "notify_ars": forms.RadioSelect(choices=((True, "Oui"), (False, "Non"))),
        }

    @property
    def media(self):
        return super().media + Media(
            js=(
                js_module("ssa/free_links.mjs"),
                js_module("tiac/evenement_simple.mjs"),
                js_module("tiac/ars_informee.mjs"),
            ),
        )

    def __init__(self, *args, **kwargs):
        self.user = kwargs.pop("user")
        super().__init__(*args, **kwargs)
        if not self.user.agent.structure.is_ac:
            self.fields.pop("numero_rasff")
        self._add_free_links()

        today = timezone.localtime(timezone.now()).date().isoformat()
        self.fields["date_reception"].initial = today
        self.fields["date_reception"].widget.attrs["max"] = today

    def save(self, commit=True):
        if self.data.get("action") == "publish":
            self.instance.etat = WithEtatMixin.Etat.EN_COURS
            self.instance.date_publication = timezone.now()

        if not self.instance.pk:
            self.instance.createur = self.user.agent.structure
        instance = super().save(commit)
        self.save_free_links(instance)
        return instance

    def _add_free_links(self, model=None):
        instance = getattr(self, "instance", None)

        queryset = (
            EvenementSimple.objects.all()
            .order_by_numero()
            .get_user_can_view(self.user)
            .exclude(etat=EvenementSimple.Etat.BROUILLON)
        )
        if instance:
            queryset = queryset.exclude(id=instance.id)

        queryset_evenement_produit = (
            EvenementProduit.objects.all()
            .order_by_numero()
            .get_user_can_view(self.user)
            .exclude(etat=EvenementProduit.Etat.BROUILLON)
        )
        queryset_investigation_tiac = (
            InvestigationTiac.objects.all()
            .order_by_numero()
            .get_user_can_view(self.user)
            .exclude(etat=EvenementProduit.Etat.BROUILLON)
        )
        self.fields["free_link"] = MultiModelChoiceField(
            required=False,
            label="Sélectionner un objet",
            model_choices=[
                ("Enregistrement simple", queryset),
                ("Événement produit", queryset_evenement_produit),
                ("Investigation de tiac", queryset_investigation_tiac),
            ],
        )


class CompteRenduDemandeInterventionForm(BaseCompteRenduDemandeInterventionForm):
    recipients = ContactModelMultipleChoiceField(
        queryset=Contact.objects.get_tiac_structures(), label="Destinataires", required=True
    )


class EtablissementForm(DsfrBaseForm, BaseEtablissementForm, forms.ModelForm):
    template_name = "tiac/forms/etablissement.html"

    siret = forms.CharField(
        label="N° SIRET",
        label_suffix="",
        required=False,
        max_length=14,
        widget=forms.Select(attrs={"hidden": "hidden"}),
    )
    type_etablissement = forms.CharField(
        required=False,
        label="Type d'établissement",
        widget=forms.TextInput(attrs={"placeholder": "Lieu d'achat, restaurant, centre d'expédition…"}),
    )

    date_inspection = forms.DateTimeField(
        required=False,
        label="Date d'inspection",
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self["numero_resytal"].field.widget.attrs.update(
            {
                "pattern": re.sub(r"\\+", r"\\", validate_resytal.regex.pattern),
                "data-errormessage": validate_resytal.message,
                "placeholder": "25-000000",
            }
        )
        if self.instance and self.instance.siret:
            self["siret"].field.widget.choices = ((self.instance.siret, f"{self.instance.siret} (Forcer la valeur)"),)

    class Meta:
        model = Etablissement
        fields = [
            "type_etablissement",
            "siret",
            "numero_agrement",
            "autre_identifiant",
            "raison_sociale",
            "enseigne_usuelle",
            "adresse_lieu_dit",
            "commune",
            "code_insee",
            "code_postal",
            "departement",
            "pays",
            "has_inspection",
            "numero_resytal",
            "date_inspection",
            "evaluation",
            "commentaire",
        ]
        widgets = {"code_insee": forms.HiddenInput}


class EvenementSimpleTransferForm(DsfrBaseForm, forms.ModelForm):
    transfered_to = forms.ModelChoiceField(
        queryset=Structure.objects.only_DD(),
        label="Sélectionner une structure",
        required=True,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["follow_up"].initial = EvenementFollowUp.TRANSMISSION_DD

    class Meta:
        model = EvenementSimple
        fields = ["transfered_to", "follow_up"]
        widgets = {
            "follow_up": forms.HiddenInput(),
        }


class InvestigationTiacForm(DsfrBaseForm, WithFreeLinksMixin, WithLatestVersionLocking, forms.ModelForm):
    date_reception = forms.DateField(
        required=True,
        label="Date de réception",
        widget=forms.DateInput(
            format="%Y-%m-%d",
            attrs={"type": "date"},
        ),
    )
    numero_rasff = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={"placeholder": "0000.0000 ou 000000"}),
        label="N° RASFF/AAC",
    )
    evenement_origin = SEVESChoiceField(
        choices=EvenementOrigin.choices,
        label="Signalement déclaré par",
        required=False,
    )
    modalites_declaration = forms.ChoiceField(
        required=False,
        choices=ModaliteDeclarationEvenement.choices,
        widget=forms.RadioSelect,
        label="Modalités de déclaration",
    )
    numero_sivss = forms.CharField(
        required=False,
        label="N° SIVSS de l'ARS",
        widget=forms.TextInput(
            attrs={"placeholder": "000000", "pattern": r"\d{6}", "maxlength": 6, "title": "6 chiffres requis"}
        ),
    )
    follow_up = forms.ChoiceField(
        choices=InvestigationFollowUp.choices, widget=forms.RadioSelect, label="Suite donnée", required=True
    )

    nb_sick_persons = forms.IntegerField(
        required=True, min_value=0, widget=NumericTextInput, label="Nombre de malades total"
    )
    nb_sick_persons_to_hospital = forms.IntegerField(
        required=False, min_value=0, widget=NumericTextInput, label="Dont conduits à l'hôpital"
    )
    nb_dead_persons = forms.IntegerField(required=False, min_value=0, widget=NumericTextInput, label="Dont décédés")
    datetime_first_symptoms = forms.DateTimeField(
        required=False,
        label="Première date et heure d'apparition des symptômes",
        widget=forms.DateTimeInput(
            format="%Y-%m-%dT%H:%M",
            attrs={
                "type": "datetime-local",
            },
        ),
    )

    datetime_last_symptoms = forms.DateTimeField(
        required=False,
        label="Dernière date et heure d'apparition des symptômes",
        widget=forms.DateTimeInput(
            format="%Y-%m-%dT%H:%M",
            attrs={
                "type": "datetime-local",
            },
        ),
    )

    danger_syndromiques_suspectes_display = forms.ChoiceField(
        choices=DangersSyndromiques.choices,
        widget=forms.RadioSelect,
        label=mark_safe('<span class="fr-sr-only">Danger syndromique suspecté</span>'),
        required=False,
    )
    danger_syndromiques_suspectes = SimpleArrayField(
        forms.CharField(), delimiter="||", required=False, widget=forms.HiddenInput
    )
    agents_confirmes_ars = forms.MultipleChoiceField(
        label="Agent pathogène détecté sur les malades",
        help_text="Confirmation obtenue par examen clinique ou analytique des malades",
        required=False,
        choices=CategorieDanger,
        widget=TreeselectCheckbox(
            choices=CategorieDanger.treeselect_choices_with_dangers_courants(CategorieDanger.danger_courants_tiac),
            auto_select_children=False,
        ),
    )
    analyses_sur_les_malades = forms.ChoiceField(
        choices=Analyses.choices,
        widget=forms.RadioSelect(
            attrs={
                "data-action": "change->agents-pathogene#onAnalyseChange",
                "data-agents-pathogene-target": "analyses",
            }
        ),
        label="Analyses engagées sur les malades",
        required=False,
    )
    precisions = forms.CharField(
        widget=forms.TextInput(attrs={"disabled": True}), required=False, label="Précisions", help_text="Type d'analyse"
    )

    class Meta:
        model = InvestigationTiac
        fields = (
            "date_reception",
            "evenement_origin",
            "modalites_declaration",
            "numero_rasff",
            "contenu",
            "notify_ars",
            "numero_sivss",
            "follow_up",
            "nb_sick_persons",
            "nb_sick_persons_to_hospital",
            "nb_dead_persons",
            "datetime_first_symptoms",
            "datetime_last_symptoms",
            "danger_syndromiques_suspectes_display",
            "danger_syndromiques_suspectes",
            "analyses_sur_les_malades",
            "precisions",
            "agents_confirmes_ars",
            "latest_version",
        )
        widgets = {
            "notify_ars": forms.RadioSelect(choices=((True, "Oui"), (False, "Non"))),
        }

    @property
    def media(self):
        return super().media + Media(
            js=(
                js_module("core/form/widgets/treeselect_dsfr.mjs"),
                js_module("core/form/widgets/treeselect.mjs"),
                js_module("ssa/free_links.mjs"),
                js_module("tiac/etiologie.mjs"),
                js_module("tiac/agents_pathogene.mjs"),
                js_module("tiac/tiac_conclusion.mjs"),
                js_module("tiac/ars_informee.mjs"),
            ),
            css={"all": ("core/form/widgets/treeselect_dsfr.css",)},
        )

    def __init__(self, *args, **kwargs):
        self.user = kwargs.pop("user")
        super().__init__(*args, **kwargs)
        self._add_free_links()
        if not self.user.agent.structure.is_ac:
            self.fields.pop("numero_rasff")

        today = timezone.localtime(timezone.now()).date().isoformat()
        self.fields["date_reception"].initial = today
        self.fields["date_reception"].widget.attrs["max"] = today

    def clean(self):
        super().clean()
        nb_sick_persons = self.cleaned_data.get("nb_sick_persons")
        if nb_sick_persons is None:
            return

        for field, label in (
            ("nb_sick_persons_to_hospital", "conduits à l'hôpital"),
            ("nb_dead_persons", "décédés"),
        ):
            value = self.cleaned_data.get(field)
            if value is not None and value > nb_sick_persons:
                self.add_error(field, f"Le nombre de malades {label} ne peut pas dépasser le nombre total de malades.")

    def save(self, commit=True):
        if self.data.get("action") == "publish":
            self.instance.etat = WithEtatMixin.Etat.EN_COURS
            self.instance.date_publication = timezone.now()

        if not self.instance.pk:
            self.instance.createur = self.user.agent.structure
        instance = super().save(commit)
        self.save_free_links(instance)
        return instance

    def _add_free_links(self, model=None):
        instance = getattr(self, "instance", None)

        queryset = (
            InvestigationTiac.objects.all()
            .order_by_numero()
            .get_user_can_view(self.user)
            .exclude(etat=EvenementSimple.Etat.BROUILLON)
        )
        if instance:
            queryset = queryset.exclude(id=instance.id)

        queryset_evenement_produit = (
            EvenementProduit.objects.all()
            .order_by_numero()
            .get_user_can_view(self.user)
            .exclude(etat=EvenementProduit.Etat.BROUILLON)
        )
        queryset_evenement_simple = (
            EvenementSimple.objects.all()
            .order_by_numero()
            .get_user_can_view(self.user)
            .exclude(etat=EvenementProduit.Etat.BROUILLON)
        )
        self.fields["free_link"] = MultiModelChoiceField(
            required=False,
            label="Sélectionner un objet",
            model_choices=[
                ("Investigation de tiac", queryset),
                ("Enregistrement simple", queryset_evenement_simple),
                ("Événement produit", queryset_evenement_produit),
            ],
        )


class RepasSuspectForm(DsfrBaseForm, forms.ModelForm):
    template_name = "tiac/forms/repas_suspect.html"

    denomination = forms.CharField(
        label=mark_safe("<span class='label-marked'>Dénomination</span>"),
        required=True,
        help_text="Nom court permettant d'identifier le repas",
        widget=forms.TextInput(attrs={"required": "required", "placeholder": "Par ex. : dîner du 18 chez Lisette"}),
    )
    menu = forms.CharField(widget=forms.Textarea(attrs={"cols": 30, "rows": 3}), label="Menu", required=False)
    type_repas = SEVESChoiceField(
        required=True,
        choices=TypeRepas.choices,
        label="Type de repas",
        widget=SelectWithAttributeField(attrs={"required": "required"}),
    )
    datetime_repas = forms.DateTimeField(
        required=False,
        label="Date et heure du repas",
        widget=forms.DateTimeInput(
            format="%Y-%m-%dT%H:%M",
            attrs={
                "type": "datetime-local",
            },
        ),
    )
    departement = forms.ModelChoiceField(
        queryset=Departement.objects.order_by("numero").all(),
        to_field_name="numero",
        required=False,
        label="Département",
        empty_label=settings.SELECT_EMPTY_CHOICE,
    )
    type_collectivite = SEVESChoiceField(required=False, choices=TypeCollectivite.choices, label="Type de collectivité")
    motif_suspicion = forms.MultipleChoiceField(
        choices=Motif.choices,
        widget=forms.CheckboxSelectMultiple,
        required=False,
        label="Motif de suspicion du repas",
    )
    is_used_in_conclusion = forms.BooleanField(widget=forms.HiddenInput, required=False)

    class Meta:
        model = RepasSuspect
        fields = [
            "denomination",
            "menu",
            "type_repas",
            "datetime_repas",
            "nombre_participant",
            "departement",
            "type_collectivite",
            "motif_suspicion",
            "is_used_in_conclusion",
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.pk:
            self.fields["is_used_in_conclusion"].initial = self.instance.is_used_in_conclusion


class AlimentSuspectForm(DsfrBaseForm, forms.ModelForm):
    template_name = "tiac/forms/aliment_suspect.html"

    denomination = forms.CharField(
        label="Dénomination de l'aliment", required=True, widget=forms.TextInput(attrs={"required": "required"})
    )
    type_aliment = forms.ChoiceField(
        label="Type d'aliment suspecté", widget=forms.RadioSelect, choices=TypeAliment.choices, required=False
    )
    categorie_produit = forms.ChoiceField(
        required=False,
        choices=CategorieProduit,
        widget=TreeselectRadio(choices=CategorieProduit.treeselect_groups),
    )
    description_composition = forms.CharField(
        widget=forms.Textarea(attrs={"cols": 30, "rows": 3}),
        label="Description de la composition de l'aliment",
        required=False,
    )
    description_produit = forms.CharField(
        widget=forms.Textarea(attrs={"cols": 30, "rows": 3}),
        label="Description produit et emballage",
        required=False,
        help_text="Marque, n° de lot, DLC…",
    )
    motif_suspicion = forms.MultipleChoiceField(
        choices=MotifAliment.choices,
        widget=forms.CheckboxSelectMultiple,
        required=False,
        label="Motif de suspicion de l'aliment",
    )
    is_used_in_conclusion = forms.BooleanField(widget=forms.HiddenInput, required=False)

    @property
    def media(self):
        return super().media + Media(
            js=(
                js_module("core/form/widgets/treeselect_dsfr.mjs"),
                js_module("core/form/widgets/treeselect.mjs"),
            ),
            css={"all": ("core/form/widgets/treeselect_dsfr.css",)},
        )

    def clean(self):
        cleaned_data = super().clean()
        if cleaned_data["type_aliment"] == TypeAliment.CUISINE:
            cleaned_data["categorie_produit"] = ""
        return cleaned_data

    class Meta:
        model = AlimentSuspect
        fields = [
            "denomination",
            "type_aliment",
            "categorie_produit",
            "description_composition",
            "description_produit",
            "motif_suspicion",
            "is_used_in_conclusion",
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.pk:
            self.fields["is_used_in_conclusion"].initial = self.instance.is_used_in_conclusion


class AnalyseAlimentaireForm(DsfrBaseForm, forms.ModelForm):
    template_name = "tiac/forms/analyse_alimentaire.html"

    reference_prelevement = forms.CharField(
        label="Référence du prélèvement", required=True, widget=forms.TextInput(attrs={"required": "required"})
    )
    etat_prelevement = SEVESChoiceField(
        label="État du prélèvement",
        required=False,
        choices=EtatPrelevement.choices,
        widget=forms.Select,
    )

    categorie_danger = forms.MultipleChoiceField(
        label="Dangers détectés",
        required=False,
        choices=CategorieDanger,
        widget=TreeselectCheckbox(
            choices=CategorieDanger.treeselect_choices_with_dangers_courants(CategorieDanger.danger_courants_tiac),
            auto_select_children=False,
        ),
    )
    reference_souche = forms.CharField(
        required=False,
        label=" Référence souche",
        widget=forms.TextInput(attrs={"placeholder": "Sérotype, génotype, clade…"}),
    )

    @property
    def media(self):
        return super().media + Media(
            js=(
                js_module("core/form/widgets/treeselect_dsfr.mjs"),
                js_module("core/form/widgets/treeselect.mjs"),
            ),
            css={"all": ("core/form/widgets/treeselect_dsfr.css",)},
        )

    class Meta:
        model = AnalyseAlimentaire
        exclude = ("investigation",)
        widgets = {
            "sent_to_lnr_cnr": forms.RadioSelect(choices=((True, "Oui"), (False, "Non"))),
        }


class ConclusionForm(DsfrBaseForm, forms.ModelForm):
    SuspicionConclusion = SuspicionConclusion

    suspicion_conclusion = SEVESChoiceField(
        label="Conclusion de la suspicion de TIAC", choices=SuspicionConclusion, required=True
    )

    selected_hazard_confirmed = MultipleChoiceField(
        required=False,
        label="Dangers retenus",
        choices=CategorieDanger,
        widget=TreeselectCheckbox(
            choices=CategorieDanger.treeselect_choices_with_dangers_courants(CategorieDanger.danger_courants_tiac),
            attrs={"placeholder": "Choisir dans la liste d’après les résultats d’analyse", "required": True},
            auto_select_children=False,
        ),
    )
    selected_hazard_suspected = MultipleChoiceField(
        required=False,
        label="Dangers retenus",
        choices=DangersSyndromiques,
        widget=TreeselectCheckbox(
            choices=[(c[0], DangersSyndromiques(c[0]).short_name) for c in DangersSyndromiques.choices],
            attrs={"placeholder": "Choisir dans la liste parmi les dangers syndromiques", "required": True},
            auto_select_children=False,
        ),
    )

    class Meta:
        model = InvestigationTiac
        fields = (
            "suspicion_conclusion",
            "selected_hazard",
            "selected_hazard_confirmed",
            "selected_hazard_suspected",
            "conclusion_comment",
            "conclusion_repas",
            "conclusion_aliment",
        )
        labels = {
            "conclusion_repas": "Repas retenu",
            "conclusion_aliment": "Aliment retenu",
        }

    @property
    def media(self):
        return super().media + Media(
            js=(js_module("tiac/tiac_conclusion.mjs"),),
        )

    def clean_suspicion_conclusion_and_selected_hazard(self):
        suspicion_conclusion = self.cleaned_data.get("suspicion_conclusion")
        selected_hazard_confirmed = self.cleaned_data.get("selected_hazard_confirmed")
        selected_hazard_suspected = self.cleaned_data.get("selected_hazard_suspected")

        if suspicion_conclusion not in (SuspicionConclusion.CONFIRMED, SuspicionConclusion.SUSPECTED):
            self.cleaned_data["selected_hazard"] = []
        elif suspicion_conclusion == SuspicionConclusion.CONFIRMED:
            if any(item not in CategorieDanger.values for item in selected_hazard_confirmed):
                self.add_error(
                    "selected_hazard", f"La valeur doit être comprise parmis [{', '.join(CategorieDanger.labels)}]"
                )
            else:
                self.cleaned_data["selected_hazard"] = selected_hazard_confirmed
        elif suspicion_conclusion == SuspicionConclusion.SUSPECTED:
            if any(item not in DangersSyndromiques.values for item in selected_hazard_suspected):
                self.add_error(
                    "selected_hazard", f"La valeur doit être comprise parmis [{', '.join(DangersSyndromiques.labels)}]"
                )
            else:
                self.cleaned_data["selected_hazard"] = selected_hazard_suspected

        if "selected_hazard" in self.cleaned_data:
            self.instance.selected_hazard = self.cleaned_data["selected_hazard"]

    def clean(self):
        cleaned_data = super().clean()
        self.clean_suspicion_conclusion_and_selected_hazard()

        needs_repas = (SuspicionConclusion.CONFIRMED, SuspicionConclusion.SUSPECTED)
        if cleaned_data.get("suspicion_conclusion") in needs_repas and not cleaned_data.get("conclusion_repas"):
            self.add_error(
                "conclusion_repas",
                f"Le champ repas est obligatoire lorsque la conclusion est {SuspicionConclusion.CONFIRMED.label} ou {SuspicionConclusion.SUSPECTED.label}.",
            )
        return cleaned_data

    def _init_conclusion(self):
        categories_danger = list(
            danger for analyse in self.instance.analyses_alimentaires.all() for danger in analyse.categorie_danger
        )
        hazards = categories_danger + self.instance.agents_confirmes_ars
        if hazards:
            self.fields["suspicion_conclusion"].widget = SelectConclusionWithAttributeField(
                attrs={},
                choices=self.fields["suspicion_conclusion"].choices,
            )
            self.initial["suspicion_conclusion"] = SuspicionConclusion.CONFIRMED
            self.initial["selected_hazard_confirmed"] = categories_danger + self.instance.agents_confirmes_ars
        else:
            if self.instance.danger_syndromiques_suspectes:
                self.initial["suspicion_conclusion"] = SuspicionConclusion.SUSPECTED
                self.initial["selected_hazard_suspected"] = self.instance.danger_syndromiques_suspectes

        repas = self.instance.repas.all()
        if len(repas) == 1:
            self.initial["conclusion_repas"] = repas[0]
        aliments = self.instance.aliments.all()
        if len(aliments) == 1:
            self.initial["conclusion_aliment"] = aliments[0]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in ("conclusion_repas", "conclusion_aliment"):
            self[field].field.empty_label = settings.SELECT_EMPTY_CHOICE
            queryset = self[field].field.queryset
            self[field].field.queryset = (
                queryset.filter(investigation=self.instance) if self.instance.pk else queryset.none()
            )

        if self.instance.suspicion_conclusion:
            if self.instance.suspicion_conclusion == SuspicionConclusion.SUSPECTED:
                self.fields["selected_hazard_suspected"].initial = self.instance.selected_hazard
            if self.instance.suspicion_conclusion == SuspicionConclusion.CONFIRMED:
                self.fields["selected_hazard_confirmed"].initial = self.instance.selected_hazard
        else:
            self._init_conclusion()

    @cached_property
    def selected_hazard_confirmed_choices(self):
        return json.dumps(CategorieDanger.build_options())

    @cached_property
    def selected_hazard_suspected_choices(self):
        return json.dumps([{"name": label, "value": value} for value, label in DangersSyndromiques.choices_short_names])

    @cached_property
    def common_danger(self):
        return DANGERS_COURANTS
