import json
from unittest import mock

from django.http import JsonResponse
from django.urls import reverse
from playwright.sync_api import Page, expect

from core.constants import AC_STRUCTURE
from core.models import Contact, Departement, LienLibre
from ssa.factories import EvenementProduitFactory
from ssa.models import EvenementProduit
from ssa.views import FindNumeroAgrementView
from tiac.factories import EvenementSimpleFactory, InvestigationTiacFactory

from ..constants import EvenementFollowUp, ModaliteDeclarationEvenement
from ..models import Etablissement, EvenementSimple
from .pages import EvenementSimpleFormPage

FIELD_TO_EXCLUDE_ETABLISSEMENT = [
    "_prefetched_objects_cache",
    "_state",
    "id",
    "code_insee",
    "evenement_simple_id",
    "siret",
]


def test_can_create_evenement_simple_with_required_fields_only(live_server, mocked_authentification_user, page: Page):
    input_data = EvenementSimpleFactory.build()
    creation_page = EvenementSimpleFormPage(page, live_server.url)
    creation_page.navigate()
    creation_page.fill_required_fields(input_data)
    creation_page.submit_as_draft()

    evenement = EvenementSimple.objects.get()
    assert evenement.createur == mocked_authentification_user.agent.structure
    assert evenement.follow_up == input_data.follow_up
    assert evenement.contenu == input_data.contenu
    assert evenement.numero is not None
    assert evenement.is_draft is True

    expect(creation_page.page.get_by_text("L’évènement a été créé avec succès.")).to_be_visible()
    expect(creation_page.page.locator(".detail-content").get_by_text(input_data.contenu)).to_be_visible()
    expect(
        creation_page.page.locator(".detail-content").get_by_text(input_data.get_follow_up_display())
    ).to_be_visible()


def test_can_create_evenement_simple_with_all_fields(
    live_server, mocked_authentification_user, page: Page, assert_models_are_equal, choice_js_fill
):
    input_data = EvenementSimpleFactory.build()
    other_evenement = EvenementSimpleFactory(etat=EvenementSimple.Etat.EN_COURS)
    evenement_produit = EvenementProduitFactory(etat=EvenementProduit.Etat.EN_COURS)
    investigation_tiac = InvestigationTiacFactory(etat=EvenementProduit.Etat.EN_COURS)

    creation_page = EvenementSimpleFormPage(page, live_server.url)
    creation_page.navigate()
    creation_page.fill_required_fields(input_data)
    creation_page.evenement_origin.select_option(input_data.evenement_origin)
    creation_page.date_reception.fill(input_data.date_reception.strftime("%Y-%m-%d"))
    creation_page.set_modalites_declaration(input_data.modalites_declaration)
    creation_page.set_notify_ars(input_data.notify_ars)
    creation_page.nb_sick_persons.fill(str(input_data.nb_sick_persons))
    creation_page.add_free_link(other_evenement.numero, choice_js_fill)
    creation_page.add_free_link(evenement_produit.numero, choice_js_fill, link_label="Événement produit : ")
    creation_page.add_free_link(investigation_tiac.numero, choice_js_fill, link_label="Investigation de tiac : ")
    creation_page.submit_as_draft()

    evenement = EvenementSimple.objects.last()
    assert_models_are_equal(
        input_data,
        evenement,
        to_exclude=[
            "id",
            "_state",
            "numero_annee",
            "numero_evenement",
            "date_creation",
            "date_publication",
            "last_updated",
            "numero_rasff",
        ],
    )
    assert LienLibre.objects.count() == 3


def test_add_contacts_on_creation(live_server, mocked_authentification_user, page: Page):
    input_data = EvenementSimpleFactory.build()
    creation_page = EvenementSimpleFormPage(page, live_server.url)
    creation_page.navigate()
    creation_page.fill_required_fields(input_data)
    creation_page.submit_as_draft()

    evenement = EvenementSimple.objects.get()
    assert evenement.contacts.count() == 2

    user_contact_agent = Contact.objects.get(agent=mocked_authentification_user.agent)
    assert user_contact_agent in evenement.contacts.all()

    user_contact_structure = Contact.objects.get(structure=mocked_authentification_user.agent.structure)
    assert user_contact_structure in evenement.contacts.all()


def test_can_publish_evenement_simple(live_server, mocked_authentification_user, page: Page):
    input_data = EvenementSimpleFactory.build()
    creation_page = EvenementSimpleFormPage(page, live_server.url)
    creation_page.navigate()
    creation_page.fill_required_fields(input_data)
    creation_page.publish()

    evenement_simple = EvenementSimple.objects.get()
    assert evenement_simple.createur == mocked_authentification_user.agent.structure
    assert evenement_simple.contenu == input_data.contenu
    assert evenement_simple.numero is not None
    assert evenement_simple.is_draft is False
    assert evenement_simple.date_publication is not None


def test_can_create_etablissement_with_sirene_autocomplete(
    live_server, page: Page, ensure_departements, choice_js_fill_from_element, settings
):
    settings.SIRENE_CONSUMER_KEY = "FOO"
    settings.SIRENE_CONSUMER_SECRET = "BAR"
    ensure_departements("Paris")
    evenement = EvenementSimpleFactory.build()
    call_count = {"count": 0, "count_commune": 0}

    def handle_insee_siret(route):
        data = {
            "etablissements": [
                {
                    "siret": "12007901700030",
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
                        "codeCommuneEtablissement": "75115",
                    },
                }
            ]
        }
        route.fulfill(status=200, content_type="application/json", body=json.dumps(data))
        call_count["count"] += 1

    page.route(f"**{reverse('siret-api', kwargs={'siret': '*'})}**/", handle_insee_siret)

    def handle_insee_commune(route):
        data = {"nom": "Paris 15e Arrondissement", "code": "75115", "departement": {"code": "75", "nom": "Paris"}}
        route.fulfill(status=200, content_type="application/json", body=json.dumps(data))
        call_count["count_commune"] += 1

    page.route("https://geo.api.gouv.fr/communes/75115?fields=departement", handle_insee_commune)

    creation_page = EvenementSimpleFormPage(page, live_server.url)

    mocked_view = mock.Mock()
    mocked_view.side_effect = lambda request: JsonResponse({"numero_agrement": "03.223.432"})

    with mock.patch.object(FindNumeroAgrementView, "get", new=mocked_view):
        creation_page.navigate()

        creation_page.fill_required_fields(evenement)

        creation_page.open_etablissement_modal()
        expected_value = "DIRECTION GENERALE DE L'ALIMENTATION DIRECTION GENERALE DE L'ALIMENTATION   12007901700030 - 175 RUE DU CHEVALERET - 75013 PARIS"
        with (
            creation_page.page.expect_response(lambda r: "/ssa/api/find-numero-agrement/" in r.url),
            creation_page.page.expect_response(lambda r: r.url.startswith("https://geo.api.gouv.fr/communes/")),
        ):
            creation_page.add_etablissement_siren("120 079 017", expected_value, choice_js_fill_from_element)
        mocked_view.assert_called_once()
        assert call_count["count"] == 1
        assert call_count["count_commune"] == 1
        assert mocked_view.call_args[0][0].get_full_path() == "/ssa/api/find-numero-agrement/?siret=12007901700030"
        creation_page.close_etablissement_modal()
        creation_page.submit_as_draft()

    etablissement = Etablissement.objects.get()
    assert etablissement.adresse_lieu_dit == "175 RUE DU CHEVALERET"
    assert etablissement.commune == "PARIS"
    assert etablissement.code_insee == "75115"
    assert etablissement.code_postal == "75013"
    assert etablissement.pays.name == "France"
    assert etablissement.numero_agrement == "03.223.432"
    assert etablissement.siret == "12007901700030"
    assert etablissement.departement == Departement.objects.get(nom="Paris")


def test_ars_notified_is_checked_when_origin_is_ars(live_server, mocked_authentification_user, page: Page):
    input_data = EvenementSimpleFactory.build()
    creation_page = EvenementSimpleFormPage(page, live_server.url)
    creation_page.navigate()
    creation_page.fill_required_fields(input_data)
    expect(creation_page.page.locator("#radio-id_notify_ars :checked")).to_have_value("False")
    creation_page.evenement_origin.select_option("ARS")
    expect(creation_page.page.locator("#radio-id_notify_ars :checked")).to_have_value("True")
    expect(creation_page.page.locator("#radio-id_modalites_declaration :checked")).to_have_value("autre")

    creation_page.fill_required_fields(input_data)
    creation_page.publish()

    evenement_simple = EvenementSimple.objects.get()
    assert evenement_simple.notify_ars is True
    assert evenement_simple.modalites_declaration == ModaliteDeclarationEvenement.OTHER


def test_evenement_simple_follow_up_evement_produit_notice(live_server, mocked_authentification_user, page: Page):
    input_data = EvenementSimpleFactory.build()
    creation_page = EvenementSimpleFormPage(page, live_server.url)
    creation_page.navigate()
    creation_page.fill_required_fields(input_data)
    creation_page.set_follow_up(EvenementFollowUp.PASSE_EVENEMENT_PRODUIT)
    expect(
        creation_page.page.get_by_text(
            'Publiez la fiche, puis créez un nouvel évènement dans "Produit & cas" et mettez les deux fiches en lien.',
            exact=True,
        )
    ).to_be_visible()
    creation_page.submit_as_draft()

    evenement = EvenementSimple.objects.get()
    assert evenement.follow_up == EvenementFollowUp.PASSE_EVENEMENT_PRODUIT

    expect(creation_page.page.get_by_text("L’évènement a été créé avec succès.")).to_be_visible()
    expect(
        creation_page.page.get_by_text(
            'Publiez la fiche, puis créez un nouvel évènement dans "Produit & cas" et mettez les deux fiches en lien.',
            exact=True,
        )
    ).to_have_count(2)


def test_evenement_simple_nb_sick_persons_shows_notice(live_server, mocked_authentification_user, page: Page):
    input_data = EvenementSimpleFactory.build()
    creation_page = EvenementSimpleFormPage(page, live_server.url)
    creation_page.navigate()
    creation_page.fill_required_fields(input_data)
    creation_page.nb_sick_persons.fill("11")
    expect(
        creation_page.page.get_by_text(
            "Le nombre de malade parait important pour un enregistrement simple.",
        )
    ).to_be_visible()
    creation_page.submit_as_draft()
    evenement = EvenementSimple.objects.get()
    assert evenement.nb_sick_persons == 11


def test_ac_can_fill_rasff_number(live_server, mocked_authentification_user, page: Page):
    structure = mocked_authentification_user.agent.structure
    structure.niveau1 = AC_STRUCTURE
    structure.save()
    input_data = EvenementSimpleFactory.build()
    creation_page = EvenementSimpleFormPage(page, live_server.url)
    creation_page.navigate()
    creation_page.fill_required_fields(input_data)
    creation_page.numero_rasff.fill("2024.2222")
    creation_page.submit_as_draft()

    evenement = EvenementSimple.objects.get()
    assert evenement.numero_rasff == "2024.2222"


def test_non_ac_cant_fill_rasff_number(live_server, mocked_authentification_user, page: Page):
    creation_page = EvenementSimpleFormPage(page, live_server.url)
    creation_page.navigate()
    expect(creation_page.numero_rasff).not_to_be_visible()
