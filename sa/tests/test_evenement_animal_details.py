import datetime

from playwright.sync_api import Page, expect

from core.factories import StructureFactory
from core.mixins import WithEtatMixin
from core.models import LienLibre
from sa.models import EvenementAnimal, Typage
from sa.models.evenement import StatutAnimal
from sa.tests.factories import DNCFactory, EspeceConcerneeFactory, EvenementAnimalFactory, TuberculoseFactory
from sa.tests.pages import EvenementAnimalDetailsPage
from sv.models import Evenement


def test_evenement_animal_details_page_header(live_server, page: Page):
    evenement = EvenementAnimalFactory()

    details_page = EvenementAnimalDetailsPage(page, live_server.url)
    details_page.navigate(evenement)

    assert details_page.title.text_content() == f"Événement {evenement.numero}"
    assert details_page.etat_badge.text_content() == evenement.get_etat_display()
    assert details_page.statut_evenement_badge.text_content() == evenement.get_statut_evenement_display()


def test_evenement_animal_details_page_informations_generales_block(live_server, page: Page):
    evenement = EvenementAnimalFactory()

    details_page = EvenementAnimalDetailsPage(page, live_server.url)
    details_page.navigate(evenement)

    block = (
        details_page.page.locator(".detail-content")
        .get_by_role("heading", name="Informations générales", exact=True)
        .locator("..")
    )
    expect(block.get_by_text(evenement.maladie.name, exact=True)).to_be_visible()
    expect(block.get_by_text(evenement.espece.name, exact=True)).to_be_visible()
    expect(block.get_by_text(evenement.get_statut_animal_display(), exact=True)).to_be_visible()


def test_evenement_animal_details_page_informations_block(live_server, page: Page):
    evenement = EvenementAnimalFactory()

    details_page = EvenementAnimalDetailsPage(page, live_server.url)
    details_page.navigate(evenement)

    block = (
        details_page.page.locator(".detail-content")
        .get_by_role("heading", name="Informations", exact=True)
        .locator("..")
    )
    expect(block.get_by_text(evenement.date_creation.strftime("%d/%m/%Y"), exact=True)).to_be_visible()
    expect(block.get_by_text(evenement.get_statut_evenement_display(), exact=True)).to_be_visible()
    expect(block.get_by_text(evenement.date_statut_changed.strftime("%d/%m/%Y"), exact=True)).to_be_visible()


def test_evenement_animal_details_page_detenteur_etablissement_block(live_server, page: Page):
    evenement = EvenementAnimalFactory(statut_animal=StatutAnimal.DETENU)

    details_page = EvenementAnimalDetailsPage(page, live_server.url)
    details_page.navigate(evenement)

    block = details_page.block("Détenteur : Établissement")
    expect(block.get_by_text(evenement.numero_identifiant_etablissement, exact=True)).to_be_visible()
    expect(block.get_by_text(evenement.autre_identifiant_etablissement, exact=True)).to_be_visible()
    expect(block.get_by_text(evenement.siret_etablissement, exact=True)).to_be_visible()
    expect(block.get_by_text(evenement.raison_sociale_etablissement, exact=True)).to_be_visible()
    expect(block.get_by_text(evenement.adresse_lieu_dit_etablissement, exact=True)).to_be_visible()
    expect(block.get_by_text(evenement.commune_etablissement, exact=True)).to_be_visible()
    expect(block.get_by_text(str(evenement.departement_etablissement), exact=True)).to_be_visible()
    expect(block.get_by_text(evenement.code_insee_etablissement, exact=True)).to_be_visible()
    expect(block.get_by_text(evenement.get_pays_etablissement_display(), exact=True)).to_be_visible()


def test_evenement_animal_details_page_detenteur_particulier_block(live_server, page: Page):
    evenement = EvenementAnimalFactory(particulier=True, statut_animal=StatutAnimal.DETENU)

    details_page = EvenementAnimalDetailsPage(page, live_server.url)
    details_page.navigate(evenement)

    block = details_page.block("Détenteur : Particulier")
    expect(block.get_by_text(evenement.nom_particulier, exact=True)).to_be_visible()
    expect(block.get_by_text(evenement.prenom_particulier, exact=True)).to_be_visible()
    expect(block.get_by_text(evenement.adresse_particulier, exact=True)).to_be_visible()
    expect(block.get_by_text(evenement.commune_particulier, exact=True)).to_be_visible()
    expect(block.get_by_text(str(evenement.departement_particulier), exact=True)).to_be_visible()
    expect(block.get_by_text(evenement.code_insee_particulier, exact=True)).to_be_visible()
    expect(block.get_by_text(evenement.email_particulier, exact=True)).to_be_visible()
    expect(block.get_by_text(evenement.telephone_particulier, exact=True)).to_be_visible()


def test_evenement_animal_details_page_localisation_block(live_server, page: Page):
    evenement = EvenementAnimalFactory()

    details_page = EvenementAnimalDetailsPage(page, live_server.url)
    details_page.navigate(evenement)

    block = details_page.block("Localisation")
    expect(block.get_by_text(evenement.adresse_lieu_dit, exact=True)).to_be_visible()
    expect(block.get_by_text(evenement.commune, exact=True)).to_be_visible()
    expect(block.get_by_text(evenement.code_insee, exact=True)).to_be_visible()
    expect(block.get_by_text(str(evenement.departement), exact=True)).to_be_visible()
    expect(block.get_by_text(evenement.numero_identifiant, exact=True)).to_be_visible()
    expect(block.get_by_text(evenement.get_type_lieu_display(), exact=True)).to_be_visible()
    expect(block.get_by_text("Latitude", exact=True)).to_be_visible()
    expect(block.get_by_text("Longitude", exact=True)).to_be_visible()
    expect(page.locator('[data-controller="map-viewer"]')).to_be_visible()


def test_evenement_animal_details_page_with_missing_information(live_server, page: Page):
    evenement = EvenementAnimalFactory(numero_identifiant="", adresse_lieu_dit="")

    details_page = EvenementAnimalDetailsPage(page, live_server.url)
    details_page.navigate(evenement)

    block = details_page.block("Localisation")
    expect(block.get_by_text("Vide").first).to_be_visible()


def test_evenement_animal_details_page_mesures_block_needs_arrete(live_server, page: Page):
    evenement = EvenementAnimalFactory(maladie__needs_arrete=True, statut_animal=StatutAnimal.DETENU)

    details_page = EvenementAnimalDetailsPage(page, live_server.url)
    details_page.navigate(evenement)

    block = details_page.block("Mesures de gestion")
    expect(block.get_by_test_id("apms")).to_be_visible()
    expect(block.get_by_test_id("apms")).to_have_text(evenement.date_apms.strftime("%d/%m/%Y"))
    expect(block.get_by_test_id("apdi")).to_be_visible()
    expect(block.get_by_test_id("apdi")).to_have_text(evenement.date_apdi.strftime("%d/%m/%Y"))
    expect(block.get_by_test_id("levee")).to_be_visible()
    expect(block.get_by_test_id("levee")).to_have_text(evenement.date_levee.strftime("%d/%m/%Y"))


def test_evenement_animal_details_page_mesures_block_needs_dates_desinfection(live_server, page: Page):
    evenement = EvenementAnimalFactory(maladie=DNCFactory(), statut_animal=StatutAnimal.DETENU)

    details_page = EvenementAnimalDetailsPage(page, live_server.url)
    details_page.navigate(evenement)

    block = details_page.block("Mesures de gestion")
    expect(block.get_by_text(evenement.date_d_zero.strftime("%d/%m/%Y"), exact=True)).to_be_visible()
    expect(block.get_by_text(evenement.date_nd1.strftime("%d/%m/%Y"), exact=True)).to_be_visible()
    expect(block.get_by_text(evenement.date_nd2.strftime("%d/%m/%Y"), exact=True)).to_be_visible()


def test_evenement_animal_details_page_mesures_block_needs_date_nd(live_server, page: Page):
    evenement = EvenementAnimalFactory(maladie=TuberculoseFactory(), statut_animal=StatutAnimal.DETENU)

    details_page = EvenementAnimalDetailsPage(page, live_server.url)
    details_page.navigate(evenement)

    block = details_page.block("Mesures de gestion")
    expect(block.get_by_text(evenement.date_nd.strftime("%d/%m/%Y"), exact=True)).to_be_visible()


def test_can_publish_from_evenement_animal_details_page(live_server, page: Page):
    evenement = EvenementAnimalFactory()
    assert evenement.is_draft is True

    details_page = EvenementAnimalDetailsPage(page, live_server.url)
    details_page.navigate(evenement)
    details_page.publish()

    evenement.refresh_from_db()
    assert evenement.is_draft is False
    assert evenement.etat == Evenement.Etat.EN_COURS

    assert details_page.title.text_content() == f"Événement {evenement.numero}"
    assert details_page.etat_badge.text_content() == evenement.get_etat_display()
    assert details_page.statut_evenement_badge.text_content() == evenement.get_statut_evenement_display()
    expect(details_page.page.get_by_text("Évènement publié avec succès", exact=True)).to_be_visible()
    block = details_page.block("Informations")
    expect(block.get_by_text(datetime.date.today().strftime("%d/%m/%Y"), exact=True)).to_have_count(2)


def test_cant_view_draft_from_other_structure(live_server, page: Page):
    evenement = EvenementAnimalFactory()
    evenement.createur = StructureFactory()
    evenement.save()
    assert evenement.is_draft is True

    response = page.goto(f"{live_server.url}{evenement.get_absolute_url()}")
    assert response.status == 403


def test_evenement_animal_details_page_adis_block(live_server, page: Page):
    evenement = EvenementAnimalFactory(maladie__needs_arrete=True)

    details_page = EvenementAnimalDetailsPage(page, live_server.url)
    details_page.navigate(evenement)

    block = details_page.block("ADIS")

    expect(block.get_by_text(evenement.get_foyer_display(), exact=True)).to_be_visible()
    expect(block.get_by_text(evenement.numero_adis, exact=True)).to_be_visible()
    expect(block.get_by_text(evenement.date_notification_adis.strftime("%d/%m/%Y"), exact=True)).to_be_visible()
    expect(block.get_by_text(evenement.date_cloture_adis.strftime("%d/%m/%Y"), exact=True)).to_be_visible()
    expect(block.get_by_test_id("effectif_retenu")).to_be_visible()
    expect(block.get_by_test_id("effectif_retenu")).to_have_text(str(evenement.effectif_retenu))
    expect(block.get_by_text(evenement.get_origine_infection_display(), exact=True)).to_be_visible()
    expect(block.get_by_text(evenement.mesures_controle_labels, exact=True)).to_be_visible()


def test_evenement_animal_details_page_enquete_block(live_server, page: Page):
    for_free_link = EvenementAnimalFactory(etat=EvenementAnimal.Etat.EN_COURS)
    for_other_free_link = EvenementAnimalFactory(etat=EvenementAnimal.Etat.EN_COURS)
    evenement = EvenementAnimalFactory(maladie__needs_arrete=True)
    LienLibre.objects.create(related_object_1=evenement, related_object_2=for_free_link)
    LienLibre.objects.create(related_object_1=evenement, related_object_2=for_other_free_link)

    details_page = EvenementAnimalDetailsPage(page, live_server.url)
    details_page.navigate(evenement)

    block = details_page.block("Enquête épidémiologique")

    expect(block.get_by_text(evenement.commentaire, exact=True)).to_be_visible()
    expect(block.get_by_text(str(for_free_link), exact=True)).to_be_visible()
    expect(block.get_by_text(str(for_other_free_link), exact=True)).to_be_visible()


def test_evenement_animal_details_page_especes_concernees_block(live_server, page: Page):
    evenement = EvenementAnimalFactory(statut_animal=StatutAnimal.DETENU)
    espece_1 = EspeceConcerneeFactory(evenement=evenement)
    espece_2 = EspeceConcerneeFactory(evenement=evenement)

    details_page = EvenementAnimalDetailsPage(page, live_server.url)
    details_page.navigate(evenement)

    assert details_page.get_especes_concernees_values() == [
        [
            espece_1.espece.name,
            str(espece_1.identifiant),
            "Vide",
            str(espece_1.presents),
            str(espece_1.morts),
            str(espece_1.cas),
            str(espece_1.abattus),
            str(espece_1.depeuples),
            str(espece_1.vaccines),
        ],
        [
            espece_2.espece.name,
            str(espece_2.identifiant),
            "Vide",
            str(espece_2.presents),
            str(espece_2.morts),
            str(espece_2.cas),
            str(espece_2.abattus),
            str(espece_2.depeuples),
            str(espece_2.vaccines),
        ],
    ]


def test_evenement_animal_details_page_especes_concernees_block_when_empty(live_server, page: Page):
    evenement = EvenementAnimalFactory(statut_animal=StatutAnimal.DETENU)
    espece_1 = EspeceConcerneeFactory(
        evenement=evenement,
        identifiant="",
        presents=None,
        morts=None,
        cas=None,
        abattus=None,
        depeuples=None,
        vaccines=None,
    )
    details_page = EvenementAnimalDetailsPage(page, live_server.url)
    details_page.navigate(evenement)

    assert details_page.get_especes_concernees_values() == [
        [
            espece_1.espece.name,
            "Vide",
            "Vide",
            "Vide",
            "Vide",
            "Vide",
            "Vide",
            "Vide",
            "Vide",
        ]
    ]


def test_evenement_animal_details_page_contexte_block(live_server, page: Page):
    evenement = EvenementAnimalFactory()

    details_page = EvenementAnimalDetailsPage(page, live_server.url)
    details_page.navigate(evenement)

    block = details_page.block("Éléments de contexte de la suspicion")
    expect(block.get_by_text(evenement.get_context_suspicion_display(), exact=True)).to_be_visible()
    expect(block.get_by_text(evenement.date_first_symptoms.strftime("%d/%m/%Y"), exact=True)).to_be_visible()
    expect(block.get_by_text(evenement.get_human_involved_display(), exact=True)).to_be_visible()
    expect(block.get_by_text(evenement.description, exact=True)).to_be_visible()


def test_evenement_animal_details_page_typage_block(live_server, page: Page):
    maladie = TuberculoseFactory()
    typage, _ = Typage.objects.get_or_create(
        maladie=maladie, valeur_niveau_2="Mycobacterium bovis", valeur_niveau_3="SB1095"
    )
    evenement = EvenementAnimalFactory(
        maladie=maladie,
        typage=typage,
        typage_champ_libre="Test champ libre",
    )

    details_page = EvenementAnimalDetailsPage(page, live_server.url)
    details_page.navigate(evenement)

    block = details_page.block("Typage")
    expect(block.get_by_text(evenement.typage.valeur_niveau_2, exact=True)).to_be_visible()
    expect(block.get_by_text(evenement.typage.valeur_niveau_3, exact=True)).to_be_visible()
    expect(block.get_by_text(evenement.typage_champ_libre, exact=True)).to_be_visible()
    expect(block.get_by_text("Espèce", exact=True)).to_be_visible()
    expect(block.get_by_text("Spoligotype", exact=True)).to_be_visible()
    expect(block.get_by_text("Autre spoligotype", exact=True)).to_be_visible()


def test_evenement_animal_detail_page_synthese_content_detenu(live_server, page: Page):
    evenement = EvenementAnimalFactory(
        etat=WithEtatMixin.Etat.EN_COURS, maladie=TuberculoseFactory(), statut_animal=StatutAnimal.DETENU
    )

    details_page = EvenementAnimalDetailsPage(page, live_server.url)
    details_page.navigate(evenement)

    expect(details_page.block("Informations générales")).to_be_visible()
    expect(details_page.block("Informations")).to_be_visible()
    expect(details_page.block("Enquête épidémiologique")).to_be_visible()
    expect(details_page.block("Espèces concernées et exposées")).to_be_visible()
    expect(details_page.block("Mesures de gestion")).to_be_visible()
    expect(details_page.block("Analyses")).to_be_visible()
    expect(details_page.block("Typage")).to_be_visible()
    expect(details_page.block("Vétérinaires")).to_be_visible()

    details_page.open_synthese()

    expect(details_page.block("Informations générales")).to_be_visible()
    expect(details_page.block("Informations")).to_be_visible()
    expect(details_page.block("Enquête épidémiologique")).not_to_be_visible()
    expect(details_page.block("Espèces concernées et exposées")).not_to_be_visible()
    expect(details_page.block("Mesures de gestion")).not_to_be_visible()
    expect(details_page.block("Analyses")).not_to_be_visible()
    expect(details_page.block("Typage")).not_to_be_visible()
    expect(details_page.block("Vétérinaires")).not_to_be_visible()


def test_evenement_animal_detail_page_synthese_content_sauvage(live_server, page: Page):
    evenement = EvenementAnimalFactory(
        etat=WithEtatMixin.Etat.EN_COURS, maladie=TuberculoseFactory(), statut_animal=StatutAnimal.SAUVAGE
    )

    details_page = EvenementAnimalDetailsPage(page, live_server.url)
    details_page.navigate(evenement)

    expect(details_page.block("Informations générales")).to_be_visible()
    expect(details_page.block("Informations")).to_be_visible()
    expect(details_page.block("Enquête épidémiologique")).to_be_visible()
    expect(details_page.block("Espèces concernées et exposées")).to_be_visible()
    expect(details_page.block("Mesures de gestion")).not_to_be_visible()
    expect(details_page.block("Analyses")).to_be_visible()
    expect(details_page.block("Typage")).to_be_visible()
    expect(details_page.block("Vétérinaires")).to_be_visible()

    details_page.open_synthese()

    expect(details_page.block("Informations générales")).to_be_visible()
    expect(details_page.block("Informations")).to_be_visible()
    expect(details_page.block("Enquête épidémiologique")).not_to_be_visible()
    expect(details_page.block("Espèces concernées et exposées")).not_to_be_visible()
    expect(details_page.block("Mesures de gestion")).not_to_be_visible()
    expect(details_page.block("Analyses")).not_to_be_visible()
    expect(details_page.block("Typage")).not_to_be_visible()
    expect(details_page.block("Vétérinaires")).not_to_be_visible()


def test_evenement_animal_details_page_block_in_draft(live_server, page: Page):
    evenement = EvenementAnimalFactory(etat=WithEtatMixin.Etat.BROUILLON)
    details_page = EvenementAnimalDetailsPage(page, live_server.url)
    details_page.navigate(evenement)
    expect(details_page.page.get_by_text("Informations générales", exact=True).filter(visible=True)).to_have_count(1)
