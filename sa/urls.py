from django.urls import path

from .views import (
    EvenementAnimalCreationView,
    EvenementAnimalDetailsView,
    EvenementAnimalDocumentExportView,
    EvenementAnimalUpdateView,
    EvenementListView,
    ImportView,
)
from .views.api import FindFreeLinksView, GetMassActionPks, GetMassActionStatus
from .views.evenement import CSVExportView

app_name = "sa"
urlpatterns = [
    path(
        "evenements/",
        EvenementListView.as_view(),
        name="evenement-liste",
    ),
    path(
        "imports/",
        ImportView.as_view(),
        name="import",
    ),
    path(
        "evenement-animal/creation",
        EvenementAnimalCreationView.as_view(),
        name="evenement-animal-creation",
    ),
    path(
        "evenement-animal/<int:pk>/",
        EvenementAnimalDetailsView.as_view(),
        name="evenement-animal-details",
    ),
    path(
        "evenement-animal/<int:pk>/modification/",
        EvenementAnimalUpdateView.as_view(),
        name="evenement-animal-update",
    ),
    path(
        "evenement-animal/<int:pk>/document/",
        EvenementAnimalDocumentExportView.as_view(),
        name="evenement-animal-export-document",
    ),
    path(
        "api/freelinks/recherche/",
        FindFreeLinksView.as_view(),
        name="find-free-link",
    ),
    path(
        "api/mass-action/status/",
        GetMassActionStatus.as_view(),
        name="mass-action-status",
    ),
    path(
        "api/mass-action/pks/",
        GetMassActionPks.as_view(),
        name="mass-action-pks",
    ),
    path(
        "export/csv/",
        CSVExportView.as_view(),
        name="export-csv",
    ),
]
