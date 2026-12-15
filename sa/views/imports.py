from django.http import JsonResponse
from django.views.generic import TemplateView

from sa.forms.imports import ImportForm
from sa.import_csv import EmptyFileError, MissingColumnsError, parse_csv
from sa.models import Import

EMPTY_FILE_ERROR = "Le fichier ne contient aucune ligne à importer."


class ImportView(TemplateView):
    template_name = "sa/import.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["form"] = ImportForm()
        queryset = Import.objects.filter(createur_structure=self.request.user.agent.structure)
        queryset = queryset.select_related("createur_structure", "createur_agent").prefetch_related("maladies")
        queryset = queryset.order_by("-date_creation")
        last_import = queryset.first()
        if last_import:
            last_import.displayed_maladies = ", ".join([m.acronym for m in last_import.maladies.all()])
        context["last_import"] = last_import
        context["previous_imports"] = queryset[1:]
        return context

    def post(self, request, *args, **kwargs):
        form = ImportForm(request.POST, request.FILES)
        if form.has_error("file", "empty"):
            return JsonResponse({"error": EMPTY_FILE_ERROR}, status=400)
        if not form.is_valid():
            return JsonResponse({"error": "Veuillez sélectionner un fichier au format .csv."}, status=400)

        try:
            plan = parse_csv(form.cleaned_data["file"], request.user)
        except MissingColumnsError as error:
            return JsonResponse({"error": f"Colonnes manquantes dans le fichier : {error}."}, status=400)
        except EmptyFileError:
            return JsonResponse({"error": EMPTY_FILE_ERROR}, status=400)

        if self.request.POST.get("action") == "test":
            return JsonResponse(plan.summary())

        if self.request.POST.get("action") == "create":
            csv_import = form.save(commit=False)
            csv_import.createur_agent = request.user.agent
            csv_import.createur_structure = request.user.agent.structure
            csv_import.nom_fichier = form.cleaned_data["file"].name

            # Apply needs an already saved object
            csv_import.save()
            results, errors = plan.apply(csv_import, request.user)

            csv_import.results = results
            csv_import.errors = errors
            csv_import.save()
            csv_import.maladies.set(plan.maladies)

            return JsonResponse(results)
        raise NotImplementedError
