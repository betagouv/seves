import random

from django.contrib.contenttypes.models import ContentType
from django.urls import reverse
from playwright.sync_api import Page, expect
import pytest

from core.factories import ContactAgentFactory
from core.models import Structure
from ssa.constants import CategorieDanger
from tiac.factories import InvestigationTiacFactory
from tiac.models import AlimentSuspect, InvestigationTiac, RepasSuspect

from ..constants import DANGERS_COURANTS, DangersSyndromiques, SuspicionConclusion
from .pages import InvestigationTiacDetailsPage

test_data = [
    pytest.param(
        SuspicionConclusion.CONFIRMED.value,
        random.sample(CategorieDanger.values, k=1),
        id=f"{SuspicionConclusion.CONFIRMED}-single",
    ),
    pytest.param(
        SuspicionConclusion.CONFIRMED.value,
        random.sample(CategorieDanger.values, k=2),
        id=f"{SuspicionConclusion.CONFIRMED}-multiple",
    ),
    pytest.param(
        SuspicionConclusion.CONFIRMED.value,
        random.sample(DANGERS_COURANTS, k=1),
        id=f"{SuspicionConclusion.CONFIRMED}-common-choices",
    ),
    pytest.param(
        SuspicionConclusion.SUSPECTED.value,
        random.sample(DangersSyndromiques.values, k=1),
        id=f"{SuspicionConclusion.SUSPECTED}-single",
    ),
    pytest.param(
        SuspicionConclusion.SUSPECTED.value,
        random.sample(DangersSyndromiques.values, k=2),
        id=f"{SuspicionConclusion.SUSPECTED}-multiple",
    ),
    *[(item.value, []) for item in SuspicionConclusion.no_clue],
]


@pytest.mark.parametrize("suspicion_conclusion,selected_hazard", test_data)
def test_can_add_conclusion_to_investigation_tiac(
    live_server,
    page: Page,
    suspicion_conclusion,
    selected_hazard,
):
    evenement = InvestigationTiacFactory(
        etat=InvestigationTiac.Etat.EN_COURS,
        no_conclusion=True,
        with_repas=1,
        with_aliment_suspect=1,
        agents_confirmes_ars=[],
    )
    detail_page = InvestigationTiacDetailsPage(page, live_server.url)
    detail_page.navigate(evenement)

    input_data = {
        "conclusion_comment": "Mon commentaire",
        "suspicion_conclusion": suspicion_conclusion,
        "selected_hazard": selected_hazard,
        "conclusion_repas": evenement.repas.get().pk,
        "conclusion_aliment": evenement.aliments.get().pk,
    }

    detail_page.fill_conclusion(input_data)
    expect(detail_page.page.get_by_text("L’évènement a été mis à jour avec succès.", exact=True)).to_be_visible()
    expect(detail_page.page.get_by_text("Conclu", exact=True)).to_be_visible()

    investigation = InvestigationTiac.objects.get()
    assert investigation.get_etat_display() == "Conclu"
    assert investigation.conclusion_comment == "Mon commentaire"
    assert investigation.suspicion_conclusion == suspicion_conclusion
    assert sorted(investigation.selected_hazard) == sorted(selected_hazard)
    if suspicion_conclusion != SuspicionConclusion.DISCARDED:
        assert investigation.conclusion_repas == evenement.repas.get()
        assert investigation.conclusion_aliment == evenement.aliments.get()


def test_can_add_conclusion_button_is_hidden_for_other_states(live_server, page: Page):
    evenement = InvestigationTiacFactory(
        etat=InvestigationTiac.Etat.BROUILLON,
        no_conclusion=True,
        with_repas=1,
        with_aliment_suspect=1,
    )
    detail_page = InvestigationTiacDetailsPage(page, live_server.url)
    detail_page.navigate(evenement)
    expect(detail_page.add_conclusion_button).not_to_be_visible()

    evenement = InvestigationTiacFactory(
        etat=InvestigationTiac.Etat.CLOTURE,
        no_conclusion=True,
        with_repas=1,
        with_aliment_suspect=1,
    )
    detail_page = InvestigationTiacDetailsPage(page, live_server.url)
    detail_page.navigate(evenement)
    expect(detail_page.add_conclusion_button).not_to_be_visible()


def test_can_edit_existing_conclusion(live_server, page: Page):
    evenement = InvestigationTiacFactory(
        etat=InvestigationTiac.Etat.CONCLU, suspicion_conclusion=SuspicionConclusion.UNKNOWN
    )
    detail_page = InvestigationTiacDetailsPage(page, live_server.url)
    detail_page.navigate(evenement)
    detail_page.edit_conclusion_button.click()

    detail_page.page.locator("#id_conclusion_comment").fill("New comment")
    detail_page.page.locator(".fr-modal__body").locator("visible=true").get_by_role(
        "button", name="Enregistrer"
    ).click()
    expect(detail_page.page.get_by_text("L’évènement a été mis à jour avec succès.", exact=True)).to_be_visible()
    investigation = InvestigationTiac.objects.get()
    assert investigation.conclusion_comment == "New comment"


def test_edit_investigation_tiac_with_conclusion_notification(live_server, page: Page, mailoutbox):
    investigation = InvestigationTiacFactory(
        etat=InvestigationTiac.Etat.CONCLU, suspicion_conclusion=None, with_repas=1
    )
    contact_1, contact_2, contact_3 = ContactAgentFactory.create_batch(3, with_active_agent=True)
    investigation.contacts.add(contact_1, contact_2, contact_3)
    creation_page = InvestigationTiacDetailsPage(page, live_server.url)
    creation_page.navigate(investigation)

    input_data = {
        "conclusion_comment": "Commentaire",
        "suspicion_conclusion": SuspicionConclusion.CONFIRMED,
        "selected_hazard": [CategorieDanger.ALLERGENE_LAIT],
    }
    creation_page.fill_conclusion(input_data)

    expect(creation_page.page.get_by_text("L’évènement a été mis à jour avec succès.", exact=True)).to_be_visible()
    investigation = InvestigationTiac.objects.get()
    assert investigation.suspicion_conclusion == SuspicionConclusion.CONFIRMED

    assert len(mailoutbox) == 1
    mail = mailoutbox[0]
    assert set(mail.to) == {contact_1.email, contact_2.email, contact_3.email}
    assert "Conclusion suspicion TIAC" in mail.subject
    assert "TIAC à agent confirmé" in mail.body


def test_edit_investigation_show_previous_danger_value(live_server, page: Page):
    evenement = InvestigationTiacFactory(
        etat=InvestigationTiac.Etat.CONCLU,
        suspicion_conclusion=SuspicionConclusion.CONFIRMED,
        selected_hazard=[CategorieDanger.ALLERGENE_LAIT],
    )
    detail_page = InvestigationTiacDetailsPage(page, live_server.url)
    detail_page.navigate(evenement)
    detail_page.edit_conclusion_button.click()
    expect(
        detail_page.current_modal.get_by_role("button", name="Allergène - composition ou étiquetage > Allergène - Lait")
    ).to_be_visible()


def test_edit_investigation_show_previous_danger_values(live_server, page: Page):
    evenement = InvestigationTiacFactory(
        etat=InvestigationTiac.Etat.CONCLU,
        suspicion_conclusion=SuspicionConclusion.CONFIRMED,
        selected_hazard=[
            CategorieDanger.ALLERGENE_LAIT,
            CategorieDanger.ALLERGENE_SESAME,
            CategorieDanger.ALLERGENE_SOJA,
        ],
    )
    detail_page = InvestigationTiacDetailsPage(page, live_server.url)
    detail_page.navigate(evenement)
    detail_page.edit_conclusion_button.click()
    expect(detail_page.current_modal.get_by_text("3 éléments")).to_be_visible()


def test_conclusion_investigation_tiac_conditional_ui(
    live_server,
    page: Page,
):
    evenement = InvestigationTiacFactory(
        etat=InvestigationTiac.Etat.EN_COURS,
        no_conclusion=True,
        with_repas=1,
        with_aliment_suspect=1,
    )
    detail_page = InvestigationTiacDetailsPage(page, live_server.url)
    detail_page.navigate(evenement)

    detail_page.add_conclusion_button.click()

    for conclusion in (SuspicionConclusion.CONFIRMED, SuspicionConclusion.UNKNOWN, SuspicionConclusion.SUSPECTED):
        detail_page.suspicion_conclusion_field.select_option(conclusion)
        expect(detail_page.repas_field).to_be_enabled()
        expect(detail_page.aliment_field).to_be_enabled()

    detail_page.suspicion_conclusion_field.select_option(SuspicionConclusion.DISCARDED)
    expect(detail_page.repas_field).to_be_disabled()
    expect(detail_page.aliment_field).to_be_disabled()


def test_conclusion_form_is_initialized_when_agent_pathogene_is_set(live_server, page: Page):
    evenement = InvestigationTiacFactory(
        etat=InvestigationTiac.Etat.EN_COURS,
        no_conclusion=True,
        agents_confirmes_ars=[CategorieDanger.ALLERGENE_ARACHIDE, CategorieDanger.ALLERGENE_CELERI],
        with_repas=1,
    )
    detail_page = InvestigationTiacDetailsPage(page, live_server.url)
    detail_page.navigate(evenement)
    detail_page.add_conclusion_button.click()
    detail_page.save_conclusion()

    expect(detail_page.page.get_by_text("L’évènement a été mis à jour avec succès.", exact=True)).to_be_visible()
    investigation = InvestigationTiac.objects.get()
    assert investigation.suspicion_conclusion == SuspicionConclusion.CONFIRMED
    assert sorted(investigation.selected_hazard) == sorted(
        [CategorieDanger.ALLERGENE_ARACHIDE, CategorieDanger.ALLERGENE_CELERI]
    )
    assert investigation.conclusion_repas == RepasSuspect.objects.get()


def test_can_conclusion_form_shows_notice_when_user_try_to_force_choice(live_server, page: Page):
    evenement = InvestigationTiacFactory(
        etat=InvestigationTiac.Etat.EN_COURS,
        no_conclusion=True,
        agents_confirmes_ars=[CategorieDanger.ALLERGENE_ARACHIDE, CategorieDanger.ALLERGENE_CELERI],
    )
    detail_page = InvestigationTiacDetailsPage(page, live_server.url)
    detail_page.navigate(evenement)
    detail_page.add_conclusion_button.click()
    detail_page.suspicion_conclusion_field.select_option(SuspicionConclusion.SUSPECTED)
    expect(
        detail_page.page.get_by_text("Êtes vous sûr qu'il ne s'agit pas d'une tiac à agent confirmé ?")
    ).to_be_visible()


def test_conclusion_form_is_initialized_when_dangers_detectes_is_set(live_server, page: Page):
    evenement = InvestigationTiacFactory(
        etat=InvestigationTiac.Etat.EN_COURS,
        no_conclusion=True,
        with_analyse_alimentaires=2,
        agents_confirmes_ars=[],
        with_repas=1,
    )
    analyse = evenement.analyses_alimentaires.first()
    analyse.categorie_danger = [CategorieDanger.ALLERGENE_ARACHIDE]
    analyse.save()
    analyse = evenement.analyses_alimentaires.last()
    analyse.categorie_danger = [CategorieDanger.ALLERGENE_CELERI]
    analyse.save()
    detail_page = InvestigationTiacDetailsPage(page, live_server.url)
    detail_page.navigate(evenement)
    detail_page.add_conclusion_button.click()
    detail_page.save_conclusion()

    expect(detail_page.page.get_by_text("L’évènement a été mis à jour avec succès.", exact=True)).to_be_visible()
    investigation = InvestigationTiac.objects.get()
    assert investigation.suspicion_conclusion == SuspicionConclusion.CONFIRMED
    assert sorted(investigation.selected_hazard) == sorted(
        [CategorieDanger.ALLERGENE_ARACHIDE, CategorieDanger.ALLERGENE_CELERI]
    )
    assert investigation.conclusion_repas == RepasSuspect.objects.get()


def test_conclusion_form_is_initialized_when_both_dangers_detectes_and_agents_confirmes_are_set(
    live_server, page: Page
):
    evenement = InvestigationTiacFactory(
        etat=InvestigationTiac.Etat.EN_COURS,
        no_conclusion=True,
        with_analyse_alimentaires=1,
        agents_confirmes_ars=[CategorieDanger.ALLERGENE_CELERI],
        with_repas=1,
    )
    analyse = evenement.analyses_alimentaires.first()
    analyse.categorie_danger = [CategorieDanger.ALLERGENE_ARACHIDE]
    analyse.save()
    detail_page = InvestigationTiacDetailsPage(page, live_server.url)
    detail_page.navigate(evenement)
    detail_page.add_conclusion_button.click()
    detail_page.save_conclusion()

    expect(detail_page.page.get_by_text("L’évènement a été mis à jour avec succès.", exact=True)).to_be_visible()
    investigation = InvestigationTiac.objects.get()
    assert investigation.suspicion_conclusion == SuspicionConclusion.CONFIRMED
    assert sorted(investigation.selected_hazard) == sorted(
        [CategorieDanger.ALLERGENE_ARACHIDE, CategorieDanger.ALLERGENE_CELERI]
    )
    assert investigation.conclusion_repas == RepasSuspect.objects.get()


def test_conclusion_form_is_initialized_when_dangers_syndromiques_are_set(live_server, page: Page):
    evenement = InvestigationTiacFactory(
        etat=InvestigationTiac.Etat.EN_COURS,
        no_conclusion=True,
        agents_confirmes_ars=[],
        danger_syndromiques_suspectes=[
            DangersSyndromiques.INTOXINATION_BACILLUS,
            DangersSyndromiques.TOXI_INFECTION_BACILLUS,
        ],
        with_repas=1,
    )
    detail_page = InvestigationTiacDetailsPage(page, live_server.url)
    detail_page.navigate(evenement)
    detail_page.add_conclusion_button.click()
    detail_page.save_conclusion()

    expect(detail_page.page.get_by_text("L’évènement a été mis à jour avec succès.", exact=True)).to_be_visible()
    investigation = InvestigationTiac.objects.get()
    assert investigation.suspicion_conclusion == SuspicionConclusion.SUSPECTED
    assert sorted(investigation.selected_hazard) == sorted(
        [DangersSyndromiques.INTOXINATION_BACILLUS, DangersSyndromiques.TOXI_INFECTION_BACILLUS]
    )
    assert investigation.conclusion_repas == RepasSuspect.objects.get()


def test_conclusion_form_is_initialized_when_dangers_syndromiques_are_not_set(live_server, page: Page):
    evenement = InvestigationTiacFactory(
        etat=InvestigationTiac.Etat.EN_COURS,
        no_conclusion=True,
        agents_confirmes_ars=[],
        danger_syndromiques_suspectes=[],
    )
    detail_page = InvestigationTiacDetailsPage(page, live_server.url)
    detail_page.navigate(evenement)
    detail_page.add_conclusion_button.click()
    expect(detail_page.suspicion_conclusion_field).to_have_value("")
    expect(detail_page.page.locator("#treeselect-confirmed .fr-treeselect--disabled")).to_have_count(1)


def test_conclusion_form_shows_notice_when_multiple_repas(live_server, page: Page):
    evenement = InvestigationTiacFactory(
        etat=InvestigationTiac.Etat.EN_COURS,
        no_conclusion=True,
        with_repas=2,
    )
    detail_page = InvestigationTiacDetailsPage(page, live_server.url)
    detail_page.navigate(evenement)
    detail_page.add_conclusion_button.click()
    expect(
        detail_page.page.get_by_text(
            "Si le repas à l'origine de la TIAC est identifié, il doit être enregistré dans la fiche et sélectionné dans la conclusion",
            exact=True,
        )
    ).to_be_visible()
    detail_page.repas_field.select_option(str(evenement.repas.first().pk))
    expect(
        detail_page.page.get_by_text(
            "Si le repas à l'origine de la TIAC est identifié, il doit être enregistré dans la fiche et sélectionné dans la conclusion",
            exact=True,
        )
    ).not_to_be_visible()


def test_conclusion_form_shows_notice_when_multiple_aliments(live_server, page: Page):
    evenement = InvestigationTiacFactory(
        etat=InvestigationTiac.Etat.EN_COURS,
        no_conclusion=True,
        with_aliment_suspect=2,
    )
    aliment = evenement.aliments.first()
    detail_page = InvestigationTiacDetailsPage(page, live_server.url)
    detail_page.navigate(evenement)
    detail_page.add_conclusion_button.click()
    expect(
        detail_page.page.get_by_text(
            "Si l’aliment à l'origine de la TIAC est identifié, il doit être enregistré dans la fiche et sélectionné dans la conclusion",
            exact=True,
        )
    ).to_be_visible()
    detail_page.aliment_field.select_option(str(aliment.pk))
    expect(
        detail_page.page.get_by_text(
            "Si l’aliment à l'origine de la TIAC est identifié, il doit être enregistré dans la fiche et sélectionné dans la conclusion",
            exact=True,
        )
    ).not_to_be_visible()


def test_conclusion_form_dont_show_notice_when_one_aliment(live_server, page: Page):
    evenement = InvestigationTiacFactory(
        etat=InvestigationTiac.Etat.EN_COURS,
        no_conclusion=True,
        with_aliment_suspect=1,
    )
    detail_page = InvestigationTiacDetailsPage(page, live_server.url)
    detail_page.navigate(evenement)
    detail_page.add_conclusion_button.click()
    expect(
        detail_page.page.get_by_text(
            "Si l’aliment à l'origine de la TIAC est identifié, il doit être enregistré dans la fiche et sélectionné dans la conclusion",
            exact=True,
        )
    ).not_to_be_visible()


def test_conclusion_form_hides_notices_when_tiac_discarded(live_server, page: Page):
    evenement = InvestigationTiacFactory(
        etat=InvestigationTiac.Etat.EN_COURS,
        no_conclusion=True,
        with_repas=2,
        with_aliment_suspect=2,
    )
    detail_page = InvestigationTiacDetailsPage(page, live_server.url)
    detail_page.navigate(evenement)
    detail_page.add_conclusion_button.click()
    repas_notice = detail_page.page.get_by_text(
        "Si le repas à l'origine de la TIAC est identifié, il doit être enregistré dans la fiche et sélectionné dans la conclusion",
        exact=True,
    )
    aliment_notice = detail_page.page.get_by_text(
        "Si l’aliment à l'origine de la TIAC est identifié, il doit être enregistré dans la fiche et sélectionné dans la conclusion",
        exact=True,
    )
    expect(repas_notice).to_be_visible()
    expect(aliment_notice).to_be_visible()

    detail_page.suspicion_conclusion_field.select_option(SuspicionConclusion.DISCARDED)
    expect(detail_page.repas_field).to_be_disabled()
    expect(detail_page.aliment_field).to_be_disabled()
    expect(repas_notice).not_to_be_visible()
    expect(aliment_notice).not_to_be_visible()

    detail_page.suspicion_conclusion_field.select_option(SuspicionConclusion.CONFIRMED)
    expect(detail_page.repas_field).to_be_enabled()
    expect(detail_page.aliment_field).to_be_enabled()
    expect(repas_notice).to_be_visible()
    expect(aliment_notice).to_be_visible()


def test_conclusion_form_required_fields(live_server, page: Page):
    evenement = InvestigationTiacFactory(
        etat=InvestigationTiac.Etat.EN_COURS,
        no_conclusion=True,
        with_repas=2,
    )
    detail_page = InvestigationTiacDetailsPage(page, live_server.url)
    detail_page.navigate(evenement)
    detail_page.add_conclusion_button.click()

    expect(detail_page.treeselect_confirmed.main_button).to_have_attribute("aria-required", "true")
    expect(detail_page.treeselect_suspected.main_button).to_have_attribute("aria-required", "true")

    detail_page.suspicion_conclusion_field.select_option(SuspicionConclusion.CONFIRMED)
    expect(detail_page.treeselect_confirmed.main_button).to_be_enabled()
    expect(detail_page.treeselect_suspected.main_button).to_be_disabled()
    expect(detail_page.repas_field).to_have_attribute("required", "")
    assert detail_page.selected_hazard_label.evaluate("(el) =>   getComputedStyle(el, '::after').content") == '"*"'

    detail_page.suspicion_conclusion_field.select_option(SuspicionConclusion.SUSPECTED)
    expect(detail_page.treeselect_confirmed.main_button).to_be_disabled()
    expect(detail_page.treeselect_suspected.main_button).to_be_enabled()
    assert detail_page.selected_hazard_label.evaluate("(el) => getComputedStyle(el, '::after').content") == '"*"'
    expect(detail_page.repas_field).to_have_attribute("required", "")

    detail_page.suspicion_conclusion_field.select_option(SuspicionConclusion.DISCARDED)
    expect(detail_page.treeselect_confirmed.main_button).to_be_disabled()
    expect(detail_page.treeselect_suspected.main_button).to_be_disabled()
    expect(detail_page.repas_field).not_to_have_attribute("required", "")
    assert detail_page.selected_hazard_label.evaluate("(el) => getComputedStyle(el, '::after').content") == "none"

    detail_page.suspicion_conclusion_field.select_option(SuspicionConclusion.UNKNOWN)
    expect(detail_page.treeselect_confirmed.main_button).to_be_disabled()
    expect(detail_page.treeselect_suspected.main_button).to_be_disabled()
    expect(detail_page.repas_field).not_to_have_attribute("required", "")
    assert detail_page.selected_hazard_label.evaluate("(el) => getComputedStyle(el, '::after').content") == "none"


def test_conclusion_form_aliment_is_pre_filled_when_unique(live_server, page: Page):
    evenement = InvestigationTiacFactory(
        etat=InvestigationTiac.Etat.EN_COURS,
        no_conclusion=True,
        with_aliment_suspect=1,
    )
    detail_page = InvestigationTiacDetailsPage(page, live_server.url)
    detail_page.navigate(evenement)
    detail_page.add_conclusion_button.click()

    detail_page.suspicion_conclusion_field.select_option(SuspicionConclusion.UNKNOWN)
    detail_page.save_conclusion()

    expect(detail_page.page.get_by_text("L’évènement a été mis à jour avec succès.", exact=True)).to_be_visible()
    investigation = InvestigationTiac.objects.get()
    assert investigation.suspicion_conclusion == SuspicionConclusion.UNKNOWN
    assert investigation.conclusion_aliment == AlimentSuspect.objects.get()


def test_can_add_conclusion_to_investigation_tiac_when_no_prefill_at_all(
    live_server,
    page: Page,
):
    evenement = InvestigationTiacFactory(
        etat=InvestigationTiac.Etat.EN_COURS,
        no_conclusion=True,
        with_repas=1,
        agents_confirmes_ars=[],
        danger_syndromiques_suspectes=[],
    )
    detail_page = InvestigationTiacDetailsPage(page, live_server.url)
    detail_page.navigate(evenement)

    input_data = {
        "conclusion_comment": "Mon commentaire",
        "suspicion_conclusion": SuspicionConclusion.CONFIRMED,
        "selected_hazard": [CategorieDanger.ALLERGENE_ARACHIDE],
        "conclusion_repas": evenement.repas.get().pk,
    }

    detail_page.fill_conclusion(input_data)
    expect(detail_page.page.get_by_text("L’évènement a été mis à jour avec succès.", exact=True)).to_be_visible()
    expect(detail_page.page.get_by_text("Conclu", exact=True)).to_be_visible()

    investigation = InvestigationTiac.objects.get()
    assert investigation.get_etat_display() == "Conclu"
    assert investigation.conclusion_comment == "Mon commentaire"
    assert investigation.suspicion_conclusion == SuspicionConclusion.CONFIRMED
    assert investigation.selected_hazard == [CategorieDanger.ALLERGENE_ARACHIDE]


def test_can_delete_existing_conclusion(live_server, page: Page):
    evenement = InvestigationTiacFactory(
        etat=InvestigationTiac.Etat.CONCLU,
        suspicion_conclusion=SuspicionConclusion.CONFIRMED,
        selected_hazard=[CategorieDanger.ALLERGENE_LAIT],
        with_repas=1,
        with_aliment_suspect=1,
    )
    evenement.conclusion_repas = evenement.repas.get()
    evenement.conclusion_aliment = evenement.aliments.get()
    evenement.save()

    detail_page = InvestigationTiacDetailsPage(page, live_server.url)
    detail_page.navigate(evenement)
    detail_page.edit_conclusion_button.click()
    detail_page.delete_conclusion_button.click()

    expect(detail_page.page.get_by_text("La conclusion a été supprimée.", exact=True)).to_be_visible()
    investigation = InvestigationTiac.objects.get()
    evenement.refresh_from_db()
    assert investigation.suspicion_conclusion is None
    assert investigation.selected_hazard == []
    assert investigation.conclusion_comment == ""
    assert investigation.conclusion_repas is None
    assert investigation.conclusion_aliment is None
    assert evenement.etat == InvestigationTiac.Etat.EN_COURS


def test_cant_forge_conclusion_update_on_cloture_investigation_i_cant_modify(client, mocked_authentification_user):
    evenement = InvestigationTiacFactory(
        createur=Structure.objects.create(libelle="A new structure"),
        etat=InvestigationTiac.Etat.CLOTURE,
        conclusion_comment="Initial value",
    )
    assert evenement.can_be_modified(mocked_authentification_user) is False

    client.post(
        reverse("tiac:investigation-tiac-edition-conclusion", kwargs={"pk": evenement.pk}),
        data={
            "conclusion_comment": "New comment for test",
            "suspicion_conclusion": SuspicionConclusion.UNKNOWN,
            "conclusion_repas": "",
            "conclusion_aliment": "",
            "selected_hazard": "",
        },
    )
    evenement.refresh_from_db()
    assert evenement.conclusion_comment == "Initial value"


def test_aliment_is_prefill_only_on_add_not_on_edition(
    live_server,
    page: Page,
):
    evenement = InvestigationTiacFactory(
        etat=InvestigationTiac.Etat.EN_COURS,
        no_conclusion=True,
        with_aliment_suspect=1,
        agents_confirmes_ars=[],
        danger_syndromiques_suspectes=[],
    )
    detail_page = InvestigationTiacDetailsPage(page, live_server.url)
    detail_page.navigate(evenement)

    detail_page.add_conclusion_button.click()
    detail_page.suspicion_conclusion_field.select_option(SuspicionConclusion.UNKNOWN)
    expect(detail_page.aliment_field).to_have_value(str(evenement.aliments.get().pk))
    detail_page.aliment_field.select_option("")
    detail_page.save_conclusion()

    expect(detail_page.page.get_by_text("L’évènement a été mis à jour avec succès.", exact=True)).to_be_visible()

    investigation = InvestigationTiac.objects.get()
    assert investigation.conclusion_aliment is None
    assert investigation.suspicion_conclusion == SuspicionConclusion.UNKNOWN

    detail_page.edit_conclusion_button.click()
    expect(detail_page.aliment_field).to_have_value("")


def test_conclusion_form_clears_repas_and_aliment_when_switching_to_discarded(live_server, page):
    evenement = InvestigationTiacFactory(
        etat=InvestigationTiac.Etat.EN_COURS,
        with_repas=1,
        with_aliment_suspect=1,
    )
    repas = evenement.repas.get()
    aliment = evenement.aliments.get()
    evenement.suspicion_conclusion = SuspicionConclusion.CONFIRMED
    evenement.selected_hazard = ["Salmonella"]
    evenement.conclusion_repas = repas
    evenement.conclusion_aliment = aliment
    evenement.save()

    detail_page = InvestigationTiacDetailsPage(page, live_server.url)
    detail_page.navigate(evenement)
    detail_page.edit_conclusion_button.click()
    detail_page.page.locator("#id_conclusion_comment").fill("New comment")
    detail_page.suspicion_conclusion_field.select_option(SuspicionConclusion.DISCARDED)
    detail_page.save_conclusion()

    expect(detail_page.page.get_by_text("L’évènement a été mis à jour avec succès.", exact=True)).to_be_visible()

    evenement.refresh_from_db()
    assert evenement.suspicion_conclusion == SuspicionConclusion.DISCARDED
    assert evenement.conclusion_repas is None
    assert evenement.conclusion_aliment is None


def test_ac_can_edit_conclusion_of_cloture_investigation(
    live_server, page: Page, mocked_authentification_user, mus_contact
):
    mocked_authentification_user.agent.structure = mus_contact.structure
    evenement = InvestigationTiacFactory(
        etat=InvestigationTiac.Etat.CLOTURE,
        suspicion_conclusion=SuspicionConclusion.UNKNOWN,
        conclusion_comment="Initial comment",
    )
    detail_page = InvestigationTiacDetailsPage(page, live_server.url)
    detail_page.navigate(evenement)
    detail_page.page.get_by_role("button", name="Actions").click()
    detail_page.edit_conclusion_button.click()
    expect(detail_page.current_modal.get_by_text("Modification d'une fiche clôturée", exact=True)).to_be_visible()
    detail_page.current_modal.get_by_role("button", name="Poursuivre la modification").click()

    expect(detail_page.suspicion_conclusion_field).to_have_value(SuspicionConclusion.UNKNOWN)
    expect(detail_page.page.locator("#id_conclusion_comment")).to_have_value("Initial comment")
    expect(detail_page.delete_conclusion_button).to_have_count(0)
    detail_page.page.locator("#id_conclusion_comment").fill("New comment")
    detail_page.save_conclusion()

    expect(detail_page.page.get_by_text("L’évènement a été mis à jour avec succès.", exact=True)).to_be_visible()
    expect(detail_page.page.get_by_text("Clôturé", exact=True)).to_be_visible()
    evenement.refresh_from_db()
    assert evenement.conclusion_comment == "New comment"
    assert evenement.etat == InvestigationTiac.Etat.CLOTURE

    content_type = ContentType.objects.get_for_model(InvestigationTiac)
    page.goto(
        f"{live_server.url}{reverse('revision-list', kwargs={'content_type': content_type.pk, 'pk': evenement.pk})}"
    )
    history_row = page.locator("tr", has_text="New comment")
    expect(history_row).to_contain_text("Initial comment")
    expect(history_row).to_contain_text("Modifié après clôture")


def test_cant_forge_conclusion_delete_on_cloture_investigation(client, mocked_authentification_user, mus_contact):
    mocked_authentification_user.agent.structure = mus_contact.structure
    evenement = InvestigationTiacFactory(
        etat=InvestigationTiac.Etat.CLOTURE, suspicion_conclusion=SuspicionConclusion.UNKNOWN
    )

    response = client.post(
        reverse("tiac:investigation-tiac-edition-conclusion", kwargs={"pk": evenement.pk}), data={"delete": ""}
    )

    assert response.status_code == 403
    evenement.refresh_from_db()
    assert evenement.suspicion_conclusion == SuspicionConclusion.UNKNOWN
    assert evenement.etat == InvestigationTiac.Etat.CLOTURE
