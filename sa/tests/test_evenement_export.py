import csv
from datetime import date
import io

from playwright.sync_api import Page, expect

from core.factories import ContactAgentFactory, ContactStructureFactory
from core.models import Export
from sa.export import SaExport
from sa.models.analyse import ResultatAnalyse
from sa.models.evenement import StatutAnimal
from sa.models.veterinaire import TypeVeterinaire
from sa.tests.factories import (
    AnalyseFactory,
    EspeceConcerneeFactory,
    EspeceFactory,
    EvenementAnimalFactory,
    LaboratoireFactory,
    MethodeAnalyseFactory,
    SituationUniteRegleFactory,
    TypageFactory,
    VeterinaireFactory,
)
from sa.tests.pages import EvenementListPage


def test_export_sa_performances_scales_on_number_of_evenement(live_server, page: Page, django_assert_num_queries):
    evenement = EvenementAnimalFactory()
    contact = ContactAgentFactory()
    ContactStructureFactory(structure=contact.agent.structure)
    task = Export.objects.create(user=contact.agent.user, object_ids=[evenement.id])

    with django_assert_num_queries(13):
        SaExport().export(task.id)

    task.refresh_from_db()
    assert task.task_done is True

    evenement_2 = EvenementAnimalFactory()
    evenement_3 = EvenementAnimalFactory()
    EspeceConcerneeFactory(evenement=evenement_2)
    EspeceConcerneeFactory(evenement=evenement_2)
    EspeceConcerneeFactory(evenement=evenement_2)
    task = Export.objects.create(user=contact.agent.user, object_ids=[evenement.id, evenement_2.id, evenement_3.id])

    with django_assert_num_queries(13):
        SaExport().export(task.id)

    task.refresh_from_db()
    assert task.task_done is True


def test_export_sa_from_ui(live_server, page: Page, settings, mailoutbox):
    settings.CELERY_TASK_ALWAYS_EAGER = True
    for numero_annee, numero_evenement in ((2025, 2), (2025, 1), (2024, 1)):
        EspeceConcerneeFactory(
            evenement=EvenementAnimalFactory(numero_annee=numero_annee, numero_evenement=numero_evenement)
        )

        search_page = EvenementListPage(page, live_server.url)
    search_page.navigate()

    search_page.annee_field.fill("2025")
    search_page.submit_search()
    search_page.submit_export()

    expect(search_page.page.get_by_text("Votre demande d'export a bien été enregistrée")).to_be_visible()

    task = Export.objects.get()
    assert task.task_done is True
    lines = task.file.read().decode("utf-8").split("\n")
    assert len(lines) == 4

    assert len(mailoutbox) == 1
    mail = mailoutbox[0]
    assert mail.subject == "[Sèves] Votre export est prêt"


def test_export_sa_shows_modal_when_above_threshold(live_server, page: Page, settings):
    settings.CELERY_TASK_ALWAYS_EAGER = True
    settings.VOLUMINOUS_EXTRACT_THRESHOLD = 1
    nb_evenements = 2
    EvenementAnimalFactory.create_batch(nb_evenements)
    search_page = EvenementListPage(page, live_server.url)

    search_page.navigate()
    search_page.submit_export(nb_evenements=nb_evenements)
    expect(search_page.page.locator("#fr-modal-extraire-evenements")).to_be_visible()
    search_page.page.get_by_test_id("submit-extract").click()

    expect(search_page.page.get_by_text("Votre demande d'export a bien été enregistrée")).to_be_visible()
    task = Export.objects.get()
    assert task.task_done is True


def test_export_sa_number_of_lines_and_content(live_server, page: Page, django_assert_num_queries):
    evenement_1 = EvenementAnimalFactory(statut_animal=StatutAnimal.DETENU)
    espece_1 = EspeceConcerneeFactory(evenement=evenement_1, identifiant="Espece 1")
    EspeceConcerneeFactory(evenement=evenement_1, identifiant="Espece 2")
    AnalyseFactory(
        evenement=evenement_1, espece_concernee=espece_1, laboratoire=LaboratoireFactory(name="Laboratoire 1")
    )

    evenement_2 = EvenementAnimalFactory()
    espece_concernee = EspeceConcerneeFactory(evenement=evenement_2, identifiant="Espece 3")
    VeterinaireFactory(evenement=evenement_2, nom_structure="Veterinaire 1", especes_concernees=[espece_concernee])

    evenement_3 = EvenementAnimalFactory()
    espece_4 = EspeceConcerneeFactory(evenement=evenement_3, identifiant="Espece 4")
    AnalyseFactory(
        evenement=evenement_3, espece_concernee=espece_4, laboratoire=LaboratoireFactory(name="Laboratoire 2")
    )
    AnalyseFactory(
        evenement=evenement_3, espece_concernee=espece_4, laboratoire=LaboratoireFactory(name="Laboratoire 3")
    )

    evenement_4 = EvenementAnimalFactory()
    EspeceConcerneeFactory(evenement=evenement_4, identifiant="Espece 5")

    contact = ContactAgentFactory()
    ContactStructureFactory(structure=contact.agent.structure)
    evenements = [evenement_1, evenement_2, evenement_3, evenement_4]
    task = Export.objects.create(user=contact.agent.user, object_ids=[evenement.id for evenement in evenements])

    with django_assert_num_queries(15):
        SaExport().export(task.id)
    task.refresh_from_db()
    assert task.task_done is True

    content = task.file.read().decode("utf-8")
    lines = content.split("\n")
    assert len(lines) == len(
        [
            "Headers",
            "Evenement 1 + Espece 1 + Laboratoire 1",
            "Evenement 1 + Espece 2",
            "Evenement 2 + Espece 3 + Veterinaire 1",
            "Evenement 3 + Espece 4 + Laboratoire 2 + Laboratoire 3",
            "Evenement 4 + Espece 5",
            "Ligne vide",
        ]
    )

    assert lines[6] == ""
    expected_values = [
        "Espece 1",
        "Espece 2",
        "Espece 3",
        "Espece 4",
        "Espece 5",
        "Laboratoire 1",
        "Laboratoire 2",
        "Laboratoire 3",
        "Veterinaire 1",
    ]
    for value in expected_values:
        assert value in content


def test_export_sa_content_of_a_line(live_server, page: Page):
    typage = TypageFactory(valeur_niveau_2="Niveau 2", valeur_niveau_3="Niveau 3")
    evenement = EvenementAnimalFactory(
        maladie=typage.maladie,
        statut_animal=StatutAnimal.DETENU,
        decert_id="DECERT-123",
        date_statut_changed=date(2026, 3, 15),
        commune_etablissement="Lille",
        typage=typage,
        typage_champ_libre="Champ libre",
        numero_adis="12345",
    )
    espece = EspeceFactory(name="Bovin")
    espece_concernee = EspeceConcerneeFactory(
        evenement=evenement,
        espece=espece,
        identifiant="FR123",
        situation_unite_regle=SituationUniteRegleFactory(
            espece=espece,
            type_lieu="Élevage",
            mode_elevage="Plein air",
            type_production="Lait",
            type_elevage="Naisseur",
        ),
        presents=10,
        morts=2,
        cas=3,
        abattus=1,
        depeuples=0,
        vaccines=5,
    )
    AnalyseFactory(
        evenement=evenement,
        espece_concernee=espece_concernee,
        date_prelevement=date(2025, 1, 2),
        laboratoire=LaboratoireFactory(name="Labo de test"),
        methode=MethodeAnalyseFactory(libelle="PCR"),
        resultat=ResultatAnalyse.EN_ATTENTE,
    )
    VeterinaireFactory(
        evenement=evenement,
        type_veterinaire=TypeVeterinaire.SANITAIRE,
        nom_structure="Clinique vétérinaire",
        nom="Dupont",
        prenom="Jean",
        especes_concernees=[espece_concernee],
    )
    contact = ContactAgentFactory()
    ContactStructureFactory(structure=contact.agent.structure)
    task = Export.objects.create(user=contact.agent.user, object_ids=[evenement.id])

    SaExport().export(task.id)
    task.refresh_from_db()

    rows = list(csv.DictReader(io.StringIO(task.file.read().decode("utf-8"))))
    assert len(rows) == 1
    row = rows[0]

    assert row["Identifiant fiche Sèves"] == str(evenement)
    assert row["Identifiant fiche DECERT"] == "DECERT-123"
    assert row["Date d’effet du statut"] == "15/03/2026"
    assert row["Structure créatrice"] == "Structure Test"
    assert row["Maladie suspectée"] == typage.maladie.name
    assert row["Statut de l’animal"] == StatutAnimal.DETENU.label
    assert row["Établissement - SIRET"] == evenement.siret_etablissement
    assert row["Établissement - Commune"] == "Lille"

    assert row["Espèces concernées et exposées - Espèce"] == "Bovin"
    assert row["Espèces concernées et exposées - Identifiant"] == "FR123"
    assert (
        row["Espèces concernées et exposées - Description du site de détention"]
        == "Élevage / Plein air / Lait / Naisseur"
    )
    assert row["Espèces concernées et exposées - Présents"] == "10"
    assert row["Espèces concernées et exposées - Morts"] == "2"
    assert row["Espèces concernées et exposées - Suspects"] == "3"
    assert row["Espèces concernées et exposées - Abattus"] == "1"
    assert row["Espèces concernées et exposées - Dépeuplés/euthanasiés"] == "0"
    assert row["Espèces concernées et exposées - Vaccinés"] == "5"

    assert row["Analyse 1 - Maladie"] == typage.maladie.name
    assert row["Analyse 1 - Date du prélèvement"] == "02/01/2025"
    assert row["Analyse 1 - Laboratoire"] == "Labo de test"
    assert row["Analyse 1 - Résultat"] == "En attente"
    assert row["Analyse 1 - Date du résultat"] == ""
    assert row["Analyse 1 - Méthode"] == "PCR"
    assert row["Analyse 1 - Résultat valant confirmation"] == "Non"
    assert row["Analyse 2 - Laboratoire"] == ""

    assert row["Typage - Niveau 2"] == "Niveau 2"
    assert row["Typage - Niveau 3"] == "Niveau 3"
    assert row["Typage - Champ libre"] == "Champ libre"

    assert row["Structure vétérinaire - Type"] == "Sanitaire"
    assert row["Structure vétérinaire - Nom de la structure"] == "Clinique vétérinaire"
    assert row["Vétérinaire - Nom"] == "Dupont"
    assert row["Vétérinaire - Prénom"] == "Jean"
    assert row["Vétérinaire - Espèces"] == "Bovin (FR123)"

    assert row["ADIS - Numéro ADIS"] == "12345"


def test_export_sa_evenement_without_espece_exposees_is_present(live_server, page: Page, django_assert_num_queries):
    evenement_1 = EvenementAnimalFactory(statut_animal=StatutAnimal.DETENU)
    contact = ContactAgentFactory()
    ContactStructureFactory(structure=contact.agent.structure)
    task = Export.objects.create(user=contact.agent.user, object_ids=[evenement_1.id])

    SaExport().export(task.id)
    task.refresh_from_db()
    assert task.task_done is True

    content = task.file.read().decode("utf-8")
    lines = content.split("\n")
    assert len(lines) == len(
        [
            "Headers",
            "Evenement 1",
            "Ligne vide",
        ]
    )
