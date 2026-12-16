import contextlib
from functools import cached_property
import io
import json
import logging
import zipfile

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.mixins import UserPassesTestMixin
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import HttpResponseRedirect
from django.http.response import Http404, HttpResponse, HttpResponseServerError, JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.utils.translation import ngettext
from django.views import View
from django.views.generic import DetailView, ListView
from django.views.generic.edit import FormView, UpdateView
import requests
import reversion
from reversion.models import Version

from core.diffs import CompareMixin, Diff, get_diff_from_comment_version

from .filters import DocumentFilter
from .forms import (
    AgentAddForm,
    DemandeInterventionForm,
    DocumentEditForm,
    DocumentUploadForm,
    NoteForm,
    PointDeSituationForm,
    StructureAddForm,
)
from .mixins import (
    AbstractMessageHandlingView,
    AllowACNotificationMixin,
    GetFicheObjectMixin,
    PreventActionIfVisibiliteBrouillonMixin,
    WithACNotificationMixin,
    WithEtatMixin,
    WithFormErrorsAsMessagesMixin,
    WithPublishMixin,
)
from .models import Contact, Document, FinSuiviContact, Message, MessageRead, user_is_referent_national
from .notifications import notify_contact_agent_added_or_removed
from .redirect import safe_redirect

logger = logging.getLogger(__name__)


class DocumentUploadView(GetFicheObjectMixin, UserPassesTestMixin, FormView):
    form_class = DocumentUploadForm
    template_name = "core/form/document_upload.html#form_content"

    def setup(self, request, *args, **kwargs):
        super().setup(request, *args, **kwargs)
        self.document = None
        with contextlib.suppress(Document.DoesNotExist):
            self.document = self.fiche_objet.documents.get(pk=self.request.POST.get("id"))

    def get_fiche_object(self):
        content_type = ContentType.objects.get(id=self.request.POST.get("content_type"))
        ModelClass = content_type.model_class()
        return get_object_or_404(
            getattr(ModelClass, "_base_objects", ModelClass), pk=self.request.POST.get("object_id")
        )

    def test_func(self):
        return self.get_fiche_object().can_add_document(self.request.user)

    def get_form_kwargs(self):
        return {
            **super().get_form_kwargs(),
            "user": self.request.user,
            "allowed_document_types": self.fiche_objet.get_allowed_document_types(),
            "related_to": self.fiche_objet,
            "data": self.request.POST,
            "files": self.request.FILES,
            "instance": self.document,
        }

    def form_invalid(self, form):
        return self.render_to_response(self.get_context_data(form=form), status=400)

    def form_valid(self, form):
        form.save()
        reversion.add_to_revision(self.fiche_objet)
        return super().render_to_response(self.get_context_data(form=form))


class DocumentDeleteView(GetFicheObjectMixin, UserPassesTestMixin, View):
    def get_fiche_object(self):
        self.document = get_object_or_404(Document, pk=self.kwargs.get("pk", self.request.POST.get("pk")))

        if isinstance(self.document.content_object, Message):
            return self.document.content_object.content_object
        return self.document.content_object

    def test_func(self):
        self.fiche_object = self.get_fiche_object()
        return self.fiche_object.can_delete_document(self.request.user)

    def post(self, request, *args, **kwargs):
        self.document.is_deleted = True
        self.document.deleted_by = self.request.user.agent
        with reversion.create_revision():
            self.document.save()
            reversion.add_to_revision(self.fiche_object)
            reversion.set_user(self.request.user)

        messages.success(request, "Le document a été marqué comme supprimé.", extra_tags="core documents")
        return (
            safe_redirect(next_url + "#tabpanel-documents-panel")
            if (next_url := request.POST.get("next", None))
            else HttpResponse(status=200)
        )


class DocumentUpdateView(GetFicheObjectMixin, UserPassesTestMixin, WithFormErrorsAsMessagesMixin, UpdateView):
    model = Document
    form_class = DocumentEditForm
    http_method_names = ["post"]

    def test_func(self) -> bool | None:
        return self.get_fiche_object().can_update_document(self.request.user)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["allowed_document_types"] = self.document.content_object.get_allowed_document_types()
        return kwargs

    def get_fiche_object(self):
        self.document = get_object_or_404(Document, pk=self.kwargs.get("pk"))
        if isinstance(self.document.content_object, Message):
            return self.document.content_object.content_object
        return self.document.content_object

    def get_success_url(self):
        return self.get_fiche_object().get_absolute_url() + "#tabpanel-documents-panel"

    def form_valid(self, form):
        form.instance._user = self.request.user
        with reversion.create_revision():
            self.object = form.save()
            reversion.add_to_revision(self.object.content_object)
            reversion.set_user(self.request.user)
        messages.success(self.request, "Le document a bien été mis à jour.", extra_tags="core documents")

        return HttpResponseRedirect(self.get_success_url())

    def form_invalid(self, form):
        super().form_invalid(form)
        return safe_redirect(self.get_success_url())


class ContactDeleteView(PreventActionIfVisibiliteBrouillonMixin, UserPassesTestMixin, View):
    def get_fiche_object(self):
        content_type = ContentType.objects.get(id=self.request.POST.get("content_type_pk"))
        ModelClass = content_type.model_class()
        self.fiche = get_object_or_404(ModelClass, pk=self.request.POST.get("fiche_pk"))
        return self.fiche

    def test_func(self):
        return self.get_fiche_object().can_delete_contact(self.request.user)

    def post(self, request, *args, **kwargs):
        contact = Contact.objects.get(pk=self.request.POST.get("pk"))
        self.fiche.contacts.remove(contact)
        notify_contact_agent_added_or_removed(contact, self.fiche, added=False, user=self.request.user)
        messages.success(request, "Le contact a bien été supprimé de la fiche.", extra_tags="core contacts")
        return safe_redirect(request.POST.get("next") + "#tabpanel-contacts-panel")


class MessageCreateView(PreventActionIfVisibiliteBrouillonMixin, UserPassesTestMixin, AbstractMessageHandlingView):
    def test_func(self) -> bool | None:
        return self.fiche_objet.can_user_access(self.request.user)

    def setup(self, request, *args, **kwargs):
        super().setup(request, *args, **kwargs)
        self.reply_message = None
        agent = self.request.user.agent
        if self.request.method == "GET":
            self.message = Message.objects.create_unsaved(agent, related_to=self.fiche_objet)
        else:
            authorized_messages = Message.objects.get_base_queryset().filter(
                sender=agent.contact_set.get(), status=Message.Status.AVANT_SAUVEGARDE
            )
            try:
                self.message = authorized_messages.get(pk=self.request.POST.get("id"))
            except Message.DoesNotExist:
                raise Http404("Message non trouvé")

    def get_fiche_object(self):
        self.fiche_object_class = ContentType.objects.get(pk=self.kwargs.get("obj_type_pk")).model_class()
        return get_object_or_404(self.fiche_object_class, pk=self.kwargs.get("obj_pk"))

    def get_form_class(self):
        mapping = {
            "message": self.basic_message_form_class,
            "note": NoteForm,
            "point_situation": PointDeSituationForm,
            "demande_intervention": DemandeInterventionForm,
            "cr_demande_intervention": self.fiche_objet.get_crdi_form(),
        }
        self.reply_id = self.request.GET.get("reply_id")
        if self.reply_id:
            return self.basic_message_form_class
        message_form = mapping.get(self.request.GET.get("type"))

        is_ac = self.request.user.agent.structure.is_ac
        if message_form == DemandeInterventionForm and not is_ac:
            raise PermissionDenied
        if message_form == self.fiche_objet.get_crdi_form() and is_ac:
            raise PermissionDenied
        return message_form

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()

        if self.request.GET.get("contact"):
            kwargs.update({"initial": {"recipients": [self.request.GET.get("contact")]}})
        if self.reply_id:
            reply_message = Message.objects.get(id=self.reply_id)
            self.reply_message = reply_message
            if reply_message.can_reply_to(self.request.user):
                title = reply_message.title
                if not reply_message.title.startswith(settings.REPLY_PREFIX):
                    title = f"{settings.REPLY_PREFIX} {reply_message.title}"
                recipients = [reply_message.sender_structure.contact_set.get()]
                recipients_copy = [reply_message.sender] if reply_message.sender else []
                if self.request.GET.get("reply_all"):
                    excluded = {self.request.user.agent.contact_set.get(), *recipients, *recipients_copy}
                    recipients += [c for c in reply_message.recipients.all() if c not in excluded]
                    recipients_copy += [
                        c for c in reply_message.recipients_copy.all() if c not in excluded and c not in recipients
                    ]
                kwargs.update(
                    {
                        "initial": {
                            "title": title,
                            "recipients": recipients,
                            "content": reply_message.get_reply_intro_text(),
                        }
                    }
                )
                if recipients_copy:
                    kwargs["initial"]["recipients_copy"] = recipients_copy
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["go_back_url"] = self.fiche_objet.get_absolute_url()
        context["message_status"] = Message.Status
        if self.reply_message:
            context["page_title"] = self.reply_message.reply_page_title
        return context

    def form_invalid(self, form):
        for _, errors in form.errors.items():
            for error in errors:
                messages.error(self.request, error)
        return HttpResponseRedirect(self.fiche_objet.get_absolute_url())


class MessageUpdateView(PreventActionIfVisibiliteBrouillonMixin, UserPassesTestMixin, AbstractMessageHandlingView):
    def test_func(self):
        return self.get_object().can_be_updated(self.request.user)

    def get_fiche_object(self):
        return self.get_object().content_object

    def get_form_class(self):
        mapping = {
            Message.MESSAGE: self.basic_message_form_class,
            Message.NOTE: NoteForm,
            Message.POINT_DE_SITUATION: PointDeSituationForm,
            Message.DEMANDE_INTERVENTION: DemandeInterventionForm,
            Message.COMPTE_RENDU: self.fiche_objet.get_crdi_form(),
        }
        return mapping.get(self.object.message_type)


class MessageDetailsView(PreventActionIfVisibiliteBrouillonMixin, UserPassesTestMixin, DetailView):
    model = Message

    def get_queryset(self):
        return Message.objects.select_related("sender__agent__structure", "sender_structure").prefetch_related(
            "recipients__agent",
            "recipients__structure",
            "recipients__agent__structure",
            "recipients_copy__agent",
            "recipients_copy__structure",
            "recipients_copy__agent__structure",
        )

    def dispatch(self, request, *args, **kwargs):
        self.message = get_object_or_404(Message, pk=self.kwargs.get("pk"))
        self.fiche = self.message.content_object
        return super().dispatch(request, *args, **kwargs)

    def test_func(self):
        return self.fiche.can_user_access(self.request.user)

    def get_fiche_object(self):
        return self.fiche

    def get(self, request, *args, **kwargs):
        MessageRead.objects.get_or_create(message=self.message, agent=request.user.agent)
        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["can_download_document"] = self.fiche.can_download_document(self.request.user)
        context["can_reply_to"] = self.message.can_reply_to(self.request.user)
        context["content_type"] = ContentType.objects.get_for_model(self.message)
        context["documents"] = self.message.documents.exclude(is_infected=True)
        downloadable_documents = [d for d in context["documents"] if (d.is_deleted is False)]
        context["document_count_for_download"] = len(downloadable_documents)
        return context


class SoftDeleteView(View):
    def post(self, request):
        content_type_id = request.POST.get("content_type_id")
        content_id = request.POST.get("content_id")

        content_type = ContentType.objects.get(pk=content_type_id).model_class()
        obj = content_type.objects.get(pk=content_id)

        try:
            obj.soft_delete(request.user)
            messages.success(request, obj.get_soft_delete_success_message())
        except AttributeError:
            messages.error(request, obj.get_soft_delete_attribute_error_message())
        except PermissionDenied:
            messages.error(request, obj.get_soft_delete_permission_error_message())

        return safe_redirect(request.POST.get("next"))


class PublishView(WithPublishMixin, View):
    def post(self, request):
        content_type_id = request.POST.get("content_type_id")
        content_id = request.POST.get("content_id")

        content_type = ContentType.objects.get(pk=content_type_id).model_class()
        obj = content_type.objects.get(pk=content_id)

        self.publish(obj, request)
        return safe_redirect(request.POST.get("next"))


class ACNotificationView(PreventActionIfVisibiliteBrouillonMixin, UserPassesTestMixin, WithACNotificationMixin, View):
    def test_func(self):
        return self.obj.can_user_access(self.request.user)

    def get_fiche_object(self):
        content_type_id = self.request.POST.get("content_type_id")
        content_id = self.request.POST.get("content_id")
        content_type = ContentType.objects.get(pk=content_type_id).model_class()
        self.obj = content_type.objects.get(pk=content_id)
        return self.obj

    def post(self, request):
        self.notify_ac(self.obj, request)
        return safe_redirect(request.POST.get("next"))


class PublishAndACNotificationView(
    WithPublishMixin, GetFicheObjectMixin, UserPassesTestMixin, WithACNotificationMixin, View
):
    def get_fiche_object(self):
        content_type_id = self.request.POST.get("content_type_id")
        content_id = self.request.POST.get("content_id")
        content_type = ContentType.objects.get(pk=content_type_id).model_class()
        obj = content_type.objects.get(pk=content_id)
        if not isinstance(obj, AllowACNotificationMixin):
            raise PermissionDenied
        return obj

    def test_func(self):
        return self.fiche_objet.can_user_access(self.request.user)

    def post(self, request):
        if not self.publish(self.fiche_objet, request):
            return safe_redirect(request.POST.get("next"))
        self.notify_ac(self.fiche_objet, request)
        return safe_redirect(request.POST.get("next"))


class StructureAddView(PreventActionIfVisibiliteBrouillonMixin, UserPassesTestMixin, View):
    http_method_names = ["post"]

    def get_fiche_object(self):
        content_type_id = self.request.POST.get("content_type_id")
        content_id = self.request.POST.get("content_id")
        model_class = ContentType.objects.get(pk=content_type_id).model_class()
        self.obj = model_class.objects.get(pk=content_id)
        return self.obj

    def test_func(self) -> bool | None:
        return self.get_fiche_object().can_add_structure(self.request.user)

    def post(self, request, *args, **kwargs):
        self.obj = self.get_fiche_object()

        form = StructureAddForm(request.POST, obj=self.obj)
        if not form.is_valid():
            messages.error(request, "Erreur lors de l'ajout de la structure.")
            return safe_redirect(self.obj.get_absolute_url() + "#tabpanel-contacts-panel")

        contacts_structures = form.cleaned_data["contacts_structures"]
        with transaction.atomic():
            for contact_structure in contacts_structures:
                self.obj.contacts.add(contact_structure)
                notify_contact_agent_added_or_removed(contact_structure, self.obj, added=True, user=self.request.user)
            if hasattr(self.obj, "update_allowed_structures_and_visibility"):
                self.obj.update_allowed_structures_and_visibility(contacts_structures)

        message = ngettext(
            "La structure a été ajoutée avec succès.",
            "Les %(count)d structures ont été ajoutées avec succès.",
            len(contacts_structures),
        ) % {"count": len(contacts_structures)}
        messages.success(request, message, extra_tags="core contacts")
        return safe_redirect(self.obj.get_absolute_url() + "#tabpanel-contacts-panel")


class AgentAddView(PreventActionIfVisibiliteBrouillonMixin, UserPassesTestMixin, View):
    http_method_names = ["post"]

    def get_fiche_object(self):
        content_type_id = self.request.POST.get("content_type_id")
        content_id = self.request.POST.get("content_id")
        model_class = ContentType.objects.get(pk=content_type_id).model_class()
        self.obj = model_class.objects.get(pk=content_id)
        return self.obj

    def test_func(self) -> bool | None:
        return self.get_fiche_object().can_add_agent(self.request.user)

    def post(self, request, *args, **kwargs):
        self.obj = self.get_fiche_object()
        form = AgentAddForm(request.POST, obj=self.obj)
        if not form.is_valid():
            messages.error(request, "Erreur lors de l'ajout de l'agent.")
            return safe_redirect(self.obj.get_absolute_url() + "#tabpanel-contacts-panel")

        contacts_agents = form.cleaned_data["contacts_agents"]
        allowed_contacts_structures_to_add = []
        with transaction.atomic():
            for contact_agent in contacts_agents:
                self.obj.contacts.add(contact_agent)
                notify_contact_agent_added_or_removed(contact_agent, self.obj, added=True, user=self.request.user)
                if not user_is_referent_national(contact_agent.agent.user):
                    contact_structure = contact_agent.get_structure_contact()
                    self.obj.contacts.add(contact_structure)
                    allowed_contacts_structures_to_add.append(contact_structure)
            if hasattr(self.obj, "update_allowed_structures_and_visibility"):
                self.obj.update_allowed_structures_and_visibility(allowed_contacts_structures_to_add)

        message = ngettext(
            "L'agent a été ajouté avec succès.",
            "Les %(count)d agents ont été ajoutés avec succès.",
            len(contacts_agents),
        ) % {"count": len(contacts_agents)}
        messages.success(request, message, extra_tags="core contacts")
        return safe_redirect(self.obj.get_absolute_url() + "#tabpanel-contacts-panel")


class CloturerView(View):
    def post(self, request, pk):
        data = self.request.POST
        content_type = ContentType.objects.get(pk=data["content_type_id"])
        object = content_type.model_class().objects.get(pk=pk)
        redirect_url = object.get_absolute_url()

        can_cloturer, error_message = object.can_be_cloture(request.user)
        if not can_cloturer:
            messages.error(request, error_message)
            return redirect(redirect_url)

        object.cloturer(request.user)
        messages.success(request, object.get_cloture_confirm_message())
        return redirect(redirect_url)


class MassActionView(View):
    """Action groupée sur les objets cochés depuis la vue de liste"""

    http_method_names = ["post"]

    @cached_property
    def model(self):
        return ContentType.objects.get(pk=self.request.POST.get("content_type")).model_class()

    def get_objects(self):
        pks = [pk for pk in self.request.POST.get("pks", "").split(",") if pk.isdigit()]
        return self.model.objects.filter(pk__in=pks)

    def redirect_to_list(self):
        url = self.model.get_list_url()
        query = self.request.POST.get("query")
        return safe_redirect(f"{url}?{query}" if query else url)

    def add_result_message(self, count, singular, plural, *, error):
        if count:
            messages.success(self.request, ngettext(singular, plural, count) % {"count": count})
        else:
            messages.error(self.request, error)


class MassCloturerView(MassActionView):
    def post(self, request):
        nb_clotures = 0
        for obj in self.get_objects():
            can_cloturer, _ = obj.can_be_cloture(request.user)
            if not can_cloturer:
                continue
            obj.cloturer(request.user)
            nb_clotures += 1

        self.add_result_message(
            nb_clotures,
            "%(count)d événement a été clôturé avec succès.",
            "%(count)d événements ont été clôturés avec succès.",
            error="Aucun événement n'a été clôturé.",
        )
        return self.redirect_to_list()


class EvenementOuvrirView(View):
    def post(self, request, pk):
        data = self.request.POST
        content_type = ContentType.objects.get(pk=data["content_type_id"])
        obj = content_type.model_class().objects.get(pk=pk)
        redirect_url = obj.get_absolute_url()
        if not obj.can_ouvrir(request.user):
            messages.error(request, "Vous ne pouvez pas ouvrir l'évènement.")
            return redirect(redirect_url)
        with transaction.atomic():
            user_contact = self.request.user.agent.structure.contact_set.get()
            if fin_suivi := obj.fin_suivi.filter(contact=user_contact).first():
                fin_suivi._user = self.request.user
                fin_suivi.delete()
            obj.publish()
            messages.success(request, f"L'événement {obj.numero} a bien été ouvert de nouveau.")
            return redirect(redirect_url)


class FinDeSuiviHandlingView(View):
    http_method_names = ["post"]

    def post(self, request):
        data = self.request.POST
        content_type = ContentType.objects.get(pk=data.get("content_type"))
        object = content_type.model_class().objects.get(pk=data.get("pk"))

        if data["mode"] == "add":
            if not FinSuiviContact.can_add_fin_de_suivi(object, self.request.user):
                messages.error(request, "Vous ne pouvez pas mettre fin au suivi de l'évènement.")
                return redirect(object.get_absolute_url())

            object.add_fin_suivi(structure=self.request.user.agent.structure, made_by=self.request.user)
            messages.success(request, "Fin de suivi réalisée avec succès.")
            return redirect(object.get_absolute_url())

        if data["mode"] == "remove":
            if not FinSuiviContact.can_remove_fin_de_suivi(object, self.request.user):
                messages.error(request, "Vous ne pouvez pas reprendre le suivi de l'évènement.")
                return redirect(object.get_absolute_url())

            object.remove_fin_suivi(self.request.user)
            messages.success(request, "La reprise de suivi a été prise en compte.")
            return redirect(object.get_absolute_url())

        raise NotImplementedError


class MassFinDeSuiviHandlingView(MassActionView):
    def post(self, request):
        mode = self.request.POST["mode"]
        if mode == "add":
            self.add_result_message(
                self.add_fin_suivi(),
                "Fin de suivi réalisée avec succès pour %(count)d événement.",
                "Fin de suivi réalisée avec succès pour %(count)d événements.",
                error="Aucune fin de suivi n'a été réalisée.",
            )
        elif mode == "remove":
            self.add_result_message(
                self.remove_fin_suivi(),
                "Suivi repris pour %(count)d événement.",
                "Suivi repris pour %(count)d événements.",
                error="Aucun suivi n'a été repris.",
            )
        else:
            raise NotImplementedError
        return self.redirect_to_list()

    def add_fin_suivi(self):
        nb_updated = 0
        for obj in self.get_objects():
            if not FinSuiviContact.can_add_fin_de_suivi(obj, self.request.user):
                continue
            obj.add_fin_suivi(structure=self.request.user.agent.structure, made_by=self.request.user)
            nb_updated += 1
        return nb_updated

    def remove_fin_suivi(self):
        nb_updated = 0
        for obj in self.get_objects():
            if not obj.is_published or not FinSuiviContact.can_remove_fin_de_suivi(obj, self.request.user):
                continue
            obj.remove_fin_suivi(self.request.user)
            nb_updated += 1
        return nb_updated


def sirene_api(request, siret: str):
    if not settings.SIRENE_API_KEY or not settings.SIRENE_API_BASE:
        return HttpResponse(status=401)

    siret = siret.replace(" ", "")[:9]

    if not siret.isnumeric() or len(siret) < 5:
        return HttpResponseServerError()

    try:
        response = requests.get(
            f"{settings.SIRENE_API_BASE.removesuffix('/')}/siret",
            params={"q": f"siren:{siret}* AND -periode(etatAdministratifEtablissement:F)", "nombre": "100"},
            headers={"X-INSEE-Api-Key-Integration": settings.SIRENE_API_KEY},
            timeout=4,
        )
        if response.status_code == 404:
            return JsonResponse({"etablissements": []})

        if response.status_code != 200:
            return HttpResponseServerError()

        return JsonResponse(response.json())
    except Exception as e:
        logger.exception(e)
        return HttpResponseServerError()


def robots_txt(request):
    rule = "Allow: /" if settings.ENVIRONMENT == "prod" else "Disallow: /"
    return HttpResponse(f"User-agent: *\n{rule}\n", content_type="text/plain")


class RevisionsListView(UserPassesTestMixin, CompareMixin, ListView):
    compare_exclude = [
        "is_infected",
        "deleted_by",
        "notification_sent",
        "last_updated",
        "date_publication",
        "bsa_notified",
    ]
    template_name = "reversion/version_list.html"

    def dispatch(self, request, *args, **kwargs):
        content_type = ContentType.objects.get(id=kwargs["content_type"])
        self.object = content_type.model_class().objects.get(pk=kwargs["pk"])
        self.handled_qs = []
        self.handled_revision_comments = []
        self.handled_deleted_objects = []
        return super().dispatch(request, *args, **kwargs)

    def test_func(self):
        return self.object.can_user_access(self.request.user)

    def get_queryset(self):
        qs = (
            Version.objects.get_for_object(self.object)
            .select_related("revision", "revision__user__agent__structure")
            .exclude(serialized_data={})
        )

        obj_ct = ContentType.objects.get_for_model(self.object)
        generic_models = [(Message, "messages"), (Document, "documents")]

        for related_model, prefetch_name in generic_models:
            related_qs = related_model.objects.filter(content_type=obj_ct, object_id=self.object.id)
            for version in qs:
                setattr(version._object_version.object, f"_prefetched_{prefetch_name}", related_qs)

        if hasattr(self.object, "get_prefetch_for_revision_list_view"):
            for name, prefetch in self.object.get_prefetch_for_revision_list_view():
                for version in qs:
                    setattr(version._object_version.object, name, prefetch)
        return qs

    def get_initial_patch(self, versions):
        etat_value = json.loads(list(versions)[-1].serialized_data)[0]["fields"]["etat"]
        readable_etat = self.object.Etat(etat_value).label
        return Diff(field="Statut", old="Vide", new=readable_etat, revision=list(versions)[-1].revision)

    def get_comment_versions(self):
        return (
            Version.objects.get_for_object(self.object)
            .select_related("revision", "revision__user__agent__structure")
            .filter(serialized_data={})
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["object"] = self.object

        versions = context["object_list"]
        if not versions:
            return context

        context["patches"] = [self.get_initial_patch(versions)]
        for i in range(1, len(versions)):
            diffs, _ = self.compare(self.object, versions[i], versions[i - 1])
            context["patches"].extend(diffs)

        for version in self.get_comment_versions():
            comment_diff = get_diff_from_comment_version(version)
            if comment_diff:
                context["patches"].append(comment_diff)

        patches = sorted(context["patches"], key=lambda x: x.date_created, reverse=True)
        for i, diff in enumerate(patches):
            if diff.new == WithEtatMixin.Etat.CLOTURE.label:
                for d in patches[:i]:
                    d.muted_action = True
                    if d.comment:
                        d.comment += " - Modifié après clôture"
                    else:
                        d.comment = "Modifié après clôture"
                break

        context["patches"] = patches
        return context


class ZipDownloadView(UserPassesTestMixin, View):
    def dispatch(self, request, *args, **kwargs):
        content_type = ContentType.objects.get(id=request.POST["content_type"])
        self.object = content_type.model_class().objects.get(pk=request.POST["pk"])
        if isinstance(self.object, Message):
            self.fiche_object = self.object.content_object
            self.is_message = True
        else:
            self.fiche_object = self.object
            self.is_message = False
        return super().dispatch(request, *args, **kwargs)

    def test_func(self):
        return self.fiche_object.can_user_access(self.request.user)

    def post(self, request, *args, **kwargs):
        if self.is_message:
            queryset = self.object.documents.all()
        else:
            documents = Document.objects.for_fiche(self.object)
            queryset = DocumentFilter(self.request.GET, queryset=documents).qs

        queryset = queryset.exclude(is_deleted=True).exclude(is_infected=None)

        buffer = io.BytesIO()

        with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as zip_file:
            now = timezone.localtime(timezone.now()).timetuple()[:6]
            for obj in queryset:
                f = obj.file
                f.open("rb")

                filename = f.name.split("/")[-1]
                info = zipfile.ZipInfo(filename)
                info.date_time = now
                with zip_file.open(info, "w") as dest:
                    for chunk in f.chunks():
                        dest.write(chunk)

                f.close()
        buffer.seek(0)

        response = HttpResponse(buffer.getvalue(), content_type="application/zip")
        response["Content-Disposition"] = f'attachment; filename="documents_{str(self.object)}.zip"'
        return response
