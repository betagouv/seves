from collections import OrderedDict, defaultdict

from bs4 import BeautifulSoup
from django import forms
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError
from django.forms import Media
from django.forms.utils import ErrorList
from django.utils import timezone
from django.utils.safestring import mark_safe
from django_countries.fields import CountryField
from dsfr.forms import DsfrBaseForm

from core.constants import Domains, Visibilite
from core.fields import (
    AdresseLieuDitField,
    ContactModelMultipleChoiceField,
    DSFRRadioButton,
    MessageContentField,
    MessageObjectField,
    SEVESChoiceField,
)
from core.form_mixins import DSFRForm
from core.html import filter_tags_and_attributes, replace_ol_elements_with_ul
from core.models import Contact, Departement, Document, Message, Structure
from core.validators import MAX_UPLOAD_SIZE_BYTES, MAX_UPLOAD_SIZE_MEGABYTES
from core.widgets import TreeselectCheckbox, TreeselectGroup, TreeselectItem

User = get_user_model()


class BaseDocumentUploadForm(DsfrBaseForm, forms.ModelForm):
    nom = forms.CharField(
        label="Intitulé du document",
        widget=forms.TextInput(attrs={"maxlength": 256, "required": True}),
    )
    document_type = SEVESChoiceField(
        choices=Document.TypeDocument.choices,
        label="Type de document",
        widget=forms.Select(attrs={"required": True}),
    )
    description = forms.CharField(
        widget=forms.Textarea(attrs={"cols": 30, "rows": 4}), label="Commentaire - facultatif", required=False
    )
    file = forms.FileField(label="Ajouter un document", widget=forms.FileInput)

    @property
    def media(self):
        return super().media + Media(css={"all": ("core/form/document_upload.css",)})

    def __init__(self, user, related_to, allowed_document_types, *args, **kwargs):
        self.user = user
        self.related_to = related_to
        self.allowed_document_types = allowed_document_types

        super().__init__(*args, **kwargs)

        self.fields["document_type"].choices = [
            ("", settings.SELECT_EMPTY_CHOICE),
            *[(c.value, c.label) for c in self.allowed_document_types],
        ]

    def clean_file(self):
        file = self.cleaned_data.get("file")
        if not file:
            return
        if file.size > MAX_UPLOAD_SIZE_BYTES:
            raise forms.ValidationError(f"La taille du fichier ne doit pas dépasser {MAX_UPLOAD_SIZE_MEGABYTES}Mo")
        return file

    def full_clean(self):
        super().full_clean()
        # Move errors related to the `file` field so they are visible on `nom` field
        for error in self.errors.pop("file", []):
            self.add_error("nom", error)

        for field in self.errors:
            self.fields[field].widget.attrs["autofocus"] = "true"

    class Meta:
        model = Document
        fields = ["nom", "document_type", "description", "file"]


class DocumentUploadForm(BaseDocumentUploadForm):
    template_name = "core/form/document_upload.html"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["content_type"].widget = forms.HiddenInput()
        self.initial["content_type"] = ContentType.objects.get_for_model(self.related_to)
        self.fields["object_id"].widget = forms.HiddenInput()
        self.initial["object_id"] = self.related_to.pk

    def clean(self):
        self.instance.content_object = self.cleaned_data["content_type"].get_object_for_this_type(
            pk=self.cleaned_data["object_id"]
        )
        return super().clean()

    def save(self, commit=True):
        agent = self.user.agent
        self.instance.created_by = agent
        self.instance.created_by_structure = agent.structure
        self.instance._user = self.user
        return super().save(commit)

    class Meta(BaseDocumentUploadForm.Meta):
        fields = (*BaseDocumentUploadForm.Meta.fields, "content_type", "object_id")


class DocumentEditForm(DSFRForm, forms.ModelForm):
    nom = forms.CharField(
        help_text="Nommer le document de manière claire et compréhensible pour tous",
        label="Intitulé du document",
        widget=forms.TextInput(attrs={"maxlength": 256}),
    )
    document_type = forms.ChoiceField(choices=Document.TypeDocument, label="Type de document")
    description = forms.CharField(
        widget=forms.Textarea(attrs={"cols": 30, "rows": 4}), label="Commentaire - facultatif", required=False
    )

    def __init__(self, *args, allowed_document_types, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["document_type"].choices = [
            ("", settings.SELECT_EMPTY_CHOICE),
            *[(c.value, c.label) for c in allowed_document_types],
        ]

    class Meta:
        model = Document
        fields = ["nom", "document_type", "description"]


class CommonMessageForm(forms.ModelForm):
    show_placeholder = True
    send_button_label = "Envoyer"

    def __init__(
        self,
        sender,
        obj,
        data=None,
        files=None,
        auto_id="id_%s",
        prefix=None,
        initial=None,
        error_class=ErrorList,
        label_suffix=None,
        empty_permitted=False,
        instance=None,
        use_required_attribute=None,
        renderer=None,
    ):
        if not instance or not instance.pk:
            raise TypeError("You need to pass a saved `instance`")

        self.sender = sender
        self.obj = obj
        self.is_published_update = instance.is_finalise
        super().__init__(
            data,
            files,
            auto_id,
            prefix,
            initial,
            error_class,
            label_suffix,
            empty_permitted,
            instance,
            use_required_attribute,
            renderer,
        )

    def _add_files_inputs(self, data, files):
        document_types = {k: v for k, v in data.items() if k.startswith("document_type_")}
        documents = {k: v for k, v in files.items() if k.startswith("document_file_")}

        if len(document_types) != len(documents):
            raise ValidationError("Il n'y a pas le même nombre de documents et de type de documents.")

        for key, value in document_types.items():
            self.fields[key] = forms.ChoiceField(initial=value, choices=Document.TypeDocument)
            document_number = key.split("_")[-1]
            document_field = forms.FileField(initial=documents[f"document_file_{document_number}"])
            self.fields[f"document_{document_number}"] = document_field

            if data.get(f"document_name_{document_number}"):
                document_name = forms.CharField(initial=data.get(f"document_name_{document_number}"))
                self.fields[f"document_name_{document_number}"] = document_name

            if data.get(f"document_comment_{document_number}"):
                document_comment = forms.CharField(initial=data.get(f"document_comment_{document_number}"))
                self.fields[f"document_comment_{document_number}"] = document_comment

    def _get_fin_suivi_emails(self, obj):
        if hasattr(self, "_fin_suivi_emails"):
            return self._fin_suivi_emails

        self._fin_suivi_emails = Contact.objects.get_emails_in_fin_de_suivi_for_object(obj)
        return self._fin_suivi_emails

    def _get_structures(self, obj):
        if hasattr(self, "_structures"):
            return self._structures
        self._structures = (
            obj.contacts.structures_only()
            .exclude(structure=self.sender.agent.structure)
            .exclude(email__in=self._get_fin_suivi_emails(obj))
        )
        self._structures = self._structures.select_related("structure")
        return self._structures

    def _get_contacts(self, obj):
        if hasattr(self, "_contacts"):
            return self._contacts
        self._contacts = (
            obj.contacts.exclude(structure=self.sender.agent.structure)
            .exclude(agent=self.sender.agent)
            .exclude(email__in=self._get_fin_suivi_emails(obj))
        )
        self._contacts = self._contacts.select_related("agent__structure")
        return self._contacts

    def _build_label_with_shortcuts(self, label_text, obj, with_contacts=False, prefix="destinataires"):
        structure_ids = ",".join([str(c.id) for c in self._get_structures(obj)])
        html_parts = [f"{label_text}"]
        if with_contacts:
            contact_ids = ",".join([str(c.id) for c in self._get_contacts(obj)])
            html_parts.append(
                f"<p class='fr-mb-1v'>"
                f"<a href='#' data-action='message-form#onShortcut{prefix.title()}:stop:prevent' class='fr-link {prefix}-contacts-shortcut' "
                f"data-contacts='{contact_ids}'>Ajouter tous les contacts de la fiche</a></p>"
            )
        html_parts.append(
            f"<p class='fr-mb-2v'>"
            f"<a href='#' data-action='message-form#onShortcut{prefix.title()}:stop:prevent' class='fr-link {prefix}-shortcut' "
            f"data-structures='{structure_ids}' data-contacts='{structure_ids}'>Ajouter seulement les structures de la fiche</a></p>"
        )
        return mark_safe("\n".join(html_parts))

    def _get_recipients_label(self, obj):
        return self._build_label_with_shortcuts(
            mark_safe('<span class="label-marked">Destinataires</span>'), obj, with_contacts=True
        )

    def _get_recipients_copy_label(self, obj):
        return self._build_label_with_shortcuts("Copie", obj, with_contacts=True, prefix="copie")

    def _get_recipients_structures_only_label(self, obj):
        return self._build_label_with_shortcuts(mark_safe('<span class="label-marked">Destinataires</span>'), obj)

    def _add_related_objects(self):
        self.instance.status = self.status
        if self.is_published_update:
            return
        self.instance.sender = self.sender
        self.instance.sender_structure = self.sender.agent.structure

    def clean(self):
        super().clean()
        self.status = self.data.get("action", self.data.get("status"))
        if self.status not in Message.Status:
            raise NotImplementedError
        if self.is_published_update:
            self.status = Message.Status.FINALISE

    def handle_files(self, kwargs):
        if kwargs.get("data") and kwargs.get("files"):
            self._add_files_inputs(kwargs.get("data"), kwargs.get("files"))

    def set_labels(self):
        for field in self:
            field.label = self.fields[field.name].label

    def _add_object_field(self, obj, message_type):
        sender = self.instance.sender if self.is_published_update and self.instance.sender else self.sender
        field = MessageObjectField(obj, Message.get_email_type_display_from_value(message_type), sender)
        new_field = ("message_object", field)
        fields = list(self.fields.items())
        index = next(i for i, (name, _) in enumerate(fields) if name == "title")
        fields.insert(index, new_field)
        self.fields = OrderedDict(fields)

    def clean_content(self):
        soup = BeautifulSoup(self.cleaned_data["content"], "html.parser")
        filter_tags_and_attributes(soup)
        replace_ol_elements_with_ul(soup)
        return str(soup)


class BasicMessageForm(CommonMessageForm, DsfrBaseForm):
    page_title = "Nouveau message"
    recipients = ContactModelMultipleChoiceField(queryset=Contact.objects.none(), label="Destinataires")
    recipients_copy = ContactModelMultipleChoiceField(queryset=Contact.objects.none(), required=False, label="Copie")
    message_object = None
    content = MessageContentField()

    def __init__(self, *args, sender, obj, **kwargs):
        super().__init__(*args, sender=sender, obj=obj, **kwargs)
        self._add_object_field(obj, Message.MESSAGE)
        queryset = (
            Contact.objects.with_structure_and_agent()
            .can_be_emailed()
            .select_related("agent__structure", "structure__departement", "structure__departement__region")
        )

        if hasattr(obj, "limit_contacts_to_user_from_app"):
            queryset = queryset.for_apps(obj.limit_contacts_to_user_from_app).distinct()

        self.fields["recipients"].queryset = queryset
        self.fields["recipients_copy"].queryset = queryset

        if self._get_structures(obj):
            self.fields["recipients"].label = self._get_recipients_label(obj)
            self.fields["recipients_copy"].label = self._get_recipients_copy_label(obj)

        self.handle_files(kwargs)
        self.set_labels()

    def clean(self):
        super().clean()
        self.instance.message_type = Message.MESSAGE
        self._add_related_objects()

    class Meta:
        model = Message
        fields = [
            "recipients",
            "recipients_copy",
            "title",
            "content",
        ]


class BasicMessageTreeselectForm(BasicMessageForm):
    region_html_name_prefix = "region"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["recipients"].widget = TreeselectCheckbox(
            choices=self._recipients_treeselect_choices(self.fields["recipients"].queryset),
            attrs={"placeholder": "Rechercher", "required": True, "min_search_length": 1},
        )
        self.fields["recipients_copy"].widget = TreeselectCheckbox(
            choices=self._recipients_treeselect_choices(self.fields["recipients_copy"].queryset),
            attrs={"placeholder": "Rechercher", "required": False, "min_search_length": 1},
        )

    def _recipients_treeselect_choices(self, queryset):
        ac_items, by_region, others = [], defaultdict(list), []

        for contact in queryset:
            if not contact.structure:
                continue
            item = TreeselectItem(
                value=contact.pk,
                label=contact.display_with_agent_unit,
                categorised_label=contact.display_with_agent_unit,
            )
            structure = contact.structure
            if structure.is_ac:
                ac_items.append(item)
            elif structure.region_id:
                by_region[structure.region].append(item)
            elif structure.departement_id:
                by_region[structure.departement.region].append(item)
            else:
                others.append(item)

        regions = [
            TreeselectGroup(
                value=f"region-{region.pk}",
                label=region.nom,
                categorised_label=region.nom,
                html_name_prefix=self.region_html_name_prefix,
                choices=items,
            )
            for region, items in sorted(by_region.items(), key=lambda kv: kv[0].nom)
        ]

        if others:
            regions.append(TreeselectGroup(label="Autres", categorised_label=None, choices=others))

        structures = TreeselectGroup(
            label="Structures",
            categorised_label=None,
            can_expand=False,
            choices=[
                TreeselectGroup(label="Administration centrale", categorised_label=None, choices=ac_items),
                TreeselectGroup(label="Services déconcentrés", categorised_label=None, choices=regions),
            ],
        )

        agents = TreeselectGroup(
            label="Agents",
            categorised_label=None,
            can_expand=False,
            choices=[
                TreeselectItem(
                    value=contact.pk,
                    label=contact.display_with_agent_unit,
                    categorised_label=contact.display_with_agent_unit,
                )
                for contact in queryset
                if contact.agent
            ],
        )
        return structures, agents


class NoteForm(CommonMessageForm, DsfrBaseForm):
    page_title = "Nouvelle note"
    content = MessageContentField()
    date_picked = forms.DateTimeField(
        required=False,
        label="Date et heure pour la note",
        help_text="Cette date détermine la position de la note dans le fil de suivi. Si elle n’est pas remplie elle sera fixée à la date de publication de la note",
        widget=forms.DateTimeInput(
            format="%Y-%m-%dT%H:%M",
            attrs={
                "type": "datetime-local",
            },
        ),
    )

    show_placeholder = False
    send_button_label = "Publier"

    def __init__(self, *args, sender, obj, **kwargs):
        super().__init__(*args, sender=sender, obj=obj, **kwargs)
        self._add_object_field(obj, Message.NOTE)
        if self.is_published_update:
            self.fields["date_picked"].help_text = (
                "Cette date détermine la position de la note dans le fil de suivi. "
                "Si elle n’est pas remplie, elle sera fixée à la date de modification de la note"
            )

        self.handle_files(kwargs)
        self.set_labels()

        self.fields["date_picked"].widget.attrs["max"] = f"{timezone.localdate():%Y-%m-%d}T23:59"

    def clean(self):
        super().clean()
        self.instance.message_type = Message.NOTE
        self._add_related_objects()

    class Meta:
        model = Message
        fields = ["date_picked", "title", "content"]


class PointDeSituationForm(CommonMessageForm, DsfrBaseForm):
    page_title = "Nouveau point de situation"
    help_text = "Ce point de situation sera envoyé à tous les agents et les structures en contact de cet évènement "
    content = MessageContentField()

    def __init__(self, *args, sender, obj, **kwargs):
        super().__init__(*args, sender=sender, obj=obj, **kwargs)
        self._add_object_field(obj, Message.POINT_DE_SITUATION)

        self.handle_files(kwargs)
        self.set_labels()

    def clean(self):
        super().clean()
        self.instance.message_type = Message.POINT_DE_SITUATION
        self._add_related_objects()

    def save(self, commit=True):
        instance = super().save(commit=False)
        if commit:
            instance.save()
            instance.recipients.set(self.obj.contacts.all())
        return instance

    class Meta:
        model = Message
        fields = ["title", "content"]


class DemandeInterventionForm(CommonMessageForm, DsfrBaseForm):
    page_title = "Nouvelle demande d'intervention"
    recipients = ContactModelMultipleChoiceField(queryset=Contact.objects.none(), label="Destinataires")
    recipients_copy = ContactModelMultipleChoiceField(queryset=Contact.objects.none(), required=False, label="Copie")
    content = MessageContentField()

    def __init__(self, *args, sender, obj, **kwargs):
        super().__init__(*args, sender=sender, obj=obj, **kwargs)
        self._add_object_field(obj, Message.DEMANDE_INTERVENTION)

        queryset_structures = Contact.objects.structures_only().can_be_emailed().select_related("structure")
        if hasattr(obj, "limit_contacts_to_user_from_app"):
            queryset_structures = queryset_structures.for_apps(obj.limit_contacts_to_user_from_app).distinct()

        queryset = Contact.objects.with_structure_and_agent().can_be_emailed().select_related("agent__structure")
        if hasattr(obj, "limit_contacts_to_user_from_app"):
            queryset = queryset.for_apps(obj.limit_contacts_to_user_from_app).distinct()

        self.fields["recipients"].queryset = queryset_structures
        self.fields["recipients_copy"].queryset = queryset

        if self._get_structures(obj):
            self.fields["recipients"].label = self._get_recipients_structures_only_label(obj)
            self.fields["recipients_copy"].label = self._get_recipients_copy_label(obj)

        self.handle_files(kwargs)
        self.set_labels()

    def clean(self):
        super().clean()
        self.instance.message_type = Message.DEMANDE_INTERVENTION
        self._add_related_objects()

    class Meta:
        model = Message
        fields = [
            "recipients",
            "recipients_copy",
            "title",
            "content",
        ]


class BaseCompteRenduDemandeInterventionForm(CommonMessageForm, DsfrBaseForm):
    page_title = "Nouveau compte-rendu d'intervention"
    recipients = ContactModelMultipleChoiceField(queryset=Contact.objects.none(), label="Destinataires")
    recipients_copy = ContactModelMultipleChoiceField(queryset=Contact.objects.none(), required=False, label="Copie")
    content = MessageContentField()

    def __init__(self, *args, sender, obj, **kwargs):
        super().__init__(*args, sender=sender, obj=obj, **kwargs)
        self._add_object_field(obj, Message.COMPTE_RENDU)

        queryset = Contact.objects.with_structure_and_agent().can_be_emailed().select_related("agent__structure")

        if hasattr(obj, "limit_contacts_to_user_from_app"):
            queryset = queryset.for_apps(obj.limit_contacts_to_user_from_app).distinct()

        self.fields["recipients_copy"].queryset = queryset
        if self._get_structures(obj):
            self.fields["recipients_copy"].label = self._get_recipients_copy_label(obj)

        self.handle_files(kwargs)
        self.set_labels()

    def clean(self):
        super().clean()
        self.instance.message_type = Message.COMPTE_RENDU
        self._add_related_objects()

    class Meta:
        model = Message
        fields = [
            "recipients",
            "recipients_copy",
            "title",
            "content",
        ]


class VisibiliteUpdateBaseForm(DSFRForm):
    visibilite = forms.ChoiceField(
        label="",
        widget=DSFRRadioButton(attrs={"hint_text": {choice.value: choice.label.capitalize() for choice in Visibilite}}),
    )

    def __init__(self, *args, **kwargs):
        obj = kwargs.pop("obj", None)
        super().__init__(*args, **kwargs)
        object = obj or self.instance

        locale = (Visibilite.LOCALE, Visibilite.LOCALE.capitalize())
        limitee = (Visibilite.LIMITEE, Visibilite.LIMITEE.capitalize())
        nationale = (Visibilite.NATIONALE, Visibilite.NATIONALE.capitalize())

        self.fields["visibilite"].choices = [locale, limitee, nationale]
        self.fields["visibilite"].initial = object.visibilite


class StructureAddForm(DSFRForm):
    content_id = forms.IntegerField(widget=forms.HiddenInput())
    content_type_id = forms.IntegerField(widget=forms.HiddenInput())
    contacts_structures = forms.ModelMultipleChoiceField(
        queryset=Contact.objects.none(),
        widget=forms.SelectMultiple(),
        label="Ajouter une structure",
        help_text="Saisissez quelques caractères (nom, département…) pour voir des suggestions",
        required=True,
    )

    def __init__(self, *args, **kwargs):
        obj = kwargs.pop("obj")
        super().__init__(*args, **kwargs)
        needed_group = Domains.group_for_value(obj._meta.app_label)

        structures_with_agent = Structure.objects.can_be_contacted_and_agent_has_group(needed_group)
        contact_structures_with_agent = Contact.objects.structures_only().filter(structure__in=structures_with_agent)

        forced_structures = Structure.objects.filter(force_can_be_contacted=True).distinct()
        forced_contacts = Contact.objects.filter(structure__in=forced_structures)

        queryset = contact_structures_with_agent | forced_contacts
        queryset = queryset.order_by("structure__libelle").select_related("structure")

        if obj:
            queryset = queryset.exclude(id__in=obj.contacts.values_list("id", flat=True))
        self.fields["contacts_structures"].queryset = queryset


class AgentAddForm(DSFRForm):
    content_id = forms.IntegerField(widget=forms.HiddenInput())
    content_type_id = forms.IntegerField(widget=forms.HiddenInput())
    contacts_agents = ContactModelMultipleChoiceField(
        queryset=Contact.objects.none(),
        label="Ajouter un agent",
        help_text="Saisissez quelques caractères (nom, prénom…) pour voir des suggestions",
        required=True,
    )

    def __init__(self, *args, **kwargs):
        obj = kwargs.pop("obj")
        super().__init__(*args, **kwargs)
        needed_group = Domains.group_for_value(obj._meta.app_label)
        queryset = (
            Contact.objects.can_be_emailed()
            .agents_with_group(needed_group)
            .select_related("agent", "agent__structure")
            .order_by("agent__structure__libelle", "agent__nom", "agent__prenom")
        )
        if obj:
            queryset = queryset.exclude(id__in=obj.contacts.values_list("id", flat=True))
        self.fields["contacts_agents"].queryset = queryset


class BaseEtablissementForm(forms.ModelForm):
    siret = forms.CharField(
        required=False,
        max_length=14,
        widget=forms.HiddenInput,
    )
    numero_agrement = forms.CharField(
        required=False,
        label="Numéro d'agrément",
        widget=forms.TextInput(
            attrs={"pattern": r"^(2[abAB]|\d{2,3})\.\d{2,3}\.\d{2,3}$", "placeholder": "00(0).00(0).00(0)"}
        ),
    )
    autre_identifiant = forms.CharField(required=False)
    code_insee = forms.CharField(widget=forms.HiddenInput(), required=False)
    code_postal = forms.CharField(widget=forms.HiddenInput(), required=False)
    adresse_lieu_dit = AdresseLieuDitField(choices=[], required=False)
    pays = CountryField(blank=True).formfield(label="Pays", widget=forms.Select(attrs={"class": "fr-select"}))
    departement = forms.ModelChoiceField(
        queryset=Departement.objects.order_by("numero").all(),
        to_field_name="numero",
        required=False,
        label="Département",
    )

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.fields["pays"].label_suffix = ""

        if not self.is_bound and self.instance and self.instance.pk and self.instance.adresse_lieu_dit:
            self.fields["adresse_lieu_dit"].choices = [(self.instance.adresse_lieu_dit, self.instance.adresse_lieu_dit)]

        departement_obj = self.instance.departement
        if departement_obj:
            self.initial["departement"] = departement_obj.numero
