import datetime
from functools import cached_property
import io
from urllib.parse import urlencode

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.mixins import UserPassesTestMixin
from django.contrib.contenttypes.models import ContentType
from django.forms import Media
from django.forms.models import model_to_dict
from django.http import Http404, HttpResponse, HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.views import View
from django.views.generic import CreateView, DetailView, ListView, UpdateView
from django.views.generic.edit import ModelFormMixin, ProcessFormView
from docxtpl import DocxTemplate

from core.mixins import (
    MediaDefiningMixin,
    WithAddUserContactsMixin,
    WithBlocCommunMixin,
    WithClotureContextMixin,
    WithDocumentExportContextMixin,
    WithFinDeSuiviMixin,
    WithFormErrorsAsMessagesMixin,
    WithFormsetInvalidMixin,
    WithFreeLinksListInContextMixin,
)
from core.models import Export
from sa.forms.evenement import EvenementAnimalForm, MassActionForm
from sa.formsets import AnalyseFormSet, EspeceConcerneeFormSet, VeterinaireFormSet
from sa.models import Espece, EvenementAnimal, Maladie
from sa.models.evenement import StatutAnimal, TypeDetenteur
from sa.notifications import notify_bsa

from ..tasks import export_sa_task
from .mixins import WithFilteredListMixin


class EvenementListView(WithFilteredListMixin, MediaDefiningMixin, ListView):
    model = EvenementAnimal
    paginate_by = 100

    def get_media(self, **context_data) -> Media:
        media = super().get_media(**context_data)
        if "filter" in context_data:
            media += context_data["filter"].form.media

        media += context_data["mass_action_form"].media
        return media

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["filter"] = self.filter
        context["filter_full_mode"] = self.filter.mode == "full"
        context["can_change_filter_mode"] = not self.request.user.agent.structure.is_ac
        context["total_object_count"] = self.get_raw_queryset().count()
        context["voluminous_extract_threshold"] = settings.VOLUMINOUS_EXTRACT_THRESHOLD

        for evenement in context["evenementanimal_list"]:
            etat_data = evenement.get_etat_data_from_fin_de_suivi(evenement.has_fin_de_suivi)
            evenement.etat = etat_data["etat"]
            evenement.readable_etat = etat_data["readable_etat"]

        context["mass_action_form"] = MassActionForm(queryset=context["page_obj"].object_list)
        context["content_type"] = ContentType.objects.get_for_model(EvenementAnimal)
        context["can_mass_cloturer"] = EvenementAnimal.can_be_cloture_by(self.request.user)
        query_without_page = self.request.GET.copy()
        query_without_page.pop("page", None)
        context["query_without_page"] = query_without_page.urlencode()
        return context


class EvenementAnimalBaseView(
    WithFormErrorsAsMessagesMixin,
    MediaDefiningMixin,
    WithFormsetInvalidMixin,
    WithAddUserContactsMixin,
    ModelFormMixin,
    ProcessFormView,
):
    template_name = "sa/evenement_animal_form.html"
    form_class = EvenementAnimalForm
    model = EvenementAnimal

    @cached_property
    def analyse_formset(self):
        return AnalyseFormSet(**self.get_analyse_formset_kwargs())

    def get_analyse_formset_kwargs(self):
        kwargs = {
            "form_kwargs": {
                "maladie_initial": self.request.GET.get("maladie"),
                "especes_concernees_formset": None if self.has_light_display else self.especes_concernees_formset,
            }
        }
        if self.object:
            kwargs["instance"] = self.object
        if self.request.POST:
            kwargs["data"] = self.request.POST
        return kwargs

    @cached_property
    def veterinaire_formset(self):
        return VeterinaireFormSet(**self.get_veterinaire_formset_kwargs())

    def get_veterinaire_formset_kwargs(self):
        kwargs = {"form_kwargs": {"especes_concernees_formset": self.especes_concernees_formset}}
        if self.object:
            kwargs["instance"] = self.object
        if self.request.POST:
            kwargs["data"] = self.request.POST
        return kwargs

    def get_especes_concernees_formset_kwargs(self):
        kwargs = {"prefix": "especes_concernees"}
        if self.object:
            kwargs["instance"] = self.object
            kwargs["statut_animal"] = self.object.statut_animal
        else:
            kwargs["initial"] = [{"espece": self.request.GET.get("espece")}]
            kwargs["statut_animal"] = self.request.GET.get("statut_animal")
        if self.request.method == "POST":
            kwargs["data"] = self.request.POST
        return kwargs

    @cached_property
    def especes_concernees_formset(self):
        return EspeceConcerneeFormSet(**self.get_especes_concernees_formset_kwargs())

    def get_object(self, queryset=None):
        if hasattr(self, "object"):
            return self.object
        if not self.kwargs.get(self.pk_url_kwarg):
            return None

        if queryset is None:
            queryset = self.get_queryset()
        try:
            self.object = queryset.select_related("maladie", "espece").get(pk=self.kwargs[self.pk_url_kwarg])
            return self.object
        except (ValueError, EvenementAnimal.DoesNotExist):
            raise Http404("Évènement animal non trouvé")

    @cached_property
    def has_light_display(self):
        raise NotImplementedError

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["has_light_display"] = self.has_light_display
        return kwargs

    def get_media(self, **context_data) -> Media:
        media = context_data["form"].media + self.analyse_formset.media
        if not self.has_light_display:
            media += self.veterinaire_formset.media + self.especes_concernees_formset.media
        return media

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["analyse_formset"] = self.analyse_formset
        if not self.has_light_display:
            context["veterinaire_formset"] = self.veterinaire_formset
            context["especes_concernees_formset"] = self.especes_concernees_formset
        return context

    def post(self, request, *args, **kwargs):
        if not hasattr(self, "object"):
            self.object = self.get_object()

        if not self.analyse_formset.is_valid():
            return self.formset_invalid(
                self.analyse_formset,
                "Erreurs dans le(s) formulaire(s) Analyse",
                "Erreur dans le formulaire analyse",
            )

        if not self.has_light_display and not self.veterinaire_formset.is_valid():
            return self.formset_invalid(
                self.veterinaire_formset,
                "Erreurs dans le(s) formulaire(s) Vétérinaire",
                "Erreur dans le formulaire vétérinaire",
            )

        if not self.has_light_display and not self.especes_concernees_formset.is_valid():
            return self.formset_invalid(
                self.especes_concernees_formset,
                "Erreurs dans le(s) formulaire(s) espèces concernées et exposées",
                "Erreur dans le formulaire espèces concernées et exposées",
            )

        form = self.get_form()
        if not form.is_valid():
            return self.form_invalid(form)
        return self.form_valid(form)

    def form_valid(self, form):
        was_draft = self.object is None or self.object.is_draft
        self.object = form.save()
        if not self.has_light_display:
            # Especes concernees must be saved first, as they may be linked to veterinaires and analyses
            self.especes_concernees_formset.instance = self.object
            self.especes_concernees_formset.save()
            self.veterinaire_formset.instance = self.object
            self.veterinaire_formset.save()
        self.analyse_formset.instance = self.object
        self.analyse_formset.save()
        self.add_user_contacts(self.object)
        if was_draft or "statut_evenement" in form.changed_data:
            notify_bsa(self.object)
        messages.success(self.request, self.get_success_message())
        return HttpResponseRedirect(self.object.get_absolute_url())


class EvenementAnimalCreationView(EvenementAnimalBaseView, CreateView):
    @cached_property
    def evenement_source(self):
        pk = self.request.GET.get("evenement_source")
        if not pk:
            return None
        try:
            evenement = EvenementAnimal.objects.get(pk=pk)
        except (ValueError, EvenementAnimal.DoesNotExist):
            raise Http404("Fiche non trouvée")
        if not evenement.can_user_access(self.request.user):
            raise Http404("Fiche non trouvée")
        return evenement

    @property
    def should_copy_evenement_source(self):
        return self.evenement_source is not None and self.request.method == "GET"

    @cached_property
    def maladie(self):
        return Maladie.objects.get(pk=self.request.GET.get("maladie"))

    @cached_property
    def has_light_display(self):
        return self.maladie.allows_light_display

    def get_initial(self):
        initial = super().get_initial()
        if self.should_copy_evenement_source:
            source = self.evenement_source
            fields = [f for f in EvenementAnimalForm.Meta.fields if f not in ("maladie", "espece", "statut_animal")]
            initial.update({field: getattr(source, field) for field in fields})
            initial["type_detenteur"] = (
                TypeDetenteur.PARTICULIER if source.nom_particulier else TypeDetenteur.ETABLISSEMENT
            )
        return initial

    def get_analyse_formset_kwargs(self):
        kwargs = super().get_analyse_formset_kwargs()
        if self.should_copy_evenement_source:
            analyses = self.evenement_source.analyses.exclude(maladie=self.evenement_source.maladie)
            kwargs["initial"] = [
                {
                    **model_to_dict(analyse, exclude=["id", "evenement", "espece_concernee"]),
                    "espece_concernee": self.especes_concernees_source_prefixes_by_pk.get(analyse.espece_concernee_id),
                }
                for analyse in analyses
            ]
        return kwargs

    @cached_property
    def especes_concernees_source(self):
        return sorted(
            self.evenement_source.especes_exposees.all(),
            key=lambda espece_concernee: espece_concernee.espece_id != self.evenement_source.espece_id,
        )

    @cached_property
    def especes_concernees_source_prefixes_by_pk(self):
        return {
            espece_concernee.pk: self.especes_concernees_formset.add_prefix(index)
            for index, espece_concernee in enumerate(self.especes_concernees_source)
        }

    def get_veterinaire_formset_kwargs(self):
        kwargs = super().get_veterinaire_formset_kwargs()
        if self.should_copy_evenement_source:
            prefixes_by_pk = self.especes_concernees_source_prefixes_by_pk
            kwargs["initial"] = [
                {
                    **model_to_dict(veterinaire, exclude=["id", "evenement", "especes_concernees"]),
                    "departement": veterinaire.departement,
                    "especes_concernees": [
                        prefixes_by_pk[espece_concernee.pk]
                        for espece_concernee in veterinaire.especes_concernees.all()
                        if espece_concernee.pk in prefixes_by_pk
                    ],
                }
                for veterinaire in self.evenement_source.veterinaires.prefetch_related("especes_concernees")
            ]
        return kwargs

    def get_especes_concernees_formset_kwargs(self):
        kwargs = super().get_especes_concernees_formset_kwargs()
        if self.should_copy_evenement_source:
            kwargs["initial"] = [
                {
                    **model_to_dict(espece_concernee, exclude=["id", "evenement", "situation_unite_regle"]),
                    "type_lieu": espece_concernee.type_lieu,
                    "mode_elevage": espece_concernee.mode_elevage,
                    "type_production": espece_concernee.type_production,
                    "type_elevage": espece_concernee.type_elevage,
                }
                for espece_concernee in self.especes_concernees_source
            ] or kwargs["initial"]
        return kwargs

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["user"] = self.request.user
        kwargs["maladie"] = self.request.GET.get("maladie")
        kwargs["espece"] = self.request.GET.get("espece")
        kwargs["statut_animal"] = self.request.GET.get("statut_animal")
        kwargs["structure"] = self.request.user.agent.structure
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["maladie"] = self.maladie
        context["espece"] = Espece.objects.get(pk=self.request.GET.get("espece"))
        context["statut_animal"] = StatutAnimal(self.request.GET.get("statut_animal"))
        if self.evenement_source:
            content_type = ContentType.objects.get_for_model(self.evenement_source)
            context["evenement_source_free_link"] = {
                "value": f"{content_type.pk}-{self.evenement_source.pk}",
                "label": str(self.evenement_source),
            }
        return context

    def form_valid(self, form):
        form.instance.evenement_source = self.evenement_source
        return super().form_valid(form)

    def get_success_message(self):
        return (
            "L’évènement a été publié avec succès."
            if self.object.is_published
            else "L’évènement a été créé avec succès."
        )


class EvenementAnimalUpdateView(UserPassesTestMixin, EvenementAnimalBaseView, UpdateView):
    def test_func(self):
        return self.get_object().can_be_modified(self.request.user)

    def get_object(self, queryset=None):
        if not hasattr(self, "object") or self.object is None:
            self.object = super().get_object(queryset)
        return self.object

    @cached_property
    def has_light_display(self):
        return self.object.has_light_display

    def get_initial(self):
        initial = super().get_initial()
        # Displays the correct type of detenteur when editing the evenement
        initial["type_detenteur"] = (
            TypeDetenteur.PARTICULIER if self.object.nom_particulier else TypeDetenteur.ETABLISSEMENT
        )
        return initial

    def get_analyse_formset_kwargs(self):
        kwargs = super().get_analyse_formset_kwargs()
        kwargs["form_kwargs"]["maladie_initial"] = self.object.maladie_id
        return kwargs

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["user"] = self.request.user
        kwargs["maladie"] = self.object.maladie_id
        kwargs["espece"] = self.object.espece_id
        kwargs["statut_animal"] = self.object.statut_animal
        kwargs["structure"] = self.request.user.agent.structure
        kwargs["latest_version"] = self.object.latest_version.pk if self.object.latest_version else 0
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["maladie"] = self.object.maladie
        context["espece"] = self.object.espece
        context["statut_animal"] = StatutAnimal(self.object.statut_animal)
        return context

    def get_success_message(self):
        if self.request.POST.get("action") == "publish":
            return "L’évènement a été publié avec succès."
        return "L’évènement a bien été modifié."


class EvenementAnimalDetailsView(
    UserPassesTestMixin,
    WithBlocCommunMixin,
    WithFreeLinksListInContextMixin,
    WithClotureContextMixin,
    WithFinDeSuiviMixin,
    DetailView,
):
    model = EvenementAnimal
    template_name = "sa/evenement_animal_details.html"

    def test_func(self):
        return self.get_object().can_user_access(self.request.user)

    def get_queryset(self):
        return EvenementAnimal.objects.all()

    def get_object(self, queryset=None):
        if hasattr(self, "object"):
            return self.object

        if queryset is None:
            queryset = self.get_queryset()
        try:
            self.object = queryset.get(pk=self.kwargs["pk"])
            return self.object
        except (ValueError, EvenementAnimal.DoesNotExist):
            raise Http404("Fiche non trouvée")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        contact = self.request.user.agent.structure.contact_set.get()
        context["etat"] = self.object.get_etat_data_for_contact(contact)
        context["can_publish"] = self.get_object().can_publish(self.request.user)
        context["content_type"] = ContentType.objects.get_for_model(self.object)
        context["latest_version"] = self.object.latest_version
        context["can_be_deleted"] = self.get_object().can_be_deleted(self.request.user)
        context["can_be_modified"] = self.object.can_be_modified(self.request.user)
        context["display_warning_modification"] = self.object.display_warning_modification(self.request.user)
        context["detected_maladie_alerts"] = self.get_detected_maladie_alerts()
        return context

    def get_detected_maladie_alerts(self):
        creation_url = reverse("sa:evenement-animal-creation")
        return [
            {
                "maladie": maladie,
                "creation_url": f"{creation_url}?"
                + urlencode(
                    {
                        "maladie": maladie.pk,
                        "espece": self.object.espece_id,
                        "statut_animal": self.object.statut_animal,
                        "evenement_source": self.object.pk,
                    }
                ),
            }
            for maladie in self.object.detected_maladies_without_evenement_enfant
        ]


class EvenementAnimalDocumentExportView(WithDocumentExportContextMixin, UserPassesTestMixin, View):
    http_method_names = ["post"]

    def dispatch(self, request, pk=None, *args, **kwargs):
        self.object = get_object_or_404(EvenementAnimal, pk=pk)
        return super().dispatch(request, *args, **kwargs)

    def post(self, request):
        doc = DocxTemplate("sa/doc_templates/evenement_animal.docx")
        sub_doc = doc.new_subdoc(self.create_document_bloc_commun())
        context = {
            "object": self.object,
            "free_links": self.get_free_links_numbers(),
            "bloc_commun": sub_doc,
            "now": datetime.datetime.now(),
        }
        doc.render(context)

        file_stream = io.BytesIO()
        doc.save(file_stream)
        file_stream.seek(0)

        response = HttpResponse(
            file_stream.getvalue(),
            content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        )
        response["Content-Disposition"] = f"attachment; filename=evenement_animal_{self.object.numero}.docx"
        return response

    def test_func(self):
        return self.object.can_user_access(self.request.user)


class CSVExportView(WithFilteredListMixin, View):
    http_method_names = ["post"]

    def get_export_task(self):
        return export_sa_task

    def get_success_url(self):
        return reverse("sa:evenement-liste")

    def post(self, request):
        queryset = self.get_queryset()
        task = Export.objects.create(object_ids=list(queryset.values_list("id", flat=True)), user=request.user)
        self.get_export_task().delay_on_commit(task.id)
        messages.success(
            request, "Votre demande d'export a bien été enregistrée, vous recevrez un mail quand le fichier sera prêt."
        )
        allowed_keys = list(self.filter.get_filters().keys()) + ["order_by", "order_dir"]
        allowed_params = {k: v for k, v in request.GET.items() if k in allowed_keys}
        return HttpResponseRedirect(f"{self.get_success_url()}?{urlencode(allowed_params)}")
