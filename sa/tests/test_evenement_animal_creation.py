from datetime import date
import json
import re

from django.urls import reverse
from django.utils import timezone
from playwright.sync_api import Page, expect
import pytest

from core.factories import DepartementFactory
from core.models import LienLibre
from sa.models import EvenementAnimal
from sa.models.evenement import StatutAnimal, TypeLieu
from sa.tests.factories import (
    AcarapioseFactory,
    EspeceFactory,
    EvenementAnimalFactory,
    MaladieFactory,
    TuberculoseFactory,
)
from sa.tests.pages import EvenementAnimalDetailsPage, EvenementAnimalFormPage, EvenementListPage
from seves import settings
from sv.models import Evenement


def test_can_create_evenement_animal_with_required_fields_only_from_list_page(
    live_server, mocked_authentification_user, page: Page
):
    input_data = EvenementAnimalFactory()
    list_page = EvenementListPage(page, live_server.url)
    list_page.navigate()
    list_page.open_pre_creation_form()
    list_page.fill_pre_creation_form(input_data)

    list_page.page.wait_for_url("**/sa/evenement-animal/creation**")
    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.fill_required_fields(input_data)
    creation_page.submit_as_draft()

    evenement = EvenementAnimal.objects.exclude(id=input_data.pk).get()
    assert evenement.createur == mocked_authentification_user.agent.structure
    assert evenement.maladie == input_data.maladie
    assert evenement.espece == input_data.espece
    assert evenement.statut_animal == input_data.statut_animal
    assert evenement.statut_evenement == input_data.statut_evenement
    assert evenement.date_statut_changed == input_data.date_statut_changed
    assert evenement.type_lieu == input_data.type_lieu
    assert evenement.coordinates == input_data.coordinates


def test_can_create_evenement_animal_with_required_fields_only_from_detail_page(live_server, page: Page):
    existing_object = EvenementAnimalFactory()
    input_data = EvenementAnimalFactory()
    detail_page = EvenementAnimalDetailsPage(page, live_server.url)
    detail_page.navigate(existing_object)
    detail_page.open_pre_creation_form()
    detail_page.fill_pre_creation_form(input_data)

    detail_page.page.wait_for_url("**/sa/evenement-animal/creation**")
    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.fill_required_fields(input_data)
    creation_page.submit_as_draft()

    assert EvenementAnimal.objects.count() == 3


def test_pre_creation_form_shows_description_message(live_server, page: Page):
    input_data = EvenementAnimalFactory(maladie=TuberculoseFactory())
    list_page = EvenementListPage(page, live_server.url)
    list_page.navigate()
    list_page.open_pre_creation_form()
    list_page.fill_maladie(input_data)
    expect(
        list_page.pre_creation_modal.get_by_text(
            "Les événements concernant une tuberculose peu commune ou dont on suspecte un impact zoonotique doivent être notifiés dans Sèves. Tous les autres événements restent traités dans SIGAL et CartoGIP.",
            exact=True,
        )
    ).to_be_visible()


def test_can_create_evenement_animal_with_required_fields_only(live_server, mocked_authentification_user, page: Page):
    input_data = EvenementAnimalFactory.build()
    maladie = MaladieFactory()
    espece = EspeceFactory()

    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.navigate(maladie, espece, input_data.statut_animal)
    expect(creation_page.statut_evenement).to_have_value("SUSPECT")
    expect(creation_page.date_statut_changed).to_have_value(
        timezone.localtime(timezone.now()).date().strftime("%Y-%m-%d")
    )
    creation_page.fill_required_fields(input_data)
    creation_page.submit_as_draft()

    evenement = EvenementAnimal.objects.get()
    assert evenement.createur == mocked_authentification_user.agent.structure
    assert evenement.maladie == maladie
    assert evenement.espece == espece
    assert evenement.statut_animal == input_data.statut_animal
    assert evenement.statut_evenement == input_data.statut_evenement
    assert evenement.date_statut_changed == input_data.date_statut_changed
    assert evenement.is_draft is True

    expect(creation_page.page.get_by_text("L’évènement a été créé avec succès.", exact=True)).to_be_visible()
    contact_agent = mocked_authentification_user.agent.contact_set.get()
    contact_structure = mocked_authentification_user.agent.structure.contact_set.get()
    assert evenement.contacts.count() == 2
    assert contact_agent in evenement.contacts.all()
    assert contact_structure in evenement.contacts.all()


def test_can_publish_evenement_animal_with_required_fields_only(live_server, mocked_authentification_user, page: Page):
    input_data = EvenementAnimalFactory.build()
    maladie = MaladieFactory()
    espece = EspeceFactory()

    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.navigate(maladie, espece, input_data.statut_animal)
    creation_page.fill_required_fields(input_data)
    creation_page.publish()

    evenement = EvenementAnimal.objects.get()
    assert evenement.createur == mocked_authentification_user.agent.structure
    assert evenement.date_publication is not None
    assert evenement.is_draft is False
    assert evenement.etat == Evenement.Etat.EN_COURS

    expect(creation_page.page.get_by_text("L’évènement a été publié avec succès.", exact=True)).to_be_visible()


def test_cancel_creation_without_required_fields_redirects_to_list_and_creates_nothing(live_server, page: Page):
    maladie = MaladieFactory()
    espece = EspeceFactory()

    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.navigate(maladie, espece, StatutAnimal.DETENU)
    creation_page.cancel(wait_for=f"**{reverse('sa:evenement-liste')}")

    assert page.url == f"{live_server.url}{reverse('sa:evenement-liste')}"
    assert EvenementAnimal.objects.count() == 0


def test_cancel_creation_after_filling_fields_discards_data(live_server, page: Page):
    input_data = EvenementAnimalFactory.build()
    maladie = MaladieFactory()
    espece = EspeceFactory()

    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.navigate(maladie, espece, input_data.statut_animal)
    creation_page.fill_required_fields(input_data)
    creation_page.cancel(wait_for=f"**{reverse('sa:evenement-liste')}")

    assert page.url == f"{live_server.url}{reverse('sa:evenement-liste')}"
    assert EvenementAnimal.objects.count() == 0


def test_type_lieu_options_depend_on_statut_animal(live_server, page: Page, check_select_options):
    maladie = MaladieFactory()
    espece = EspeceFactory()
    creation_page = EvenementAnimalFormPage(page, live_server.url)

    creation_page.navigate(maladie, espece, StatutAnimal.DETENU)
    check_select_options(page, "id_type_lieu", [label for _, label in TypeLieu.choices_detenu])

    creation_page.navigate(maladie, espece, StatutAnimal.SAUVAGE)
    check_select_options(page, "id_type_lieu", [label for _, label in TypeLieu.choices_sauvage])


def test_can_create_evenement_animal_with_localisation_block(live_server, mocked_authentification_user, page: Page):
    input_data = EvenementAnimalFactory.build()
    maladie = MaladieFactory()
    espece = EspeceFactory()

    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.navigate(maladie, espece, input_data.statut_animal)
    with creation_page.expect_address_from_coordinates():
        creation_page.fill_required_fields(input_data)
    creation_page.force_address(input_data.adresse_lieu_dit)
    creation_page.force_commune()
    creation_page.numero_identifiant.fill(input_data.numero_identifiant)
    creation_page.submit_as_draft()

    evenement = EvenementAnimal.objects.get()
    assert evenement.adresse_lieu_dit == input_data.adresse_lieu_dit
    assert evenement.commune == "Lille"
    assert evenement.code_insee == "59350"
    assert evenement.numero_identifiant == input_data.numero_identifiant
    assert evenement.type_lieu == input_data.type_lieu
    assert evenement.coordinates.y == 50.6311
    assert evenement.coordinates.x == 3.0468


def test_can_create_evenement_animal_with_ban_auto_complete(
    live_server, page: Page, ensure_departements, choice_js_fill_from_element
):
    input_data = EvenementAnimalFactory.build()
    maladie = MaladieFactory()
    espece = EspeceFactory()

    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.navigate(maladie, espece, input_data.statut_animal)
    creation_page.fill_required_fields(input_data)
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

    creation_page.page.route(
        f"{settings.GEOCODE_URL}/search/?q=251%20Rue%20de%20Vaugirard&limit=15",
        handle,
    )
    choice_js_fill_from_element(
        page,
        creation_page.page.get_by_test_id("ban-search"),
        "251 Rue de Vaugirard",
        "251 Rue de Vaugirard 75015 Paris",
    )
    assert call_count["count"] == 1
    creation_page.submit_as_draft()

    evenement = EvenementAnimal.objects.get()
    assert evenement.adresse_lieu_dit == "251 Rue de Vaugirard"
    assert evenement.commune == "Paris"
    assert evenement.code_insee == "75115"


def test_can_create_evenement_animal_with_context_block(live_server, mocked_authentification_user, page: Page):
    input_data = EvenementAnimalFactory.build()
    maladie = MaladieFactory()
    espece = EspeceFactory()

    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.navigate(maladie, espece, input_data.statut_animal)
    creation_page.fill_required_fields(input_data)
    creation_page.fill_context_block(input_data)
    creation_page.submit_as_draft()

    evenement = EvenementAnimal.objects.get()
    assert evenement.context_suspicion == input_data.context_suspicion
    assert evenement.date_first_symptoms == input_data.date_first_symptoms
    assert evenement.description == input_data.description
    assert evenement.human_involved == input_data.human_involved


def test_can_create_evenement_animal_with_detenteur_etablissement_block(live_server, page: Page):
    input_data = EvenementAnimalFactory(statut_animal=StatutAnimal.DETENU)
    maladie = MaladieFactory()
    espece = EspeceFactory()

    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.navigate(maladie, espece, input_data.statut_animal)
    creation_page.fill_required_fields(input_data)
    creation_page.fill_detenteur_etablissement_block(input_data)
    creation_page.submit_as_draft()

    evenement = EvenementAnimal.objects.exclude(id=input_data.pk).get()
    fields = [
        "numero_identifiant_etablissement",
        "raison_sociale_etablissement",
        "departement_etablissement",
        "adresse_lieu_dit_etablissement",
        "code_insee_etablissement",
        "siret_etablissement",
        "pays_etablissement",
    ]
    for field in fields:
        assert getattr(evenement, field) == getattr(input_data, field)
    assert evenement.commune_etablissement == "Lille"


def test_can_create_evenement_animal_with_detenteur_etablissement_sirene_autocomplete(
    live_server, page: Page, ensure_departements
):
    input_data = EvenementAnimalFactory.build(statut_animal=StatutAnimal.DETENU)
    maladie = MaladieFactory()
    espece = EspeceFactory()
    ensure_departements("Paris")

    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.navigate(maladie, espece, input_data.statut_animal)
    creation_page.fill_required_fields(input_data)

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

    creation_page.page.route(f"**{reverse('siret-api', kwargs={'siret': '*'})}**/", handle)
    creation_page.fill_siret_etablissement(
        "DIRECTION GENERALE DE L'ALIMENTATION DIRECTION GENERALE DE L'ALIMENTATION   12007901700030 - 175 RUE DU CHEVALERET - 75013 PARIS",
        search="120 079 017",
    )
    assert call_count["count"] == 1
    expect(creation_page.reprendre_adresse_detenteur_btn).to_be_enabled()
    creation_page.submit_as_draft()

    evenement = EvenementAnimal.objects.get()
    assert evenement.siret_etablissement == siret
    assert evenement.raison_sociale_etablissement == "DIRECTION GENERALE DE L'ALIMENTATION"
    assert evenement.adresse_lieu_dit_etablissement == "175 RUE DU CHEVALERET"
    assert evenement.commune_etablissement == "PARIS"
    assert evenement.code_insee_etablissement == "75013"
    assert evenement.pays_etablissement == "FR"
    assert evenement.departement_etablissement.numero == "75"


def test_can_create_evenement_animal_with_detenteur_particulier_block(live_server, page: Page):
    input_data = EvenementAnimalFactory(particulier=True, statut_animal=StatutAnimal.DETENU)
    maladie = MaladieFactory()
    espece = EspeceFactory()

    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.navigate(maladie, espece, input_data.statut_animal)
    creation_page.fill_required_fields(input_data)
    creation_page.fill_detenteur_particulier_block(input_data)
    creation_page.submit_as_draft()

    evenement = EvenementAnimal.objects.exclude(id=input_data.pk).get()
    fields = [
        "nom_particulier",
        "prenom_particulier",
        "adresse_particulier",
        "departement_particulier",
        "code_insee_particulier",
        "email_particulier",
        "telephone_particulier",
    ]
    for field in fields:
        assert getattr(evenement, field) == getattr(input_data, field)
    assert evenement.commune_particulier == "Lille"


PARCEL_WFS_URL = "https://data.geopf.fr/wfs/ows"
PARCEL_NUMERO = "0067"


def _set_parcelles_checkbox(creation_page, checked):
    creation_page.parcelles_checkbox.set_checked(checked, force=True)


def _parcel_response(properties=None):
    features = []
    if properties is not None:
        features = [
            {
                "type": "Feature",
                "properties": properties,
                "geometry": {
                    "type": "MultiPolygon",
                    "coordinates": [[[[2.35, 48.85], [2.351, 48.85], [2.351, 48.851], [2.35, 48.851], [2.35, 48.85]]]],
                },
            }
        ]
    return {"type": "FeatureCollection", "features": features}


def test_no_confirmation_modal_when_switching_detenteur_type_without_data(live_server, page: Page):
    input_data = EvenementAnimalFactory.build(statut_animal=StatutAnimal.DETENU)
    maladie = MaladieFactory()
    espece = EspeceFactory()

    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.navigate(maladie, espece, input_data.statut_animal)

    creation_page.particulier_label.click()

    expect(creation_page.type_change_modal).not_to_be_visible()
    expect(creation_page.nom_particulier).to_be_visible()
    expect(creation_page.numero_identifiant_etablissement).to_be_hidden()


def test_confirmation_modal_when_switching_from_etablissement_to_particulier_with_data(live_server, page: Page):
    input_data = EvenementAnimalFactory.build(statut_animal=StatutAnimal.DETENU)
    maladie = MaladieFactory()
    espece = EspeceFactory()

    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.navigate(maladie, espece, input_data.statut_animal)
    creation_page.numero_identifiant_etablissement.fill(input_data.numero_identifiant_etablissement)
    creation_page.raison_sociale_etablissement.fill(input_data.raison_sociale_etablissement)

    creation_page.particulier_label.click()

    expect(creation_page.type_change_modal).to_be_visible()
    expect(creation_page.numero_identifiant_etablissement).to_be_visible()


def test_cancelling_detenteur_type_change_keeps_current_type_and_data(live_server, page: Page):
    input_data = EvenementAnimalFactory.build(statut_animal=StatutAnimal.DETENU)
    maladie = MaladieFactory()
    espece = EspeceFactory()

    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.navigate(maladie, espece, input_data.statut_animal)
    creation_page.numero_identifiant_etablissement.fill(input_data.numero_identifiant_etablissement)
    creation_page.raison_sociale_etablissement.fill(input_data.raison_sociale_etablissement)

    creation_page.particulier_label.click()
    creation_page.cancel_type_change()

    expect(creation_page.type_change_modal).not_to_be_visible()
    expect(creation_page.numero_identifiant_etablissement).to_be_visible()
    expect(creation_page.numero_identifiant_etablissement).to_have_value(input_data.numero_identifiant_etablissement)
    expect(creation_page.raison_sociale_etablissement).to_have_value(input_data.raison_sociale_etablissement)


def test_confirming_detenteur_type_change_clears_previous_block_data(live_server, page: Page):
    input_data = EvenementAnimalFactory.build(statut_animal=StatutAnimal.DETENU)
    maladie = MaladieFactory()
    espece = EspeceFactory()

    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.navigate(maladie, espece, input_data.statut_animal)
    creation_page.numero_identifiant_etablissement.fill(input_data.numero_identifiant_etablissement)
    creation_page.raison_sociale_etablissement.fill(input_data.raison_sociale_etablissement)
    creation_page.force_siret_etablissement(input_data.siret_etablissement)
    creation_page.force_address_etablissement(input_data.adresse_lieu_dit_etablissement)
    creation_page.force_commune_etablissement()

    creation_page.particulier_label.click()
    creation_page.confirm_type_change()

    expect(creation_page.type_change_modal).not_to_be_visible()
    expect(creation_page.nom_particulier).to_be_visible()
    expect(creation_page.numero_identifiant_etablissement).to_be_hidden()
    expect(creation_page.numero_identifiant_etablissement).to_have_value("")
    expect(creation_page.raison_sociale_etablissement).to_have_value("")
    selected_item = ".choices__list--single .choices__item"
    expect(creation_page._siret_choicejs.choice_widget.locator(selected_item)).not_to_contain_text(
        input_data.siret_etablissement
    )
    expect(creation_page._address_etablissement_choicejs.choice_widget.locator(selected_item)).not_to_contain_text(
        input_data.adresse_lieu_dit_etablissement
    )
    expect(creation_page.commune_etablissement_choicejs.choice_widget.locator(selected_item)).not_to_contain_text(
        "Lille"
    )


def test_confirmation_modal_when_switching_from_particulier_to_etablissement_with_data(live_server, page: Page):
    input_data = EvenementAnimalFactory.build(particulier=True, statut_animal=StatutAnimal.DETENU)
    maladie = MaladieFactory()
    espece = EspeceFactory()

    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.navigate(maladie, espece, input_data.statut_animal)
    creation_page.particulier_label.click()
    creation_page.nom_particulier.fill(input_data.nom_particulier)
    creation_page.force_address_particulier(input_data.adresse_particulier)
    creation_page.force_commune_particulier()

    creation_page.etablissement_label.click()

    expect(creation_page.type_change_modal).to_be_visible()

    creation_page.confirm_type_change()

    expect(creation_page.type_change_modal).not_to_be_visible()
    expect(creation_page.numero_identifiant_etablissement).to_be_visible()
    expect(creation_page.nom_particulier).to_be_hidden()
    expect(creation_page.nom_particulier).to_have_value("")
    selected_item = ".choices__list--single .choices__item"
    expect(creation_page._address_particulier_choicejs.choice_widget.locator(selected_item)).not_to_contain_text(
        input_data.adresse_particulier
    )
    expect(creation_page._commune_particulier_choicejs.choice_widget.locator(selected_item)).not_to_contain_text(
        "Lille"
    )


def test_parcelles_checkbox_unchecked_by_default(live_server, page: Page):
    maladie = MaladieFactory()
    espece = EspeceFactory()
    input_data = EvenementAnimalFactory.build()

    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.navigate(maladie, espece, input_data.statut_animal)

    expect(creation_page.parcelles_checkbox).to_be_visible()
    expect(creation_page.parcelles_checkbox).not_to_be_checked()


def test_parcelles_checkbox_displays_and_hides_parcel_layer(live_server, page: Page):
    maladie = MaladieFactory()
    espece = EspeceFactory()
    input_data = EvenementAnimalFactory.build()
    call_count = {"count": 0}

    def handle(route):
        route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(_parcel_response({"id_parcel": "1", "code_cultu": "BTH"})),
        )
        call_count["count"] += 1

    page.route(lambda url: url.startswith(PARCEL_WFS_URL), handle)

    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.navigate(maladie, espece, input_data.statut_animal)
    creation_page.fill_coordinates(input_data.coordinates)
    page.wait_for_timeout(600)

    _set_parcelles_checkbox(creation_page, True)
    page.wait_for_timeout(800)

    assert call_count["count"] == 1
    expect(creation_page.parcelles_message).to_be_hidden()

    _set_parcelles_checkbox(creation_page, False)
    page.mouse.wheel(0, -100)
    page.wait_for_timeout(800)

    assert call_count["count"] == 1


def test_parcelles_insufficient_zoom_shows_message(live_server, page: Page):
    maladie = MaladieFactory()
    espece = EspeceFactory()
    input_data = EvenementAnimalFactory.build()
    call_count = {"count": 0}

    def handle(route):
        route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(_parcel_response({"id_parcel": "1", "code_cultu": "BTH"})),
        )
        call_count["count"] += 1

    page.route(lambda url: url.startswith(PARCEL_WFS_URL), handle)

    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.navigate(maladie, espece, input_data.statut_animal)

    _set_parcelles_checkbox(creation_page, True)
    page.wait_for_timeout(800)

    expect(creation_page.parcelles_message).to_be_visible()
    expect(creation_page.parcelles_message).to_have_text("Zoomez pour afficher les parcelles")
    assert call_count["count"] == 0


def test_parcelles_api_failure_shows_message(live_server, page: Page):
    maladie = MaladieFactory()
    espece = EspeceFactory()
    input_data = EvenementAnimalFactory.build()
    page_errors = []
    page.on("pageerror", lambda exc: page_errors.append(exc))

    page.route(lambda url: url.startswith(PARCEL_WFS_URL), lambda route: route.fulfill(status=500, body="error"))

    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.navigate(maladie, espece, input_data.statut_animal)
    creation_page.fill_coordinates(input_data.coordinates)

    _set_parcelles_checkbox(creation_page, True)
    page.wait_for_timeout(800)

    expect(creation_page.parcelles_message).to_be_visible()
    expect(creation_page.parcelles_message).to_have_text("Les parcelles ne sont pas disponibles pour le moment")
    assert page_errors == []


def test_double_click_on_map_fills_numero_identifiant(live_server, page: Page):
    maladie = MaladieFactory()
    espece = EspeceFactory()
    input_data = EvenementAnimalFactory.build()

    page.route(
        lambda url: url.startswith(PARCEL_WFS_URL),
        lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(_parcel_response({"numero": PARCEL_NUMERO}))
        ),
    )

    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.navigate(maladie, espece, input_data.statut_animal)

    expect(creation_page.map_canvas).to_be_visible()
    page.wait_for_timeout(600)
    creation_page.map_canvas.dblclick()
    page.wait_for_timeout(800)

    expect(creation_page.numero_identifiant).to_have_value(PARCEL_NUMERO)


def test_double_click_on_map_without_parcelle_leaves_numero_identifiant_unchanged(live_server, page: Page):
    maladie = MaladieFactory()
    espece = EspeceFactory()
    input_data = EvenementAnimalFactory.build()
    call_count = {"count": 0}

    def handle(route):
        route.fulfill(status=200, content_type="application/json", body=json.dumps(_parcel_response()))
        call_count["count"] += 1

    page.route(lambda url: url.startswith(PARCEL_WFS_URL), handle)

    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.navigate(maladie, espece, input_data.statut_animal)
    creation_page.numero_identifiant.fill("valeur-existante")

    expect(creation_page.map_canvas).to_be_visible()
    page.wait_for_timeout(600)
    creation_page.map_canvas.dblclick()
    page.wait_for_timeout(800)

    assert call_count["count"] == 1
    expect(creation_page.numero_identifiant).to_have_value("valeur-existante")


def test_can_create_evenement_animal_when_maladie_needs_arrete(live_server, page: Page):
    input_data = EvenementAnimalFactory.build(maladie__needs_arrete=True, statut_animal=StatutAnimal.DETENU)
    maladie = MaladieFactory(needs_arrete=True)
    espece = EspeceFactory()

    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.navigate(maladie, espece, input_data.statut_animal)
    creation_page.fill_required_fields(input_data)
    creation_page.date_apms.fill(input_data.date_apms.strftime("%Y-%m-%d"))
    creation_page.date_apdi.fill(input_data.date_apdi.strftime("%Y-%m-%d"))
    creation_page.date_levee.fill(input_data.date_levee.strftime("%Y-%m-%d"))
    creation_page.submit_as_draft()

    evenement = EvenementAnimal.objects.get()
    assert evenement.date_apms == input_data.date_apms
    assert evenement.date_apdi == input_data.date_apdi
    assert evenement.date_levee == input_data.date_levee


@pytest.mark.parametrize(
    "date_apms,date_apdi,date_levee",
    [
        ("2026-03-01", "2026-03-01", "2026-03-01"),
        ("2026-03-01", "", "2026-03-10"),
        ("", "2026-03-01", "2026-03-10"),
        ("", "", ""),
    ],
)
def test_can_create_evenement_animal_with_dates_arretes_in_order(
    live_server, page: Page, date_apms, date_apdi, date_levee
):
    input_data = EvenementAnimalFactory.build(maladie__needs_arrete=True, statut_animal=StatutAnimal.DETENU)
    maladie = MaladieFactory(needs_arrete=True)
    espece = EspeceFactory()

    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.navigate(maladie, espece, input_data.statut_animal)
    creation_page.fill_required_fields(input_data)
    creation_page.date_apms.fill(date_apms)
    creation_page.date_apdi.fill(date_apdi)
    creation_page.date_levee.fill(date_levee)
    creation_page.submit_as_draft()

    evenement = EvenementAnimal.objects.get()
    assert evenement.date_apms == (date.fromisoformat(date_apms) if date_apms else None)
    assert evenement.date_apdi == (date.fromisoformat(date_apdi) if date_apdi else None)
    assert evenement.date_levee == (date.fromisoformat(date_levee) if date_levee else None)


@pytest.mark.parametrize(
    "date_apms,date_apdi,date_levee,field_in_error,error_message",
    [
        ("2026-03-10", "2026-03-01", "", "date_apdi", "La date APDI doit être postérieure ou égale à la date APMS."),
        (
            "2026-03-10",
            "",
            "2026-03-01",
            "date_levee",
            "La date de levée doit être postérieure ou égale à la date APMS.",
        ),
        (
            "",
            "2026-03-10",
            "2026-03-01",
            "date_levee",
            "La date de levée doit être postérieure ou égale à la date APDI.",
        ),
    ],
)
def test_cant_create_evenement_animal_with_dates_arretes_not_in_order(
    live_server, page: Page, date_apms, date_apdi, date_levee, field_in_error, error_message
):
    input_data = EvenementAnimalFactory.build(maladie__needs_arrete=True, statut_animal=StatutAnimal.DETENU)
    maladie = MaladieFactory(needs_arrete=True)
    espece = EspeceFactory()

    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.navigate(maladie, espece, input_data.statut_animal)
    creation_page.fill_required_fields(input_data)
    creation_page.date_apms.fill(date_apms)
    creation_page.date_apdi.fill(date_apdi)
    creation_page.date_levee.fill(date_levee)
    creation_page.submit_as_draft(wait_for=None)

    expect(page.locator(f"#id_{field_in_error}-desc-error")).to_have_text(error_message)
    assert EvenementAnimal.objects.count() == 0


def test_can_create_evenement_animal_when_maladie_needs_dates_desinfection(live_server, page: Page):
    input_data = EvenementAnimalFactory.build(maladie__needs_dates_desinfection=True, statut_animal=StatutAnimal.DETENU)
    maladie = MaladieFactory(name="Needs date desinfection", needs_date_nd=False, needs_dates_desinfection=True)
    espece = EspeceFactory()

    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.navigate(maladie, espece, input_data.statut_animal)
    creation_page.fill_required_fields(input_data)
    creation_page.date_d_zero.fill(input_data.date_d_zero.strftime("%Y-%m-%d"))
    creation_page.date_nd1.fill(input_data.date_nd1.strftime("%Y-%m-%d"))
    creation_page.date_nd2.fill(input_data.date_nd2.strftime("%Y-%m-%d"))
    creation_page.submit_as_draft()

    evenement = EvenementAnimal.objects.get()
    assert evenement.date_d_zero == input_data.date_d_zero
    assert evenement.date_nd1 == input_data.date_nd1
    assert evenement.date_nd2 == input_data.date_nd2


def test_evenement_animal_maladie_needs_dates_desinfection_without_correct_order(live_server, page: Page):
    input_data = EvenementAnimalFactory.build(maladie__needs_dates_desinfection=True, statut_animal=StatutAnimal.DETENU)
    maladie = MaladieFactory(name="Needs date desinfection order", needs_date_nd=False, needs_dates_desinfection=True)
    espece = EspeceFactory()

    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.navigate(maladie, espece, input_data.statut_animal)
    creation_page.fill_required_fields(input_data)
    creation_page.date_d_zero.fill("2026-01-01")
    creation_page.date_nd1.fill("2025-01-01")
    creation_page.submit_as_draft(wait_for=None)

    expect(
        creation_page.page.get_by_text("Les dates D0, ND1 et ND2 doivent respecter l'ordre D0 ≤ ND1 ≤ ND2.", exact=True)
    ).to_have_count(2)
    assert EvenementAnimal.objects.count() == 0


def test_evenement_animal_creation_hide_dates_when_not_needed(live_server, page: Page):
    input_data = EvenementAnimalFactory.build(statut_animal=StatutAnimal.SAUVAGE)
    maladie = TuberculoseFactory()
    espece = EspeceFactory()

    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.navigate(maladie, espece, input_data.statut_animal)
    creation_page.fill_required_fields(input_data)
    expect(creation_page.date_apms).not_to_be_visible()
    expect(creation_page.date_apdi).not_to_be_visible()
    expect(creation_page.date_levee).not_to_be_visible()
    expect(creation_page.date_d_zero).not_to_be_visible()
    expect(creation_page.date_nd1).not_to_be_visible()
    expect(creation_page.date_nd2).not_to_be_visible()
    expect(creation_page.date_nd).not_to_be_visible()


def test_can_create_evenement_animal_when_maladie_needs_date_nd(live_server, page: Page):
    input_data = EvenementAnimalFactory.build(maladie__needs_date_nd=True, statut_animal=StatutAnimal.DETENU)
    maladie = AcarapioseFactory()
    espece = EspeceFactory()

    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.navigate(maladie, espece, input_data.statut_animal)
    creation_page.fill_required_fields(input_data)
    creation_page.date_nd.fill(input_data.date_nd.strftime("%Y-%m-%d"))
    creation_page.submit_as_draft()

    evenement_produit = EvenementAnimal.objects.get()
    assert evenement_produit.date_nd == input_data.date_nd


def _mock_geocode_search(page, *, lat=48.840234, lon=2.304014):
    response = {
        "type": "FeatureCollection",
        "features": [
            {
                "geometry": {"type": "Point", "coordinates": [lon, lat]},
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
    page.route(
        f"{settings.GEOCODE_URL}/search/?*",
        lambda route: route.fulfill(status=200, content_type="application/json", body=json.dumps(response)),
    )


def test_reuse_address_button_is_disabled_when_detenteur_is_empty(live_server, page: Page):
    input_data = EvenementAnimalFactory(statut_animal=StatutAnimal.DETENU)
    maladie = MaladieFactory()
    espece = EspeceFactory()

    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.navigate(maladie, espece, input_data.statut_animal)
    creation_page.fill_required_fields(input_data)

    expect(creation_page.reprendre_adresse_detenteur_btn).to_be_disabled()

    creation_page.force_address_etablissement(input_data.adresse_lieu_dit_etablissement)
    expect(creation_page.reprendre_adresse_detenteur_btn).to_be_enabled()

    creation_page.particulier_label.click()
    creation_page.confirm_type_change()
    expect(creation_page.reprendre_adresse_detenteur_btn).to_be_disabled()

    creation_page.force_address_particulier("12 rue des Lilas")
    expect(creation_page.reprendre_adresse_detenteur_btn).to_be_enabled()


def test_can_reuse_address_from_detenteur_etablissement_block(live_server, page: Page):
    input_data = EvenementAnimalFactory(statut_animal=StatutAnimal.DETENU)
    maladie = MaladieFactory()
    espece = EspeceFactory()

    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.navigate(maladie, espece, input_data.statut_animal)
    creation_page.fill_required_fields(input_data)
    creation_page.fill_detenteur_etablissement_block(input_data)

    _mock_geocode_search(creation_page.page)
    with creation_page.page.expect_response(re.compile(r"/communes\?lat=")):
        creation_page.reprendre_adresse_detenteur_btn.click()
    creation_page.page.wait_for_timeout(300)

    expect(creation_page.adresse_lieu_dit).to_have_value(input_data.adresse_lieu_dit_etablissement)
    expect(creation_page.commune).to_have_value("Lille")
    expect(creation_page.code_insee).to_have_value(input_data.code_insee_etablissement)
    expect(creation_page.coordinates_0).to_have_value("48.840234")
    expect(creation_page.coordinates_1).to_have_value("2.304014")

    creation_page.submit_as_draft()

    evenement = EvenementAnimal.objects.exclude(id=input_data.pk).get()
    assert evenement.adresse_lieu_dit == input_data.adresse_lieu_dit_etablissement
    assert evenement.commune == "Lille"
    assert evenement.code_insee == input_data.code_insee_etablissement


def test_can_reuse_address_from_detenteur_particulier_block(live_server, page: Page):
    input_data = EvenementAnimalFactory(statut_animal=StatutAnimal.DETENU, particulier=True)
    maladie = MaladieFactory()
    espece = EspeceFactory()

    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.navigate(maladie, espece, input_data.statut_animal)
    creation_page.fill_required_fields(input_data)
    creation_page.fill_detenteur_particulier_block(input_data)

    _mock_geocode_search(creation_page.page)
    creation_page.reprendre_adresse_detenteur_btn.click()

    expect(creation_page.adresse_lieu_dit).to_have_value(input_data.adresse_particulier)
    expect(creation_page.commune).to_have_value("Lille")
    expect(creation_page.code_insee).to_have_value(input_data.code_insee_particulier)

    creation_page.submit_as_draft()

    evenement = EvenementAnimal.objects.exclude(id=input_data.pk).get()
    assert evenement.adresse_lieu_dit == input_data.adresse_particulier
    assert evenement.commune == "Lille"
    assert evenement.code_insee == input_data.code_insee_particulier


def test_reuse_address_does_not_auto_sync_on_further_detenteur_changes(live_server, page: Page):
    input_data = EvenementAnimalFactory(statut_animal=StatutAnimal.DETENU)
    maladie = MaladieFactory()
    espece = EspeceFactory()

    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.navigate(maladie, espece, input_data.statut_animal)
    creation_page.fill_required_fields(input_data)
    creation_page.fill_detenteur_etablissement_block(input_data)

    _mock_geocode_search(creation_page.page)
    creation_page.reprendre_adresse_detenteur_btn.click()
    expect(creation_page.adresse_lieu_dit).to_have_value(input_data.adresse_lieu_dit_etablissement)

    creation_page.force_address_etablissement("Nouvelle adresse jamais reprise")

    expect(creation_page.adresse_lieu_dit).to_have_value(input_data.adresse_lieu_dit_etablissement)


def test_can_create_evenement_animal_with_adis_block(
    live_server, choice_js_fill, mocked_authentification_user, mus_contact, page: Page
):
    mocked_authentification_user.agent.structure = mus_contact.structure
    input_data = EvenementAnimalFactory.build()
    maladie = MaladieFactory()
    espece = EspeceFactory()

    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.navigate(maladie, espece, input_data.statut_animal)
    creation_page.fill_required_fields(input_data)
    creation_page.fill_adis_block(input_data, choice_js_fill)
    creation_page.submit_as_draft()

    evenement = EvenementAnimal.objects.get()
    assert evenement.foyer == input_data.foyer
    assert evenement.numero_adis == input_data.numero_adis
    assert evenement.date_notification_adis == input_data.date_notification_adis
    assert evenement.date_cloture_adis == input_data.date_cloture_adis
    assert evenement.effectif_retenu == input_data.effectif_retenu
    assert evenement.origine_infection == input_data.origine_infection
    assert evenement.mesures_controle_labels == input_data.mesures_controle_labels


def test_cant_see_adis_block_if_not_ac(live_server, choice_js_fill, page: Page):
    input_data = EvenementAnimalFactory.build()
    maladie = MaladieFactory()
    espece = EspeceFactory()

    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.navigate(maladie, espece, input_data.statut_animal)
    expect(creation_page.adis_block).not_to_be_visible()


def test_can_create_evenement_animal_with_enquete_block(live_server, choice_js_fill, page: Page):
    other_evenement_1 = EvenementAnimalFactory(etat=EvenementAnimal.Etat.EN_COURS)
    other_evenement_2 = EvenementAnimalFactory(etat=EvenementAnimal.Etat.EN_COURS)

    input_data = EvenementAnimalFactory.build()
    maladie = MaladieFactory()
    espece = EspeceFactory()

    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.navigate(maladie, espece, input_data.statut_animal)
    creation_page.fill_required_fields(input_data)
    creation_page.commentaire.fill(input_data.commentaire)
    full_name = (
        f"Événement animal : {other_evenement_1} / {other_evenement_1.espece.name} · {other_evenement_1.maladie.name}"
    )
    choice_js_fill(creation_page.page, "#enquete .choices", other_evenement_1.numero, full_name)
    full_name = (
        f"Événement animal : {other_evenement_2} / {other_evenement_2.espece.name} · {other_evenement_2.maladie.name}"
    )
    choice_js_fill(creation_page.page, "#enquete .choices", other_evenement_2.numero, full_name)
    creation_page.submit_as_draft()

    evenement = EvenementAnimal.objects.exclude(id__in=[other_evenement_1.id, other_evenement_2.id]).get()
    assert LienLibre.objects.count() == 2

    assert [lien.related_object_1 for lien in LienLibre.objects.all()] == [evenement, evenement]
    expected = sorted([other_evenement_1.numero, other_evenement_2.numero])
    assert sorted([lien.related_object_2.numero for lien in LienLibre.objects.all()]) == expected


def test_create_evenement_number_of_queries_scalies_with_free_links(
    live_server, page, client, django_assert_max_num_queries
):
    EvenementAnimalFactory(etat=EvenementAnimal.Etat.EN_COURS)
    EvenementAnimalFactory(etat=EvenementAnimal.Etat.EN_COURS)

    input_data = EvenementAnimalFactory.build(statut_animal=StatutAnimal.DETENU)
    maladie = MaladieFactory()
    espece = EspeceFactory()

    creation_page = EvenementAnimalFormPage(page, live_server.url)
    # Cache anything if possible
    client.get(creation_page.url(maladie, espece, input_data.statut_animal))

    with django_assert_max_num_queries(32):
        client.get(creation_page.url(maladie, espece, input_data.statut_animal))

    EvenementAnimalFactory(etat=EvenementAnimal.Etat.EN_COURS)
    EvenementAnimalFactory(etat=EvenementAnimal.Etat.EN_COURS)
    EvenementAnimalFactory(etat=EvenementAnimal.Etat.EN_COURS)

    with django_assert_max_num_queries(32):
        client.get(creation_page.url(maladie, espece, input_data.statut_animal))


def _group_option_labels(treeselect, group_name):
    treeselect.open_treeselect()
    _, _, collapse = treeselect._locate_group(group_name)
    return collapse.locator("input").evaluate_all(
        "inputs => inputs.map(input => input.labels?.[0]?.textContent.trim())"
    )


def test_espece_treeselect_is_disabled_and_empty_until_maladie_is_selected(live_server, page: Page):
    list_page = EvenementListPage(page, live_server.url)
    list_page.navigate()
    list_page.open_pre_creation_form()

    espece_widget = list_page.page.locator("#fr-treeselect-id_pre_creation_espece")
    expect(espece_widget).to_have_class(re.compile("fr-treeselect--disabled"))
    expect(espece_widget.locator(".fr-treeselect__button")).to_be_disabled()
    assert espece_widget.locator(".fr-treeselect__element").count() == 0


def test_espece_treeselect_is_cleared_and_disabled_again_when_maladie_is_unselected(live_server, page: Page):
    espece_bovin = EspeceFactory(name="Bovin de test", is_highlighted=True)
    maladie = MaladieFactory(
        name="Maladie de test à effacer",
        especes_concernees=[espece_bovin],
    )

    list_page = EvenementListPage(page, live_server.url)
    list_page.navigate()
    list_page.open_pre_creation_form()

    maladie_group = "Les plus fréquentes" if maladie.is_highlighted else "Autre"
    list_page._maladie_treeselect.check_option(maladie_group, maladie.name_with_acronym)

    espece_widget = list_page.page.locator("#fr-treeselect-id_pre_creation_espece")
    expect(espece_widget).not_to_have_class(re.compile("fr-treeselect--disabled"))
    assert espece_widget.locator(".fr-treeselect__element").count() == 1

    list_page._maladie_treeselect.uncheck_by_tag(maladie.name_with_acronym)

    expect(espece_widget).to_have_class(re.compile("fr-treeselect--disabled"))
    expect(espece_widget.locator(".fr-treeselect__button")).to_be_disabled()
    assert espece_widget.locator(".fr-treeselect__element").count() == 0


def test_espece_treeselect_populates_and_updates_from_maladie_especes_concernees(live_server, page: Page):
    espece_bovin = EspeceFactory(name="Bovin de test", is_highlighted=True)
    espece_porc = EspeceFactory(name="Porc de test", is_highlighted=False)
    maladie_1 = MaladieFactory(
        name="Maladie de test 1 avec espèces concernées",
        especes_concernees=[espece_bovin, espece_porc],
    )
    espece_chien = EspeceFactory(name="Chien de test", is_highlighted=True)
    maladie_2 = MaladieFactory(
        name="Maladie de test 2 avec espèces concernées",
        especes_concernees=[espece_chien],
    )

    list_page = EvenementListPage(page, live_server.url)
    list_page.navigate()
    list_page.open_pre_creation_form()

    maladie_1_group = "Les plus fréquentes" if maladie_1.is_highlighted else "Autre"
    list_page._maladie_treeselect.check_option(maladie_1_group, maladie_1.name_with_acronym)

    espece_widget = list_page.page.locator("#fr-treeselect-id_pre_creation_espece")
    expect(espece_widget).not_to_have_class(re.compile("fr-treeselect--disabled"))
    expect(espece_widget.locator(".fr-treeselect__button")).to_be_enabled()
    assert _group_option_labels(list_page._espece_treeselect, "Les plus fréquentes") == [
        espece_bovin.name,
        espece_porc.name,
    ]
    espece_treeselect = list_page._espece_treeselect
    with espece_treeselect.opened_treeselect():
        espece_treeselect.search(espece_chien.name)
        expect(espece_treeselect.container.get_by_text(espece_chien.name, exact=True)).to_be_visible()
        espece_treeselect.search("")

    # species no longer in frequent (bovin, porc) should move to "Autres""
    maladie_2_group = "Les plus fréquentes" if maladie_2.is_highlighted else "Autre"
    list_page._maladie_treeselect.check_option(maladie_2_group, maladie_2.name_with_acronym)

    assert _group_option_labels(list_page._espece_treeselect, "Les plus fréquentes") == [espece_chien.name]
    with espece_treeselect.opened_treeselect():
        espece_treeselect.search(espece_bovin.name)
        expect(espece_treeselect.container.get_by_text(espece_bovin.name, exact=True)).to_be_visible()
        espece_treeselect.search(espece_porc.name)
        expect(espece_treeselect.container.get_by_text(espece_porc.name, exact=True)).to_be_visible()
        espece_treeselect.search("")
    assert espece_bovin.name not in _group_option_labels(list_page._espece_treeselect, "Les plus fréquentes")


def test_espece_treeselect_autres_group_supports_keyboard_navigation_past_the_virtualized_window(
    live_server, page: Page
):
    maladie = MaladieFactory(name="Maladie de test clavier sans espèce concernée")
    EspeceFactory.create_batch(210)

    list_page = EvenementListPage(page, live_server.url)
    list_page.navigate()
    list_page.open_pre_creation_form()

    maladie_group = "Les plus fréquentes" if maladie.is_highlighted else "Autre"
    list_page._maladie_treeselect.check_option(maladie_group, maladie.name_with_acronym)

    espece_treeselect = list_page._espece_treeselect
    espece_treeselect.open_treeselect()
    expect(espece_treeselect.search_bar).to_be_focused()
    group, button, collapse = espece_treeselect._locate_group("Autres")
    button.click()
    expect(collapse).to_be_visible()
    first_input = group.locator("input").first
    first_input.focus()
    expect(first_input).to_be_focused()
    assert first_input.get_attribute("aria-posinset") == "1"
    setsize = int(first_input.get_attribute("aria-setsize"))
    assert setsize > 200

    # Arrow-key navigation must reach an item that was never part of the initial DOM window to
    # prove it isn't limited to what is actually mounted.
    for _ in range(25):
        page.keyboard.press("ArrowDown")
    assert page.evaluate("document.activeElement.getAttribute('aria-posinset')") == "26"
    assert page.evaluate("document.activeElement.checked") is True

    page.keyboard.press("End")
    assert page.evaluate("document.activeElement.getAttribute('aria-posinset')") == str(setsize)

    page.keyboard.press("Home")
    assert page.evaluate("document.activeElement.getAttribute('aria-posinset')") == "1"

    espece_treeselect.close_treeselect()


def test_espece_treeselect_falls_back_to_default_list_when_maladie_has_no_especes_concernees(live_server, page: Page):
    espece_courante = EspeceFactory(name="Espèce de test courante", is_highlighted=True)
    maladie_sans_especes = MaladieFactory(name="Maladie de test sans espèce concernée")

    list_page = EvenementListPage(page, live_server.url)
    list_page.navigate()
    list_page.open_pre_creation_form()

    maladie_group = "Les plus fréquentes" if maladie_sans_especes.is_highlighted else "Autre"
    list_page._maladie_treeselect.check_option(maladie_group, maladie_sans_especes.name_with_acronym)

    assert espece_courante.name in _group_option_labels(list_page._espece_treeselect, "Les plus fréquentes")
    assert _group_option_labels(list_page._espece_treeselect, "Autres") == []


def test_commune_and_departement_are_saved_from_coordinates(live_server, page: Page):
    DepartementFactory(numero="59", nom="Nord")
    input_data = EvenementAnimalFactory.build()
    maladie = MaladieFactory()
    espece = EspeceFactory()

    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.communes_from_coordinates = [
        {"nom": "Lille", "code": "59350", "departement": {"code": "59", "nom": "Nord"}}
    ]
    creation_page.navigate(maladie, espece, input_data.statut_animal)
    creation_page.fill_required_fields(input_data)
    expect(creation_page.code_insee).to_have_value("59350")
    expect(creation_page.departement).to_have_value("59")
    creation_page.submit_as_draft()

    evenement = EvenementAnimal.objects.get()
    assert evenement.commune == "Lille"
    assert evenement.code_insee == "59350"
    assert evenement.departement.numero == "59"


def test_double_click_on_map_updates_address(live_server, page: Page):
    DepartementFactory(numero="59", nom="Nord")
    input_data = EvenementAnimalFactory.build()
    maladie = MaladieFactory()
    espece = EspeceFactory()

    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.communes_from_coordinates = [
        {"nom": "Lille", "code": "59350", "departement": {"code": "59", "nom": "Nord"}}
    ]
    creation_page.addresses_from_coordinates = [{"properties": {"name": "2 Rue de Paris"}}]
    creation_page.navigate(maladie, espece, input_data.statut_animal)
    creation_page.force_address("Ancienne adresse")

    expect(creation_page.map_canvas).to_be_visible()
    page.wait_for_timeout(600)
    creation_page.map_canvas.dblclick()

    expect(creation_page.adresse_lieu_dit).to_have_value("2 Rue de Paris")
    expect(creation_page.adresse_lieu_dit.locator("option")).to_have_count(1)
    expect(creation_page.code_insee).to_have_value("59350")
    expect(creation_page.departement).to_have_value("59")


def test_typing_coordinates_clears_address_when_none_found(live_server, page: Page):
    DepartementFactory(numero="59", nom="Nord")
    input_data = EvenementAnimalFactory.build()
    maladie = MaladieFactory()
    espece = EspeceFactory()

    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.communes_from_coordinates = [
        {"nom": "Lille", "code": "59350", "departement": {"code": "59", "nom": "Nord"}}
    ]
    creation_page.navigate(maladie, espece, input_data.statut_animal)
    creation_page.force_address("Ancienne adresse")
    creation_page.fill_required_fields(input_data)

    expect(creation_page.adresse_lieu_dit).to_have_value("")
    expect(creation_page.code_insee).to_have_value("59350")
    expect(creation_page.departement).to_have_value("59")
    creation_page.submit_as_draft()

    evenement = EvenementAnimal.objects.get()
    assert evenement.adresse_lieu_dit == ""
    assert evenement.commune == "Lille"


def test_can_create_evenement_animal_with_detenteur_etablissement_commune_autocomplete(
    live_server, page: Page, ensure_departements
):
    input_data = EvenementAnimalFactory.build(statut_animal=StatutAnimal.DETENU)
    maladie = MaladieFactory()
    espece = EspeceFactory()
    ensure_departements("Nord")

    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.navigate(maladie, espece, input_data.statut_animal)
    creation_page.fill_required_fields(input_data)

    call_count = {"count": 0}

    def handle(route):
        data = [
            {
                "codesPostaux": ["59000", "59160"],
                "nom": "Lille",
                "code": "59350",
                "centre": {"type": "Point", "coordinates": [3.0468, 50.6311]},
                "departement": {"code": "59", "nom": "Nord"},
            }
        ]
        route.fulfill(status=200, content_type="application/json", body=json.dumps(data))
        call_count["count"] += 1

    creation_page.page.route(
        "https://geo.api.gouv.fr/communes?nom=Lille&fields=departement,codesPostaux,centre&boost=population&limit=15",
        handle,
    )
    creation_page.commune_etablissement_choicejs.try_select_option("Lille (59160)", search="Lille")
    assert call_count["count"] == 1
    expect(creation_page.code_insee_etablissement).to_have_value("59350")
    expect(creation_page.departement_etablissement).to_have_value("59")
    expect(creation_page.pays_etablissement).to_have_value("FR")
    creation_page.submit_as_draft()

    evenement = EvenementAnimal.objects.get()
    assert evenement.commune_etablissement == "Lille"
    assert evenement.code_insee_etablissement == "59350"
    assert evenement.departement_etablissement.numero == "59"
    assert evenement.pays_etablissement.code == "FR"
