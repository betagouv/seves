from django.utils.formats import localize
from playwright.sync_api import Page, expect

from core.mixins import WithEtatMixin
from core.models import AuditLog, LienLibre
from core.tests.generic_tests.bloc_commun import (
    generic_test_bloc_commun_nb_items,
    generic_test_can_preview_image_from_bloc_commun,
)
from tiac.factories import EtablissementFactory, EvenementSimpleFactory
from tiac.models import Etablissement, EvenementSimple
from tiac.tests.pages import EvenementSimpleDetailsPage


def test_evenement_simple_detail_page_content(live_server, page: Page):
    evenement: EvenementSimple = EvenementSimpleFactory()

    other_evenement = EvenementSimpleFactory()
    LienLibre.objects.create(related_object_1=evenement, related_object_2=other_evenement)

    details_page = EvenementSimpleDetailsPage(page, live_server.url)
    details_page.navigate(evenement)

    assert details_page.title.text_content() == f"Événement {evenement.numero}"
    assert "Dernière mise à jour" in details_page.last_modification.text_content()

    expect(details_page.context_block.get_by_text(str(evenement.createur), exact=True)).to_be_visible()
    expect(
        details_page.context_block.get_by_text(evenement.date_creation.strftime("%d/%m/%Y"), exact=True)
    ).to_be_visible()
    expect(
        details_page.context_block.get_by_text(evenement.date_publication.strftime("%d/%m/%Y"), exact=True)
    ).to_be_visible()
    expect(
        details_page.context_block.get_by_text(evenement.date_reception.strftime("%d/%m/%Y"), exact=True)
    ).to_be_visible()
    expect(details_page.origin.get_by_text(evenement.get_evenement_origin_display(), exact=True)).to_be_visible()
    expect(details_page.modalite.get_by_text(evenement.get_modalites_declaration_display(), exact=True)).to_be_visible()
    expect(details_page.modalite.get_by_text(evenement.numero_rasff, exact=True)).to_be_visible()
    expect(details_page.context_block.get_by_text(evenement.contenu, exact=True)).to_be_visible()
    expect(details_page.context_block.get_by_text("Oui" if evenement.notify_ars else "Non", exact=True)).to_be_visible()
    expect(details_page.context_block.get_by_text(str(evenement.nb_sick_persons), exact=True)).to_be_visible()
    expect(details_page.context_block.get_by_text("Enregistrement simple", exact=True)).to_be_visible()
    expect(details_page.context_block.get_by_text(evenement.get_follow_up_display(), exact=True)).to_be_visible()

    expect(details_page.links_block.get_by_text(other_evenement.numero, exact=True)).to_be_visible()
    assert AuditLog.objects.count() == 1


def test_evenement_simple_detail_page_content_etablissement(
    live_server, page: Page, assert_etablissement_card_is_correct
):
    evenement = EvenementSimpleFactory()
    etablissement: Etablissement = EtablissementFactory(evenement_simple=evenement, inspection=True)

    details_page = EvenementSimpleDetailsPage(page, live_server.url)
    details_page.navigate(evenement)

    etablissement_card = details_page.etablissement_card()
    assert_etablissement_card_is_correct(etablissement_card, etablissement)

    details_page.etablissement_open_modal()
    expect(details_page.etablissement_modal.get_by_text(etablissement.raison_sociale, exact=True)).to_be_visible()
    expect(details_page.etablissement_modal.get_by_text(etablissement.type_etablissement, exact=True)).to_be_visible()
    expect(details_page.etablissement_modal.get_by_text(etablissement.siret, exact=True)).to_be_visible()
    expect(details_page.etablissement_modal.get_by_text(etablissement.numero_agrement, exact=True)).to_be_visible()
    expect(details_page.etablissement_modal.get_by_text(etablissement.autre_identifiant, exact=True)).to_be_visible()
    expect(details_page.etablissement_modal.get_by_text(etablissement.enseigne_usuelle, exact=True)).to_be_visible()
    expect(details_page.etablissement_modal.get_by_text(etablissement.adresse_lieu_dit, exact=True)).to_be_visible()
    expect(details_page.etablissement_modal.get_by_text(etablissement.commune, exact=True)).to_be_visible()
    expect(details_page.etablissement_modal.get_by_text(str(etablissement.departement), exact=True)).to_be_visible()
    expect(details_page.etablissement_modal.get_by_text(etablissement.numero_resytal, exact=True)).to_be_visible()
    expect(
        details_page.etablissement_modal.get_by_text(localize(etablissement.date_inspection), exact=True)
    ).to_be_visible()
    expect(details_page.etablissement_modal.get_by_text(etablissement.evaluation, exact=True)).to_be_visible()
    expect(details_page.etablissement_modal.get_by_text(etablissement.commentaire, exact=True)).to_be_visible()


def test_bloc_commun_nb_items(live_server, page: Page):
    evenement = EvenementSimpleFactory(etat=WithEtatMixin.Etat.EN_COURS)
    other_object = EvenementSimpleFactory(etat=WithEtatMixin.Etat.EN_COURS)

    generic_test_bloc_commun_nb_items(live_server, page, evenement, other_object)


def test_can_preview_image_from_bloc_commun(live_server, page: Page):
    evenement = EvenementSimpleFactory(etat=WithEtatMixin.Etat.EN_COURS)

    generic_test_can_preview_image_from_bloc_commun(live_server, page, evenement)


def test_evenement_simple_detail_page_synthese_content(live_server, page: Page):
    evenement = EvenementSimpleFactory(etat=WithEtatMixin.Etat.EN_COURS)
    EtablissementFactory.create_batch(2, evenement_simple=evenement)

    details_page = EvenementSimpleDetailsPage(page, live_server.url)
    details_page.navigate(evenement)
    details_page.open_synthese()

    expect(details_page.synthese_block.get_by_text(str(evenement.createur), exact=True)).to_be_visible()
    expect(
        details_page.synthese_block.get_by_text(evenement.date_reception.strftime("%d/%m/%Y"), exact=True)
    ).to_be_visible()

    for etablissement in evenement.etablissements.all():
        expect(details_page.synthese_block).to_contain_text(etablissement.commune_and_cp)


def test_evenement_simple_detail_page_long_contenu_can_be_expanded(live_server, page: Page):
    evenement = EvenementSimpleFactory(contenu="Début du signalement. " + "Lorem ipsum dolor sit amet. " * 30 + "Fin")

    details_page = EvenementSimpleDetailsPage(page, live_server.url)
    details_page.navigate(evenement)
    end_of_contenu = details_page.context_block.get_by_text("amet. Fin")

    expect(details_page.context_block.get_by_text("Début du signalement.")).to_be_visible()
    expect(end_of_contenu).not_to_be_visible()

    details_page.context_block.get_by_role("button", name="Lire la suite de Contenu du signalement").click()
    expect(end_of_contenu).to_be_visible()

    details_page.context_block.get_by_role("button", name="Réduire Contenu du signalement").click()
    expect(end_of_contenu).not_to_be_visible()
