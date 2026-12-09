from datetime import datetime
import json
from unittest import mock

from django.conf import settings
from django.urls import reverse
from playwright.sync_api import Page, expect
import pytest

from core.constants import Visibilite
from core.factories import DepartementFactory, StructureFactory
from core.models import Contact
from core.tests.pages import ChoiceJSPage
from core.tests.utils import to_match_viewname
from sv.constants import CONTEXTES, STATUTS_EVENEMENT, STATUTS_REGLEMENTAIRES

from ..factories import (
    ElementInfesteFactory,
    EspeceEchantillonFactory,
    EvenementFactory,
    FicheDetectionFactory,
    LaboratoireFactory,
    LieuFactory,
    OrganismeNuisibleFactory,
    PositionChaineDistributionFactory,
    PrelevementFactory,
    StatutReglementaireFactory,
    StructurePreleveuseFactory,
)
from ..models import (
    Contexte,
    Departement,
    Evenement,
    FicheDetection,
    Laboratoire,
    Lieu,
    OrganismeNuisible,
    Prelevement,
    StatutEvenement,
    StatutReglementaire,
)
from .generic_tests.test_fichedetection import generic_test_cant_delete_lieu_with_associated_prelevement
from .pages import EvenementCreationPage, EvenementUpdatePage
from .test_utils import FicheDetectionFormDomElements, LieuFormDomElements, PrelevementFormDomElements


@pytest.fixture(autouse=True)
def create_fixtures_if_needed(db):
    for statut in STATUTS_EVENEMENT:
        StatutEvenement.objects.get_or_create(libelle=statut)

    OrganismeNuisible.objects.get_or_create(
        libelle_court="Xylella fastidiosa (maladie de Pierce)", defaults={"code_oepp": "OE_XYLEFA"}
    )
    OrganismeNuisible.objects.get_or_create(
        libelle_court="lorem ipsum", libelle_long="lorem ipsum (texte lorem)", defaults={"code_oepp": "LOREM"}
    )

    for code, libelle in STATUTS_REGLEMENTAIRES.items():
        StatutReglementaire.objects.get_or_create(code=code, libelle=libelle)

    for contexte in CONTEXTES:
        Contexte.objects.get_or_create(nom=contexte)


def test_page_title(live_server, page: Page, form_elements: FicheDetectionFormDomElements):
    page.goto(f"{live_server.url}{reverse('sv:fiche-detection-creation')}")
    expect(page.get_by_role("heading", name="Création d'une fiche détection", exact=True)).to_be_visible()


def test_new_fiche_detection_form_content(
    live_server,
    page: Page,
    form_elements: FicheDetectionFormDomElements,
    lieu_form_elements: LieuFormDomElements,
    check_select_options,
):
    """Test que la page de création de fiche de détection contient bien les labels et les champs attendus."""
    page.goto(f"{live_server.url}{reverse('sv:fiche-detection-creation')}")
    expect(form_elements.informations_title).to_be_visible()
    expect(form_elements.objet_evenement_title).to_be_visible()
    expect(form_elements.lieux_title).to_be_visible()
    expect(form_elements.prelevements_title).to_be_visible()
    expect(form_elements.mesures_gestion_title).to_be_visible()
    expect(form_elements.add_prelevement_btn).to_be_disabled()

    expect(form_elements.date_creation_label).to_be_visible()
    expect(form_elements.date_creation_input).to_be_disabled()

    expect(form_elements.statut_evenement_label).to_be_visible()
    expect(form_elements.statut_evenement_input).to_be_visible()
    expect(form_elements.statut_evenement_input).to_contain_text(settings.SELECT_EMPTY_CHOICE)
    expect(form_elements.statut_evenement_input).to_have_value("")
    statuts_evenement = list(StatutEvenement.objects.values_list("libelle", flat=True))
    check_select_options(page, "id_statut_evenement", statuts_evenement)

    expect(form_elements.organisme_nuisible_label).to_be_visible()
    expect(form_elements.organisme_nuisible_input).to_contain_text(settings.SELECT_EMPTY_CHOICE)

    expect(form_elements.statut_reglementaire_label).to_be_visible()
    expect(form_elements.statut_reglementaire_input).to_be_visible()
    expect(form_elements.statut_reglementaire_input).to_contain_text(settings.SELECT_EMPTY_CHOICE)
    expect(form_elements.statut_reglementaire_input).to_have_value("")
    statuts_reglementaire = list(StatutReglementaire.objects.values_list("libelle", flat=True))
    check_select_options(page, "id_statut_reglementaire", statuts_reglementaire)

    expect(form_elements.contexte_label).to_be_visible()
    expect(form_elements.contexte_input).to_be_visible()
    expect(form_elements.contexte_input).to_contain_text(settings.SELECT_EMPTY_CHOICE)
    expect(form_elements.contexte_input).to_have_value("")
    contextes = list(Contexte.objects.values_list("nom", flat=True))
    check_select_options(page, "id_contexte", contextes)

    expect(form_elements.date_1er_signalement_label).to_be_visible()
    expect(form_elements.date_1er_signalement_input).to_be_visible()
    expect(form_elements.date_1er_signalement_input).to_be_empty()

    expect(form_elements.commentaire_label).to_be_visible()
    expect(form_elements.commentaire_input).to_be_visible()
    expect(form_elements.commentaire_input).to_be_empty()

    expect(form_elements.mesures_conservatoires_immediates_label).to_be_visible()
    expect(form_elements.mesures_conservatoires_immediates_input).to_be_visible()
    expect(form_elements.mesures_conservatoires_immediates_input).to_be_empty()

    expect(form_elements.mesures_conservatoires_immediates_label).to_be_visible()
    expect(form_elements.mesures_conservatoires_immediates_input).to_be_visible()
    expect(form_elements.mesures_conservatoires_immediates_input).to_be_empty()

    expect(form_elements.mesures_phytosanitaires_label).to_be_visible()
    expect(form_elements.mesures_phytosanitaires_input).to_be_visible()
    expect(form_elements.mesures_phytosanitaires_input).to_be_empty()

    expect(form_elements.mesures_surveillance_specifique_label).to_be_visible()
    expect(form_elements.mesures_surveillance_specifique_input).to_be_visible()
    expect(form_elements.mesures_surveillance_specifique_input).to_be_empty()


def test_date_creation_field_is_current_day(live_server, page: Page, form_elements: FicheDetectionFormDomElements):
    """Test que la date de création soit egale à la date du jour"""
    page.goto(f"{live_server.url}{reverse('sv:fiche-detection-creation')}")
    expect(form_elements.date_creation_input).to_have_value(datetime.now().strftime("%d/%m/%Y"))


def test_update_detection_form_show_date_creation(
    live_server, page: Page, form_elements: FicheDetectionFormDomElements
):
    detection = FicheDetectionFactory()
    page.goto(f"{live_server.url}{detection.get_update_url()}")
    expect(form_elements.date_creation_input).to_have_value(detection.date_creation.strftime("%d/%m/%Y"))


def test_fiche_detection_create_lieu_hides_prelevement_notice(
    live_server, page: Page, lieu_form_elements: LieuFormDomElements
):
    """
    Teste que la notice indiquant qu'au moins un lieu doit être renseigné avant de pouvoir ajouter un
    prélèvement est correctement cachée ou affichée en fonction des bonnes conditions.
    """
    lieu = LieuFactory.build()

    evenement_page = EvenementCreationPage(page, live_server)
    evenement_page.navigate()

    notice_locator = page.get_by_test_id("prelevements-list").get_by_text(
        "Pour ajouter un prélèvement, vous devez avoir renseigné au moins un lieu."
    )

    expect(notice_locator).to_be_visible()

    lieu_form_elements.open_new_form()
    lieu_form_elements.nom_input.fill(lieu.nom)
    lieu_form_elements.lieu_site_inspection_input.select_option("INCONNU")
    lieu_form_elements.close_with(action="save")

    expect(notice_locator).not_to_be_visible()

    lieu_form_elements.remove_card(by_idx=0)

    expect(notice_locator).to_be_visible()


@pytest.mark.django_db
def test_fiche_detection_create_without_lieux_and_prelevement(
    live_server,
    page: Page,
    form_elements: FicheDetectionFormDomElements,
    mocked_authentification_user,
):
    statut_evenement = StatutEvenement.objects.first()
    organisme_nuisible = OrganismeNuisible.objects.get(libelle_court="Xylella fastidiosa (maladie de Pierce)")
    statut_reglementaire = StatutReglementaire.objects.first()
    contexte = Contexte.objects.first()

    page.goto(f"{live_server.url}{reverse('sv:fiche-detection-creation')}")
    """Test que les informations de la fiche de détection sont bien enregistrées après création."""
    page.get_by_label("Statut évènement").select_option(value=str(statut_evenement.id))
    ChoiceJSPage(page, "#organisme-nuisible").try_select_option(organisme_nuisible.libelle_court, search="Xylella")
    page.get_by_label("Statut réglementaire").select_option(value=str(statut_reglementaire.id))
    page.get_by_label("Contexte").select_option(value=str(contexte.id))
    page.get_by_label("Date 1er signalement").fill("2024-04-21")
    page.get_by_label("Commentaire").fill("test commentaire")
    page.get_by_label("Mesures conservatoires immédiates").fill("test mesures conservatoires")
    page.get_by_label("Mesures de consignation").fill("test mesures consignation")
    page.get_by_label("Mesures phytosanitaires").fill("test mesures phyto")
    page.get_by_label("Mesures de surveillance spécifique").fill("test mesures surveillance")
    page.get_by_test_id("bottom-action-btns").get_by_role("button", name="Enregistrer").click()
    page.wait_for_url(to_match_viewname("sv:evenement-details"))

    fiche_detection = FicheDetection.objects.get()
    assert fiche_detection.createur == mocked_authentification_user.agent.structure
    assert fiche_detection.statut_evenement.libelle == statut_evenement.libelle
    assert fiche_detection.evenement.organisme_nuisible.libelle_court == organisme_nuisible.libelle_court
    assert fiche_detection.evenement.statut_reglementaire.id == statut_reglementaire.id
    assert fiche_detection.contexte.id == contexte.id
    assert fiche_detection.date_premier_signalement.strftime("%Y-%m-%d") == "2024-04-21"
    assert fiche_detection.commentaire == "test commentaire"
    assert fiche_detection.mesures_conservatoires_immediates == "test mesures conservatoires"
    assert fiche_detection.mesures_consignation == "test mesures consignation"
    assert fiche_detection.mesures_phytosanitaires == "test mesures phyto"
    assert fiche_detection.mesures_surveillance_specifique == "test mesures surveillance"


@pytest.mark.django_db
def test_create_fiche_detection_with_lieu(
    live_server,
    page: Page,
    form_elements: FicheDetectionFormDomElements,
    lieu_form_elements: LieuFormDomElements,
    mocked_authentification_user,
    ensure_departements,
):
    ensure_departements("Nord")
    organisme_nuisible, _ = OrganismeNuisible.objects.get_or_create(
        libelle_court="Mon ON",
        libelle_long="Mon ON",
    )
    dept = DepartementFactory()
    position = PositionChaineDistributionFactory()
    lieu = LieuFactory.build(
        departement=dept,
        is_etablissement=True,
        position_chaine_distribution_etablissement=position,
    )

    evenement_page = EvenementCreationPage(page, live_server)
    evenement_page.navigate()
    evenement_page.fill_required(FicheDetectionFactory.build(evenement__organisme_nuisible=organisme_nuisible))

    expect(form_elements.add_prelevement_btn).to_be_disabled()
    expect(lieu_form_elements.empty_message).to_be_visible()
    lieu_form_elements.open_new_form()
    lieu_form_elements.nom_input.fill(lieu.nom)
    lieu_form_elements.fill_lieu_address(f"{lieu.adresse_lieu_dit} (Forcer la valeur)", search=lieu.adresse_lieu_dit)
    lieu_form_elements.force_commune()
    lieu_form_elements.coord_gps_wgs84_latitude_input.fill(str(lieu.wgs84_latitude))
    lieu_form_elements.coord_gps_wgs84_longitude_input.fill(str(lieu.wgs84_longitude))
    lieu_form_elements.is_etablissement_checkbox.click()
    lieu_form_elements.activite_etablissement_input.fill(lieu.activite_etablissement)
    lieu_form_elements.pays_etablissement_input.select_option(lieu.pays_etablissement.code)
    lieu_form_elements.raison_sociale_etablissement_input.fill(lieu.raison_sociale_etablissement)
    lieu_form_elements.force_etablissement_address(lieu.adresse_etablissement)
    lieu_form_elements.fill_siret_etablissement(
        f"{lieu.siret_etablissement} (Forcer la valeur)", search=lieu.siret_etablissement
    )
    lieu_form_elements.code_inupp_etablissement_input.fill(lieu.code_inupp_etablissement)
    lieu_form_elements.lieu_site_inspection_input.select_option(lieu.get_site_inspection_display())
    lieu_form_elements.position_etablissement_input.select_option(
        str(lieu.position_chaine_distribution_etablissement.id)
    )
    lieu_form_elements.close_with(action="save")
    expect(form_elements.add_prelevement_btn).to_be_enabled()
    evenement_page.save()

    fiche_detection = FicheDetection.objects.get()
    lieu_from_db = fiche_detection.lieux.get()
    assert lieu_from_db.nom == lieu.nom
    assert lieu_from_db.wgs84_latitude == lieu.wgs84_latitude
    assert lieu_from_db.wgs84_longitude == lieu.wgs84_longitude
    assert lieu_from_db.adresse_lieu_dit == lieu.adresse_lieu_dit
    assert lieu_from_db.commune == "Lille"
    assert lieu_from_db.code_insee == "59350"
    assert lieu_from_db.departement == Departement.objects.get(nom="Nord")
    assert lieu_from_db.is_etablissement == lieu.is_etablissement
    assert lieu_from_db.activite_etablissement == lieu.activite_etablissement
    assert lieu_from_db.pays_etablissement == lieu.pays_etablissement
    assert lieu_from_db.raison_sociale_etablissement == lieu.raison_sociale_etablissement
    assert lieu_from_db.adresse_etablissement == lieu.adresse_etablissement.replace("\n", " ")
    assert lieu_from_db.siret_etablissement == lieu.siret_etablissement
    assert lieu_from_db.code_inupp_etablissement == lieu.code_inupp_etablissement
    assert lieu_from_db.get_site_inspection_display() == lieu.get_site_inspection_display()
    assert lieu_from_db.position_chaine_distribution_etablissement == lieu.position_chaine_distribution_etablissement


@pytest.mark.django_db
def test_create_fiche_detection_with_lieu_in_corsica(
    live_server,
    page: Page,
    form_elements: FicheDetectionFormDomElements,
    lieu_form_elements: LieuFormDomElements,
    ensure_departements,
):
    ensure_departements("Corse-du-Sud")
    organisme_nuisible = OrganismeNuisibleFactory()

    evenement_page = EvenementCreationPage(page, live_server)
    evenement_page.navigate()
    evenement_page.fill_required(FicheDetectionFactory.build(evenement__organisme_nuisible=organisme_nuisible))

    expect(form_elements.add_prelevement_btn).to_be_disabled()
    lieu_form_elements.open_new_form()
    lieu_form_elements.nom_input.fill("Test")
    response_body = [
        {
            "codesPostaux": ["20000", "20090", "20167"],
            "nom": "Ajaccio",
            "code": "2A004",
            "_score": 1.7631999999999999,
            "departement": {"code": "2A", "nom": "Corse-du-Sud"},
        }
    ]
    lieu_form_elements.force_commune(
        config={
            "search_text": "Ajac",
            "option_name": f"Ajaccio ({response_body[0]['codesPostaux'][0]})",
            "response_body": json.dumps(response_body),
        }
    )
    lieu_form_elements.lieu_site_inspection_input.select_option("INCONNU")
    lieu_form_elements.close_with(action="save")
    evenement_page.save()

    fiche_detection = FicheDetection.objects.get()
    lieu_from_db = fiche_detection.lieux.get()
    assert lieu_from_db.nom == "Test"
    assert lieu_from_db.commune == "Ajaccio"
    assert lieu_from_db.code_insee == "2A004"
    assert lieu_from_db.departement.nom == "Corse-du-Sud"


@pytest.mark.django_db
def test_create_fiche_detection_with_lieu_is_etablissement_in_corsica(
    live_server,
    page: Page,
    form_elements: FicheDetectionFormDomElements,
    lieu_form_elements: LieuFormDomElements,
    ensure_departements,
):
    ensure_departements("Corse-du-Sud")
    organisme_nuisible = OrganismeNuisibleFactory()

    evenement_page = EvenementCreationPage(page, live_server)
    evenement_page.navigate()
    evenement_page.fill_required(FicheDetectionFactory.build(evenement__organisme_nuisible=organisme_nuisible))

    expect(form_elements.add_prelevement_btn).to_be_disabled()
    lieu_form_elements.open_new_form()
    lieu_form_elements.nom_input.fill("Test")
    lieu_form_elements.lieu_site_inspection_input.select_option("INCONNU")
    lieu_form_elements.is_etablissement_checkbox.click()

    call_count = {"count": 0}
    siret = "90373093500011"

    def handle(route):
        data = {
            "etablissements": [
                {
                    "siret": siret,
                    "uniteLegale": {
                        "denominationUniteLegale": "TEST",
                        "prenom1UniteLegale": None,
                        "nomUniteLegale": None,
                    },
                    "adresseEtablissement": {
                        "numeroVoieEtablissement": "1",
                        "typeVoieEtablissement": "RUE",
                        "libelleVoieEtablissement": "DU TEST",
                        "codePostalEtablissement": "20117",
                        "libelleCommuneEtablissement": "CAURO",
                        "codeCommuneEtablissement": "2A085",
                    },
                }
            ]
        }
        route.fulfill(status=200, content_type="application/json", body=json.dumps(data))
        call_count["count"] += 1

    settings.SIRENE_CONSUMER_KEY = "FOO"
    settings.SIRENE_CONSUMER_SECRET = "BAR"

    page.route(f"**{reverse('siret-api', kwargs={'siret': '*'})}**/", handle)
    lieu_form_elements.fill_siret_etablissement(
        "TEST TEST 90373093500011 - 1 RUE DU TEST - 20117 CAURO",
        search="90373093",
    )
    lieu_form_elements.close_with(action="save")
    evenement_page.save()

    fiche_detection = FicheDetection.objects.get()
    lieu_from_db = fiche_detection.lieux.get()
    assert lieu_from_db.nom == "Test"
    assert lieu_from_db.commune_etablissement == "CAURO"
    assert lieu_from_db.code_insee_etablissement == "2A085"
    assert lieu_from_db.departement_etablissement.nom == "Corse-du-Sud"


@pytest.mark.django_db
def test_create_fiche_detection_with_lieu_not_etablissement(
    live_server,
    page: Page,
    form_elements: FicheDetectionFormDomElements,
    lieu_form_elements: LieuFormDomElements,
    mocked_authentification_user,
    ensure_departements,
):
    ensure_departements("Nord")
    organisme_nuisible, _ = OrganismeNuisible.objects.get_or_create(
        libelle_court="Mon ON",
        libelle_long="Mon ON",
    )
    lieu = LieuFactory.build(
        is_etablissement=False,
    )

    evenement_page = EvenementCreationPage(page, live_server)
    evenement_page.navigate()
    evenement_page.fill_required(FicheDetectionFactory.build(evenement__organisme_nuisible=organisme_nuisible))

    expect(form_elements.add_prelevement_btn).to_be_disabled()
    lieu_form_elements.open_new_form()
    lieu_form_elements.nom_input.fill(lieu.nom)
    lieu_form_elements.force_lieu_address(lieu.adresse_lieu_dit)
    lieu_form_elements.force_commune()
    lieu_form_elements.lieu_site_inspection_input.select_option(lieu.site_inspection)
    lieu_form_elements.coord_gps_wgs84_latitude_input.fill(str(lieu.wgs84_latitude))
    lieu_form_elements.coord_gps_wgs84_longitude_input.fill(str(lieu.wgs84_longitude))
    lieu_form_elements.close_with(action="save")
    expect(form_elements.add_prelevement_btn).to_be_enabled()
    evenement_page.save()

    fiche_detection = FicheDetection.objects.get()
    lieu_from_db = fiche_detection.lieux.get()
    assert lieu_from_db.nom == lieu.nom
    assert lieu_from_db.wgs84_latitude == lieu.wgs84_latitude
    assert lieu_from_db.wgs84_longitude == lieu.wgs84_longitude
    assert lieu_from_db.adresse_lieu_dit == lieu.adresse_lieu_dit
    assert lieu_from_db.commune == "Lille"
    assert lieu_from_db.code_insee == "59350"
    assert lieu_from_db.code_postal == "59000"
    assert lieu_from_db.departement == Departement.objects.get(nom="Nord")
    assert lieu_from_db.get_site_inspection_display() == lieu.get_site_inspection_display()
    assert lieu_from_db.is_etablissement is False

    assert lieu_from_db.activite_etablissement == ""
    assert lieu_from_db.pays_etablissement == ""
    assert lieu_from_db.raison_sociale_etablissement == ""
    assert lieu_from_db.adresse_etablissement == ""
    assert lieu_from_db.siret_etablissement == ""
    assert lieu_from_db.code_inupp_etablissement == ""
    assert lieu_from_db.position_chaine_distribution_etablissement is None


def test_structure_contact_is_add_to_contacts_list_when_fiche_detection_is_created(
    live_server, page: Page, form_elements: FicheDetectionFormDomElements, mocked_authentification_user
):
    """Test que lors de la création d'une fiche de détection, le contact correspondant à la structure de l'utilisateur connecté
    est ajouté dans la liste des contacts de l'événement"""
    organisme_nuisible, _ = OrganismeNuisible.objects.get_or_create(
        libelle_court="Mon ON",
        libelle_long="Mon ON",
    )

    evenement_page = EvenementCreationPage(page, live_server)
    evenement_page.navigate()
    evenement_page.fill_required(FicheDetectionFactory.build(evenement__organisme_nuisible=organisme_nuisible))
    evenement_page.save()

    fiche_detection = FicheDetection.objects.get()
    fiche_detection.evenement.visibilite = Visibilite.LOCALE
    fiche_detection.evenement.etat = Evenement.Etat.EN_COURS
    fiche_detection.evenement.save()
    page.goto(f"{live_server.url}{fiche_detection.get_absolute_url()}")

    page.get_by_test_id("contacts").click()
    expect(
        page.get_by_test_id("contacts-agents").get_by_text(str(mocked_authentification_user.agent), exact=True)
    ).to_be_visible()

    fiche_detection = FicheDetection.objects.last()
    user_contact_structure = Contact.objects.get(structure=mocked_authentification_user.agent.structure)
    assert user_contact_structure in fiche_detection.evenement.contacts.all()


def test_agent_contact_is_add_to_contacts_list_when_fiche_detection_is_created(
    live_server, page: Page, form_elements: FicheDetectionFormDomElements, mocked_authentification_user
):
    """Test que lors de la création d'une fiche de détection, le contact correspondant à l'agent de l'utilisateur connecté
    est ajouté dans la liste des contacts de l'événement"""
    organisme_nuisible, _ = OrganismeNuisible.objects.get_or_create(
        libelle_court="Mon ON",
        libelle_long="Mon ON",
    )

    evenement_page = EvenementCreationPage(page, live_server)
    evenement_page.navigate()
    evenement_page.fill_required(FicheDetectionFactory.build(evenement__organisme_nuisible=organisme_nuisible))
    evenement_page.save()

    fiche_detection = FicheDetection.objects.last()
    user_contact_agent = Contact.objects.get(agent=mocked_authentification_user.agent)
    assert user_contact_agent in fiche_detection.evenement.contacts.all()


def test_add_lieu_with_name_only_and_save(
    live_server,
    page: Page,
    form_elements: FicheDetectionFormDomElements,
    lieu_form_elements: LieuFormDomElements,
):
    organisme_nuisible, _ = OrganismeNuisible.objects.get_or_create(
        libelle_court="Mon ON",
        libelle_long="Mon ON",
    )
    evenement_page = EvenementCreationPage(page, live_server)
    evenement_page.navigate()
    evenement_page.fill_required(FicheDetectionFactory.build(evenement__organisme_nuisible=organisme_nuisible))
    lieu_form_elements.open_new_form()
    lieu_form_elements.nom_input.click()
    lieu_form_elements.nom_input.fill("Chez moi")
    lieu_form_elements.lieu_site_inspection_input.select_option("INCONNU")
    lieu_form_elements.close_with(action="save")
    evenement_page.save()

    fiche = FicheDetection.objects.get()
    lieu = fiche.lieux.get()
    assert lieu.nom == "Chez moi"


@pytest.mark.django_db
@mock.patch.dict("sv.constants.KNOWN_OEPP_CODES_FOR_STATUS_REGLEMENTAIRES", {"OQ": ["XYLEFM"]}, clear=True)
def test_fiche_detection_status_reglementaire_is_pre_selected(
    live_server,
    page: Page,
    form_elements: FicheDetectionFormDomElements,
):
    statut = StatutReglementaire.objects.get(code="OQ")
    organisme_nuisible, _ = OrganismeNuisible.objects.get_or_create(
        code_oepp="XYLEFM",
        libelle_court="Xylella fastidiosa subsp. multiplex",
        libelle_long="Xylella fastidiosa subsp. multiplex",
    )
    organisme_nuisible.libelle_court = "Mon ON"
    organisme_nuisible.libelle_long = "Mon ON"
    organisme_nuisible.save()

    page.goto(f"{live_server.url}{reverse('sv:fiche-detection-creation')}")
    ChoiceJSPage(page, "#organisme-nuisible").try_select_option("Mon ON")
    expect(form_elements.statut_reglementaire_input).to_have_value(str(statut.id))
    page.get_by_test_id("bottom-action-btns").get_by_role("button", name="Enregistrer").click()
    page.wait_for_url(to_match_viewname("sv:evenement-details"))

    fiche_detection = FicheDetection.objects.get()
    assert fiche_detection.evenement.organisme_nuisible == organisme_nuisible
    assert fiche_detection.evenement.statut_reglementaire.code == "OQ"


@pytest.mark.django_db
@mock.patch.dict("sv.constants.KNOWN_OEPP_CODES_FOR_STATUS_REGLEMENTAIRES", {"OQ": ["XYLEFM"]}, clear=True)
def test_fiche_detection_status_reglementaire_is_emptied_when_unknown(
    live_server,
    page: Page,
    form_elements: FicheDetectionFormDomElements,
):
    statut = StatutReglementaire.objects.get(code="OQ")
    organisme_nuisible, _ = OrganismeNuisible.objects.get_or_create(
        code_oepp="XYLEFM",
        libelle_court="Xylella fastidiosa subsp. multiplex",
        libelle_long="Xylella fastidiosa subsp. multiplex",
    )
    organisme_nuisible.libelle_court = "Mon ON"
    organisme_nuisible.libelle_long = "Mon ON"
    organisme_nuisible.save()

    organisme_nuisible_no_status, _ = OrganismeNuisible.objects.get_or_create(
        code_oepp="FOO", libelle_court="FOO", libelle_long="FOO"
    )
    organisme_nuisible_no_status.libelle_court = "Pas mon ON"
    organisme_nuisible_no_status.save()

    choice_js_page = ChoiceJSPage(page, "#organisme-nuisible")
    page.goto(f"{live_server.url}{reverse('sv:fiche-detection-creation')}")
    choice_js_page.try_select_option("Mon ON")
    expect(form_elements.statut_reglementaire_input).to_have_value(str(statut.id))
    choice_js_page.try_select_option("Pas mon ON")
    expect(form_elements.statut_reglementaire_input).to_have_value("")


def test_prelevements_are_always_linked_to_lieu(
    live_server,
    page: Page,
    form_elements: FicheDetectionFormDomElements,
    lieu_form_elements: LieuFormDomElements,
    prelevement_form_elements: PrelevementFormDomElements,
):
    organisme_nuisible, _ = OrganismeNuisible.objects.get_or_create(
        libelle_court="Mon ON",
        libelle_long="Mon ON",
    )
    structures = StructurePreleveuseFactory.create_batch(2)

    evenement_page = EvenementCreationPage(page, live_server)
    evenement_page.navigate()
    evenement_page.fill_required(FicheDetectionFactory.build(evenement__organisme_nuisible=organisme_nuisible))

    lieu_form_elements.open_new_form()
    lieu_form_elements.nom_input.fill("un lieu")
    lieu_form_elements.lieu_site_inspection_input.select_option("INCONNU")
    lieu_form_elements.close_with(action="save")
    for _ in range(2):
        form_elements.add_prelevement_btn.click()
        prelevement_form_elements.structure_input.select_option(str(structures[0].id))
        prelevement_form_elements.resultat_input(Prelevement.Resultat.DETECTE).click()
        prelevement_form_elements.type_analyse_input("première intention").click()
        prelevement_form_elements.date_prelevement_input.fill("2021-01-01")
        prelevement_form_elements.save_btn.click()
    evenement_page.save()

    lieu = FicheDetection.objects.get().lieux.get()
    prelevements = lieu.prelevements.all()
    for prelevement in prelevements:
        assert prelevement.lieu == lieu


@pytest.mark.django_db
def test_one_fiche_detection_is_created_when_double_click_on_save_btn(live_server, form_elements, page: Page):
    organisme_nuisible, _ = OrganismeNuisible.objects.get_or_create(
        libelle_court="Mon ON",
        libelle_long="Mon ON",
    )
    page.goto(f"{live_server.url}{reverse('sv:fiche-detection-creation')}")
    ChoiceJSPage(page, "#organisme-nuisible").try_select_option("Mon ON")
    form_elements.statut_reglementaire_input.select_option("organisme quarantaine")
    page.get_by_test_id("bottom-action-btns").get_by_role("button", name="Enregistrer").dblclick()
    page.wait_for_url(to_match_viewname("sv:evenement-details"))
    assert FicheDetection.objects.count() == 1


@pytest.mark.django_db
def test_laboratoire_disable_in_prelevement_confirmation(
    live_server,
    page: Page,
    form_elements: FicheDetectionFormDomElements,
    prelevement_form_elements: PrelevementFormDomElements,
):
    """Test que les laboratoires non officiels sont désactivés quand le type d'analyse est confirmation"""
    LaboratoireFactory.create_batch(3)
    LaboratoireFactory.create_batch(3, confirmation_officielle=True)

    EvenementCreationPage(page, live_server).navigate()

    # Ajouter un lieu
    lieu_form_elements = LieuFormDomElements(page)
    lieu_form_elements.open_new_form()
    lieu_form_elements.nom_input.fill("test lieu")
    lieu_form_elements.lieu_site_inspection_input.select_option("INCONNU")
    lieu_form_elements.close_with(action="save")

    # Ajouter un prélèvement
    form_elements.add_prelevement_btn.click()
    prelevement_form_elements.type_analyse_input("confirmation").click()

    # Vérifier le statut disabled/enabled pour tous les laboratoires
    labos_officiels = Laboratoire.objects.filter(confirmation_officielle=True)
    labos_non_officiels = Laboratoire.objects.filter(confirmation_officielle=False)

    for labo in labos_non_officiels:
        expect(prelevement_form_elements.laboratoire_input.locator(f'option[value="{labo.pk}"]')).to_be_disabled()

    for labo in labos_officiels:
        expect(prelevement_form_elements.laboratoire_input.locator(f'option[value="{labo.pk}"]')).not_to_be_disabled()


@pytest.mark.django_db
def test_laboratoire_enable_for_analyse_premiere_intention(
    live_server,
    page: Page,
    form_elements: FicheDetectionFormDomElements,
    prelevement_form_elements: PrelevementFormDomElements,
):
    """Test que tous les laboratoires sont actifs quand le type d'analyse est première intention"""
    LaboratoireFactory.create_batch(3)
    LaboratoireFactory.create_batch(3, confirmation_officielle=True)

    EvenementCreationPage(page, live_server).navigate()

    # Ajouter un lieu
    lieu_form_elements = LieuFormDomElements(page)
    lieu_form_elements.open_new_form()
    lieu_form_elements.nom_input.fill("test lieu")
    lieu_form_elements.lieu_site_inspection_input.select_option("INCONNU")
    lieu_form_elements.close_with(action="save")

    # Ajouter un prélèvement
    form_elements.add_prelevement_btn.click()
    prelevement_form_elements.type_analyse_input("première intention").click()

    # Vérifier qu'aucun labo n'est désactivé
    laboratoires = Laboratoire.objects.all()
    for labo in laboratoires:
        expect(prelevement_form_elements.laboratoire_input.locator(f'option[value="{labo.pk}"]')).not_to_be_disabled()


@pytest.mark.django_db
def test_can_add_fiche_detection_from_existing_evenement(live_server, page: Page):
    evenement = EvenementFactory()

    page.goto(f"{live_server.url}{evenement.get_absolute_url()}")
    page.get_by_role("link", name="Ajouter une détection").click()
    page.get_by_test_id("bottom-action-btns").get_by_role("button", name="Enregistrer").click()
    page.wait_for_url(to_match_viewname("sv:evenement-details"))
    assert FicheDetection.objects.count() == 1


def test_can_add_fiche_detection_when_open_and_closed_prelevement_form_modal(
    live_server,
    page: Page,
    form_elements: FicheDetectionFormDomElements,
    prelevement_form_elements: PrelevementFormDomElements,
):
    organisme_nuisible, _ = OrganismeNuisible.objects.get_or_create(
        libelle_court="Mon ON",
        libelle_long="Mon ON",
    )

    evenement_page = EvenementCreationPage(page, live_server)
    evenement_page.navigate()
    evenement_page.fill_required(FicheDetectionFactory.build(evenement__organisme_nuisible=organisme_nuisible))

    lieu_form_elements = LieuFormDomElements(page)
    lieu_form_elements.open_new_form()
    lieu_form_elements.nom_input.fill("test lieu")
    lieu_form_elements.lieu_site_inspection_input.select_option("INCONNU")
    lieu_form_elements.close_with(action="save")
    form_elements.add_prelevement_btn.click()
    prelevement_form_elements.cancel_btn.click()
    evenement_page.save()
    assert FicheDetection.objects.count() == 1


@pytest.mark.django_db
def test_create_fiche_detection_with_lieu_using_siret(
    live_server,
    page: Page,
    form_elements: FicheDetectionFormDomElements,
    lieu_form_elements: LieuFormDomElements,
    mocked_authentification_user,
    settings,
    ensure_departements,
):
    ensure_departements("Paris")
    call_count = {"count": 0}
    siret = "12007901700030"

    def handle(route):
        data = {
            "etablissements": [
                {
                    "siret": siret,
                    "uniteLegale": {
                        "denominationUniteLegale": "DIRECTION GENERALE DE L'ALIMENTATION",
                        "prenom1UniteLegale": None,
                        "nomUniteLegale": None,
                    },
                    "adresseEtablissement": {
                        "numeroVoieEtablissement": "175",
                        "typeVoieEtablissement": "RUE",
                        "libelleVoieEtablissement": "DU CHEVALERET",
                        "codePostalEtablissement": "75013",
                        "libelleCommuneEtablissement": "PARIS",
                        "codeCommuneEtablissement": "75013",
                    },
                }
            ]
        }
        route.fulfill(status=200, content_type="application/json", body=json.dumps(data))
        call_count["count"] += 1

    settings.SIRENE_CONSUMER_KEY = "FOO"
    settings.SIRENE_CONSUMER_SECRET = "BAR"
    organisme_nuisible, _ = OrganismeNuisible.objects.get_or_create(
        libelle_court="Mon ON",
        libelle_long="Mon ON",
    )

    evenement_page = EvenementCreationPage(page, live_server)
    evenement_page.navigate()
    evenement_page.fill_required(FicheDetectionFactory.build(evenement__organisme_nuisible=organisme_nuisible))

    expect(form_elements.add_prelevement_btn).to_be_disabled()

    lieu_form_elements.open_new_form()
    lieu_form_elements.nom_input.fill("Mon lieu")
    lieu_form_elements.lieu_site_inspection_input.select_option("INCONNU")
    lieu_form_elements.is_etablissement_checkbox.click()

    page.route(f"**{reverse('siret-api', kwargs={'siret': '*'})}**/", handle)
    lieu_form_elements.fill_siret_etablissement(
        "DIRECTION GENERALE DE L'ALIMENTATION DIRECTION GENERALE DE L'ALIMENTATION   12007901700030 - 175 RUE DU CHEVALERET - 75013 PARIS",
        search="120 079 017",
    )
    assert call_count["count"] == 1

    lieu_form_elements.close_with(action="save")
    evenement_page.save()

    fiche_detection = FicheDetection.objects.get()
    lieu_from_db = fiche_detection.lieux.get()
    assert lieu_from_db.nom == "Mon lieu"
    assert lieu_from_db.is_etablissement is True
    assert lieu_from_db.siret_etablissement == "12007901700030"
    assert lieu_from_db.pays_etablissement == "FR"
    assert lieu_from_db.adresse_etablissement == "175 RUE DU CHEVALERET"
    assert lieu_from_db.commune_etablissement == "PARIS"
    assert lieu_from_db.code_insee_etablissement == "75013"
    assert lieu_from_db.departement_etablissement.numero == "75"


def test_fiche_detection_without_organisme_nuisible_shows_error(
    live_server,
    page: Page,
):
    statut_reglementaire = StatutReglementaire.objects.first()

    page.goto(f"{live_server.url}{reverse('sv:fiche-detection-creation')}")
    page.get_by_label("Statut réglementaire").select_option(value=str(statut_reglementaire.id))
    page.get_by_test_id("bottom-action-btns").get_by_role("button", name="Enregistrer").click()

    validation_message = page.locator("#id_organisme_nuisible").evaluate("el => el.validationMessage")
    assert validation_message in ["Please select an item in the list.", "Sélectionnez un élément dans la liste."]


def test_can_create_evenement_if_last_evenement_is_deleted(
    live_server, page: Page, mocked_authentification_user, form_elements: FicheDetectionFormDomElements
):
    EvenementFactory(numero_annee=datetime.now().year, numero_evenement=1, is_deleted=True)
    organisme_nuisible = OrganismeNuisibleFactory()
    statut_reglementaire = StatutReglementaireFactory()

    page.goto(f"{live_server.url}{reverse('sv:fiche-detection-creation')}")
    ChoiceJSPage(page, "#organisme-nuisible").try_select_option(organisme_nuisible.libelle_court)
    form_elements.statut_reglementaire_input.select_option(statut_reglementaire.libelle)
    page.get_by_test_id("bottom-action-btns").get_by_role("button", name="Enregistrer").click()

    assert Evenement.objects.last().numero == f"{datetime.now().year}.2"


def test_cant_access_fiche_detection_form_for_evenement_i_cant_see(client):
    evenement = EvenementFactory(createur=StructureFactory())
    assert client.get(evenement.get_absolute_url()).status_code == 403

    url = reverse("sv:fiche-detection-creation") + f"?evenement={evenement.id}"
    assert client.get(url).status_code == 403


def test_cant_forge_add_fiche_detection_for_evenement_i_cant_see(client):
    evenement = EvenementFactory(createur=StructureFactory())
    assert client.get(evenement.get_absolute_url()).status_code == 403

    prelevements = {}
    lieux = {}
    for i in range(20):
        prelevements.update(
            {
                f"prelevements-{i}-numero_rapport_inspection": [""],
                f"prelevements-{i}-laboratoire": [""],
                f"prelevements-{i}-numero_echantillon": [""],
                f"prelevements-{i}-structure_preleveuse": [""],
                f"prelevements-{i}-date_prelevement": [""],
                f"prelevements-{i}-matrice_prelevee": [""],
            }
        )
    for i in range(10):
        lieux.update(
            {
                f"lieux-{i}-nom": [""],
                f"lieux-{i}-adresse_lieu_dit": [""],
                f"lieux-{i}-commune": [""],
                f"lieux-{i}-code_insee": [""],
                f"lieux-{i}-departement": [""],
                f"lieux-{i}-site_inspection": [""],
                f"lieux-{i}-wgs84_longitude": [""],
                f"lieux-{i}-wgs84_latitude": [""],
                f"lieux-{i}-activite_etablissement": [""],
                f"lieux-{i}-pays_etablissement": [""],
                f"lieux-{i}-raison_sociale_etablissement": [""],
                f"lieux-{i}-adresse_etablissement": [""],
                f"lieux-{i}-siret_etablissement": [""],
                f"lieux-{i}-code_inupp_etablissement": [""],
                f"lieux-{i}-position_chaine_distribution_etablissement": [""],
            }
        )
    payload = {
        "evenement": evenement.id,
        "latest_version": 0,
        "lieux-TOTAL_FORMS": ["10"],
        "lieux-INITIAL_FORMS": ["0"],
        "lieux-MIN_NUM_FORMS": ["0"],
        "lieux-MAX_NUM_FORMS": ["1000"],
        **prelevements,
        **lieux,
    }
    response = client.post(reverse("sv:fiche-detection-creation"), data=payload)
    assert response.status_code == 403
    evenement.refresh_from_db()
    assert evenement.detections.count() == 0


def test_cant_see_add_detection_btn_to_existing_evenement_cloture(live_server, page: Page):
    evenement = EvenementFactory(etat=Evenement.Etat.CLOTURE)
    page.goto(f"{live_server.url}{evenement.get_absolute_url()}")
    page.get_by_role("tab", name="Détections")
    expect(page.get_by_role("link", name="Ajouter une détection")).not_to_be_visible()


def test_cant_access_add_detection_form_to_existing_evenement_cloture(client):
    evenement = EvenementFactory(etat=Evenement.Etat.CLOTURE)
    response = client.get(reverse("sv:fiche-detection-creation"), data={"evenement": evenement.id})
    assert response.status_code == 403


@pytest.mark.django_db
def test_cant_add_detection_to_existing_evenement_cloture(client):
    evenement = EvenementFactory(etat=Evenement.Etat.CLOTURE)
    response = client.post(
        reverse("sv:fiche-detection-creation"), data={"evenement": evenement.id, "latest_version": 0}
    )
    assert response.status_code == 403
    assert evenement.detections.count() == 0


def test_can_add_lieu_with_adresse_auto_complete(
    live_server,
    page: Page,
    form_elements: FicheDetectionFormDomElements,
    lieu_form_elements: LieuFormDomElements,
    choice_js_fill_from_element,
    ensure_departements,
):
    ensure_departements("Paris")
    call_count = {"count": 0}

    def handle(route):
        response = {
            "type": "FeatureCollection",
            "features": [
                {
                    "geometry": {"type": "Point", "coordinates": [2.304014, 48.840234]},
                    "properties": {
                        "label": "251 Rue de Vaugirard 75015 Paris",
                        "name": "251 Rue de Vaugirard",
                        "citycode": "75115",
                        "postcode": "75015",
                        "city": "Paris",
                        "context": "75, Paris, Île-de-France",
                    },
                },
            ],
        }
        route.fulfill(status=200, content_type="application/json", body=json.dumps(response))
        call_count["count"] += 1

    form_elements.page.route(
        f"{settings.GEOCODE_URL}/search/?q=251%20Rue%20de%20Vaugirard&limit=15",
        handle,
    )
    organisme_nuisible, _ = OrganismeNuisible.objects.get_or_create(
        libelle_court="Mon ON",
        libelle_long="Mon ON",
    )

    evenement_page = EvenementCreationPage(page, live_server)
    evenement_page.navigate()
    evenement_page.fill_required(FicheDetectionFactory.build(evenement__organisme_nuisible=organisme_nuisible))

    lieu_form_elements.open_new_form()
    lieu_form_elements.nom_input.fill("un lieu")
    lieu_form_elements.lieu_site_inspection_input.select_option("INCONNU")
    lieu_form_elements.fill_lieu_address("251 Rue de Vaugirard 75015 Paris", search="251 Rue de Vaugirard")
    assert call_count["count"] == 1

    lieu_form_elements.close_with(action="save")
    evenement_page.save()

    lieu = Lieu.objects.get()
    assert lieu.adresse_lieu_dit == "251 Rue de Vaugirard"
    assert lieu.commune == "Paris"
    assert lieu.code_insee == "75115"
    assert lieu.code_postal == "75015"
    assert lieu.departement.nom == "Paris"
    assert lieu.wgs84_latitude == 48.840234
    assert lieu.wgs84_longitude == 2.304014


def test_lieu_map(
    live_server,
    page: Page,
    form_elements: FicheDetectionFormDomElements,
    lieu_form_elements: LieuFormDomElements,
    ensure_departements,
):
    ensure_departements("Paris")
    call_count = {"count": 0}

    def handle(route):
        response = {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "properties": {
                        "postcode": "75019",
                        "citycode": "75119",
                        "city": "Paris",
                    },
                }
            ],
        }
        route.fulfill(status=200, content_type="application/json", body=json.dumps(response))
        call_count["count"] += 1

    page.route(lambda url: url.startswith(settings.REVERSE_GEO_API), handle)

    organisme_nuisible, _ = OrganismeNuisible.objects.get_or_create(
        libelle_court="Mon ON",
        libelle_long="Mon ON",
    )

    evenement_page = EvenementCreationPage(page, live_server)
    evenement_page.navigate()
    evenement_page.fill_required(FicheDetectionFactory.build(evenement__organisme_nuisible=organisme_nuisible))

    lieu_form_elements.open_new_form()
    lieu_form_elements.nom_input.fill("un lieu")
    lieu_form_elements.lieu_site_inspection_input.select_option("INCONNU")

    map = page.locator("canvas").locator("visible=true")
    box = map.bounding_box()
    x = box["x"] + box["width"] / 2
    y = box["y"] + box["height"] / 2
    page.mouse.dblclick(x, y)
    page.wait_for_timeout(1000)
    assert call_count["count"] == 1

    lieu_form_elements.close_with(action="save")
    evenement_page.save()

    lieu = Lieu.objects.get()
    assert lieu.commune == "Paris"
    assert lieu.code_insee == "75119"
    assert lieu.code_postal == "75019"
    assert lieu.departement.nom == "Paris"
    assert 48.5 < lieu.wgs84_latitude < 49
    assert 2.1 < lieu.wgs84_longitude < 2.5


def test_can_add_lieu_with_adresse_etablissement_autocomplete(
    live_server,
    page: Page,
    form_elements: FicheDetectionFormDomElements,
    lieu_form_elements: LieuFormDomElements,
    ensure_departements,
):
    call_count = {"count": 0}
    ensure_departements("Paris")

    def handle(route):
        response = {
            "type": "FeatureCollection",
            "features": [
                {
                    "geometry": {"type": "Point", "coordinates": [2.304014, 48.840234]},
                    "properties": {
                        "label": "251 Rue de Vaugirard 75015 Paris",
                        "name": "251 Rue de Vaugirard",
                        "citycode": "75115",
                        "postcode": "75015",
                        "city": "Paris",
                        "context": "75, Paris, Île-de-France",
                    },
                },
            ],
        }
        route.fulfill(status=200, content_type="application/json", body=json.dumps(response))
        call_count["count"] += 1

    form_elements.page.route(
        f"{settings.GEOCODE_URL}/search/?q=251%20Rue%20de%20Vaugirard&limit=15",
        handle,
    )
    organisme_nuisible, _ = OrganismeNuisible.objects.get_or_create(
        libelle_court="Mon ON",
        libelle_long="Mon ON",
    )

    evenement_page = EvenementCreationPage(page, live_server)
    evenement_page.navigate()
    evenement_page.fill_required(FicheDetectionFactory.build(evenement__organisme_nuisible=organisme_nuisible))

    lieu_form_elements.open_new_form()
    lieu_form_elements.nom_input.fill("un lieu")
    lieu_form_elements.lieu_site_inspection_input.select_option("INCONNU")
    lieu_form_elements.is_etablissement_checkbox.click(force=True)
    lieu_form_elements.fill_etablissement_address("251 Rue de Vaugirard 75015 Paris", search="251 Rue de Vaugirard")
    assert call_count["count"] == 1
    lieu_form_elements.close_with(action="save")
    evenement_page.save()

    lieu = Lieu.objects.get()
    assert lieu.adresse_etablissement == "251 Rue de Vaugirard"
    assert lieu.commune_etablissement == "Paris"
    assert lieu.code_insee_etablissement == "75115"
    assert lieu.departement_etablissement.nom == "Paris"
    assert lieu.pays_etablissement == "FR"


def test_add_lieu_with_supply_chain(
    live_server,
    page: Page,
    form_elements: FicheDetectionFormDomElements,
    lieu_form_elements: LieuFormDomElements,
):
    organisme_nuisible, _ = OrganismeNuisible.objects.get_or_create(
        libelle_court="Mon ON",
        libelle_long="Mon ON",
    )
    supply_chain_position = PositionChaineDistributionFactory()

    evenement_page = EvenementCreationPage(page, live_server)
    evenement_page.navigate()
    evenement_page.fill_required(FicheDetectionFactory.build(evenement__organisme_nuisible=organisme_nuisible))

    lieu_form_elements.open_new_form()
    lieu_form_elements.nom_input.click()
    lieu_form_elements.nom_input.fill("Chez moi")
    lieu_form_elements.lieu_site_inspection_input.select_option("INCONNU")
    lieu_form_elements.set_supply_chain(supply_chain_position.libelle)
    lieu_form_elements.close_with(action="save")

    expect(page.locator("#lieux")).to_contain_text(supply_chain_position.libelle)
    evenement_page.save()

    fiche = FicheDetection.objects.get()
    lieu = fiche.lieux.get()
    assert lieu.position_chaine_distribution_etablissement.libelle == supply_chain_position.libelle


def test_cant_delete_lieu_with_associated_prelevement(
    live_server,
    page: Page,
    form_elements: FicheDetectionFormDomElements,
    prelevement_form_elements: PrelevementFormDomElements,
    lieu_form_elements: LieuFormDomElements,
):
    organisme_nuisible, _ = OrganismeNuisible.objects.get_or_create(libelle_court="Mon ON", libelle_long="Mon ON")
    fiche_detection = FicheDetectionFactory.build(evenement__organisme_nuisible=organisme_nuisible)
    lieu = LieuFactory.build(fiche_detection=fiche_detection)
    prelevement = PrelevementFactory.build(lieu=lieu)

    evenement_page = EvenementCreationPage(page, live_server)
    evenement_page.navigate()
    evenement_page.fill_required(fiche_detection)

    lieu_form_elements.open_new_form()
    lieu_form_elements.nom_input.fill(lieu.nom)
    lieu_form_elements.lieu_site_inspection_input.select_option("INCONNU")
    lieu_form_elements.close_with(action="save")

    form_elements.add_prelevement_btn.click()
    prelevement_form_elements.lieu_input.select_option(lieu.nom)
    prelevement_form_elements.structure_input.select_option(str(prelevement.structure_preleveuse.id))
    prelevement_form_elements.numero_echantillon_input.fill(prelevement.numero_echantillon)
    prelevement_form_elements.date_prelevement_input.fill(prelevement.date_prelevement.strftime("%Y-%m-%d"))
    prelevement_form_elements.type_analyse_input("première intention").click()
    prelevement_form_elements.resultat_input(prelevement.resultat).click()
    prelevement_form_elements.date_rapport_analyse_input.fill(prelevement.date_rapport_analyse.strftime("%Y-%m-%d"))
    prelevement_form_elements.save_btn.click()

    generic_test_cant_delete_lieu_with_associated_prelevement(prelevement, evenement_page)


@pytest.mark.django_db
def test_prelevement_espece_echantillon_is_preserved_in_template(
    live_server,
    page: Page,
    form_elements: FicheDetectionFormDomElements,
    prelevement_form_elements: PrelevementFormDomElements,
):
    detection: FicheDetection = FicheDetectionFactory(with_prelevement=True)
    EspeceEchantillonFactory.create_batch(10)
    prelevement = detection.lieux.first().prelevements.first()

    page.goto(f"{live_server.url}{detection.get_update_url()}")
    page.get_by_test_id("prelevement-update-btn").first.click()

    assert prelevement_form_elements.espece_echantillon_input.input_value() == f"{prelevement.espece_echantillon.pk}"
    assert prelevement.espece_echantillon.libelle in prelevement_form_elements.espece_echantillon_choices.inner_text()


@pytest.mark.django_db
def test_can_clone_prelevement_from_existing(
    live_server,
    page: Page,
    prelevement_form_elements: PrelevementFormDomElements,
):
    detection: FicheDetection = FicheDetectionFactory(with_prelevement=True)
    EspeceEchantillonFactory.create_batch(10)
    prelevements = detection.lieux.first().prelevements

    assert prelevements.count() == 1

    evenement_page = EvenementUpdatePage(page, live_server)
    evenement_page.navigate(detection)

    page.get_by_test_id("prelevement-diplicate-btn").click()
    prelevement = prelevements.first()
    assert (
        prelevement_form_elements.numero_rapport_inspection_input.input_value() == prelevement.numero_rapport_inspection
    )
    assert prelevement_form_elements.numero_echantillon_input.input_value() == prelevement.numero_echantillon
    assert prelevement_form_elements.lieu_input.input_value() == prelevement.lieu.nom
    assert prelevement_form_elements.structure_input.input_value() == f"{prelevement.structure_preleveuse.pk}"
    assert prelevement_form_elements.matrice_prelevee_input.input_value() == f"{prelevement.matrice_prelevee.pk}"
    assert prelevement_form_elements.date_prelevement_input.input_value() == f"{prelevement.date_prelevement}"
    assert prelevement_form_elements.espece_echantillon_input.input_value() == f"{prelevement.espece_echantillon.pk}"
    assert prelevement.espece_echantillon.libelle in prelevement_form_elements.espece_echantillon_choices.inner_text()
    prelevement_form_elements.resultat_input(Prelevement.Resultat.DETECTE).click()
    prelevement_form_elements.type_analyse_input("première intention").click()
    prelevement_form_elements.save_btn.click()
    evenement_page.save()

    assert prelevements.count() == 2


@pytest.mark.django_db
def test_fiche_detection_organisme_nuisible_are_sorted(live_server, page: Page, choice_js_get_all_values):
    OrganismeNuisible.objects.all().delete()
    OrganismeNuisibleFactory(libelle_court="Zallard")
    OrganismeNuisibleFactory(libelle_court="Allard")
    page.goto(f"{live_server.url}{reverse('sv:fiche-detection-creation')}")
    assert choice_js_get_all_values(page, "#organisme-nuisible") == [
        "Allard",
        "Zallard",
    ]


@pytest.mark.parametrize(
    "scenario,should_remain",
    (
        ({"total": 1}, 1),
        ({"total": 2}, 2),
        ({"total": 3}, 3),
        ({"total": 5, "cancel": 2, "remove": 1}, 2),
        ({"total": 3, "remove": 1}, 2),
        ({"total": 3, "remove": 3}, 0),
    ),
    ids=lambda scenario, *_: f"{scenario!r}",
)
def test_elements_infestes(live_server, page: Page, assert_models_are_equal, scenario, should_remain):
    scenario = {"cancel": 0, "remove": 0, **scenario}

    add_count = scenario["total"] - scenario["cancel"] - scenario["remove"]
    to_add = ElementInfesteFactory.build_batch(add_count, espece=EspeceEchantillonFactory())
    to_cancel = ElementInfesteFactory.build_batch(scenario["cancel"], espece=EspeceEchantillonFactory())
    to_remove = ElementInfesteFactory.build_batch(scenario["remove"], espece=EspeceEchantillonFactory())

    all_elements = [*to_add, *to_cancel, *to_remove]

    fiche: FicheDetection = FicheDetectionFactory.build(
        evenement__organisme_nuisible=OrganismeNuisibleFactory(),
        evenement__statut_reglementaire=StatutReglementaireFactory(),
    )

    evenement_page = EvenementCreationPage(page, live_server)
    evenement_page.navigate()

    expect(evenement_page.empty_message).to_be_visible()

    evenement_page.fill_required(fiche)

    for element in all_elements:
        should_cancel = element in to_cancel
        evenement_page.fill_new_form_and_check(element, action="cancel" if should_cancel else "save")

        if not should_cancel:
            generated_card = evenement_page.elements_cards.last
            expect(generated_card.locator(".fr-card__title")).to_contain_text(element.get_type_display())
            expect(generated_card.locator(".fr-card__desc")).to_contain_text(f"Espèce végétale : {element.espece}")
            expect(generated_card.locator(".fr-card__desc")).to_contain_text(
                f"Quantité d’éléments infestés : {element.quantite_with_unite}"
            )

        if element in to_remove:
            evenement_page.remove_last_card()

    if should_remain:
        expect(evenement_page.empty_message).not_to_be_visible()
    else:
        expect(evenement_page.empty_message).to_be_visible()

    evenement_page.save()

    fiche = FicheDetection.objects.get()
    assert fiche.elements_infestes.count() == should_remain
    for expected, actual in zip(to_add, fiche.elements_infestes.all()):
        assert_models_are_equal(expected, actual, to_exclude=("_state", "id", "fiche_detection_id"))


def test_elements_infestes_card_content(live_server, page: Page, assert_models_are_equal):
    evenement_page = EvenementCreationPage(page, live_server)
    evenement_page.navigate()

    element = ElementInfesteFactory.build(espece=EspeceEchantillonFactory())
    evenement_page.fill_new_form_and_check(element, action="save")
    expect(evenement_page.elements_cards.last.locator(".fr-card__title")).to_contain_text(element.get_type_display())
    expect(evenement_page.elements_cards.last.locator(".fr-card__desc")).to_contain_text(
        f"Espèce végétale : {element.espece}"
    )
    expect(evenement_page.elements_cards.last.locator(".fr-card__desc")).to_contain_text(
        f"Quantité d’éléments infestés : {element.quantite_with_unite}"
    )

    element = ElementInfesteFactory.build(quantite="", espece=EspeceEchantillonFactory())
    evenement_page.fill_new_form_and_check(element, action="save")
    expect(evenement_page.elements_cards.last.locator(".fr-card__desc")).to_contain_text(
        f"Espèce végétale : {element.espece}"
    )
    expect(evenement_page.elements_cards.last.locator(".fr-card__desc")).not_to_contain_text(
        "Quantité d’éléments infestés"
    )

    element = ElementInfesteFactory.build(espece=None)
    evenement_page.fill_new_form_and_check(element, action="save")
    expect(evenement_page.elements_cards.last.locator(".fr-card__desc")).not_to_contain_text("Espèce végétale")
    expect(evenement_page.elements_cards.last.locator(".fr-card__desc")).to_contain_text(
        f"Quantité d’éléments infestés : {element.quantite_with_unite}"
    )
