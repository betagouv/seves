import datetime
import re

from django.urls import reverse
from playwright.sync_api import Page, expect

from core.mixins import WithEtatMixin
from core.tests.pages import TreeselectPage
from sa.forms.analyse import AnalyseForm
from sa.models import Analyse, EvenementAnimal, Maladie
from sa.models.analyse import ResultatAnalyse
from sa.models.evenement import StatutAnimal, StatutEvenement
from sa.models.laboratoire import LaboratoireType
from sa.tests.factories import (
    AnalyseFactory,
    EspeceConcerneeFactory,
    EspeceFactory,
    EvenementAnimalFactory,
    LaboratoireFactory,
    MaladieFactory,
    MethodeAnalyseFactory,
)
from sa.tests.pages import EvenementAnimalDetailsPage, EvenementAnimalFormPage

FIELDS_TO_EXCLUDE_ANALYSE = ["_state", "id", "evenement_id", "espece_concernee_id"]


def test_can_add_analyse(live_server, page: Page, assert_models_are_equal):
    input_data = EvenementAnimalFactory.build()
    maladie = MaladieFactory()
    espece = EspeceFactory()
    laboratoire = LaboratoireFactory()
    methode = MethodeAnalyseFactory(laboratoires=[laboratoire])
    analyse = AnalyseFactory.build(maladie=maladie, laboratoire=laboratoire, methode=methode)

    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.navigate(maladie, espece, input_data.statut_animal)
    creation_page.fill_required_fields(input_data)
    creation_page.add_analyse(analyse)

    assert creation_page.nb_analyse == 1

    creation_page.submit_as_draft()

    saved_analyse = EvenementAnimal.objects.get().analyses.get()
    assert_models_are_equal(analyse, saved_analyse, to_exclude=FIELDS_TO_EXCLUDE_ANALYSE)
    assert saved_analyse.espece_concernee.espece == espece


def test_analyse_espece_concernee_lists_especes_of_table(live_server, page: Page):
    input_data = EvenementAnimalFactory.build(statut_animal=StatutAnimal.DETENU)
    maladie = MaladieFactory()
    espece, other_espece, last_espece = EspeceFactory.create_batch(3)
    laboratoire = LaboratoireFactory()
    analyse = AnalyseFactory.build(
        maladie=maladie, laboratoire=laboratoire, methode=MethodeAnalyseFactory(laboratoires=[laboratoire])
    )

    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.navigate(maladie, espece, input_data.statut_animal)
    creation_page.fill_required_fields(input_data)
    creation_page.add_espece_concernee()
    creation_page.fill_espece_concernee(1, espece=other_espece, identifiant="123456789")
    creation_page.add_espece_concernee()
    creation_page.fill_espece_concernee(2, espece=last_espece)

    modal = creation_page.open_analyse_modal()
    espece_select = modal.locator('[id$="-espece_concernee"]')
    expect(espece_select.locator("option")).to_have_count(4)
    expect(espece_select).to_have_value("especes_concernees-0")

    creation_page.fill_analyse(modal, analyse)
    espece_select.select_option("")
    modal.locator(".save-btn").click()
    modal.wait_for(state="visible", timeout=2_000)
    assert espece_select.evaluate("e => e.checkValidity()") is False

    espece_select.select_option(label=f"{other_espece.name} (123456789)")
    creation_page.close_analyse_modal()

    creation_page.delete_espece_concernee(2)
    creation_page.get_analyse_card(0).locator(".modify-button").click()
    expect(espece_select.locator("option")).to_have_count(3)
    expect(espece_select).to_have_value("especes_concernees-1")
    creation_page.close_analyse_modal()

    creation_page.submit_as_draft()

    saved_analyse = EvenementAnimal.objects.get().analyses.get()
    assert saved_analyse.espece_concernee.espece == other_espece
    assert saved_analyse.espece_concernee.identifiant == "123456789"


def test_espece_concernee_linked_to_analyse_cannot_be_deleted_nor_modified(live_server, page: Page):
    evenement = EvenementAnimalFactory(etat=WithEtatMixin.Etat.EN_COURS, statut_animal=StatutAnimal.DETENU)
    first_espece_concernee = EspeceConcerneeFactory(evenement=evenement, espece=evenement.espece)
    espece_concernee = EspeceConcerneeFactory(evenement=evenement)
    AnalyseFactory(evenement=evenement, espece_concernee=espece_concernee)

    page.goto(f"{live_server.url}{reverse('sa:evenement-animal-update', kwargs={'pk': evenement.pk})}")
    form_page = EvenementAnimalFormPage(page, live_server.url)
    row = form_page.get_espece_concernee_row(1)
    delete_button = row.get_by_role("button", name="Supprimer")
    espece_button = row.locator('[data-treeselect-target="button"]')
    delete_wrapper = row.locator('[data-especes-concernees-row-target="deleteWrapper"]')
    deletion_tooltip = row.get_by_text("Suppression impossible : espèce concernée par une analyse.")
    modification_tooltip = row.get_by_text("Modification impossible : espèce concernée par une analyse.")
    expect(delete_button).to_be_disabled()
    expect(espece_button).to_be_disabled()
    delete_wrapper.hover()
    expect(deletion_tooltip).to_have_class(re.compile("fr-tooltip--shown"))
    row.locator('[data-especes-concernees-row-target="especeField"]').hover()
    expect(modification_tooltip).to_have_class(re.compile("fr-tooltip--shown"))

    form_page.delete_analyse(0)
    expect(delete_button).to_be_enabled()
    expect(espece_button).to_be_enabled()
    delete_wrapper.hover()
    expect(deletion_tooltip).to_be_hidden()

    form_page.delete_espece_concernee(1)
    page.get_by_role("button", name="Enregistrer").first.click()
    expect(page.get_by_text("L’évènement a bien été modifié.")).to_be_visible()

    assert evenement.analyses.count() == 0
    assert list(evenement.especes_exposees.all()) == [first_espece_concernee]


def test_can_add_and_cancel_analyse(live_server, page: Page):
    input_data = EvenementAnimalFactory.build()
    maladie = MaladieFactory()
    espece = EspeceFactory()
    laboratoire = LaboratoireFactory()
    methode = MethodeAnalyseFactory(laboratoires=[laboratoire])
    analyse = AnalyseFactory.build(maladie=maladie, laboratoire=laboratoire, methode=methode)

    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.navigate(maladie, espece, input_data.statut_animal)
    creation_page.fill_required_fields(input_data)

    # Open modal, fill and delete
    creation_page.add_analyse(analyse)
    creation_page.delete_analyse(0)

    # Open modal and cancel
    creation_page.open_analyse_modal()
    creation_page.current_modal.get_by_role("button", name="Annuler").click()
    creation_page.current_modal.wait_for(state="hidden", timeout=2_000)

    creation_page.submit_as_draft()
    assert EvenementAnimal.objects.get().analyses.count() == 0


def test_add_button_is_disabled_after_five_analyses(live_server, page: Page):
    input_data = EvenementAnimalFactory.build()
    maladie = MaladieFactory()
    espece = EspeceFactory()
    laboratoire = LaboratoireFactory()
    methode = MethodeAnalyseFactory(laboratoires=[laboratoire])

    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.navigate(maladie, espece, input_data.statut_animal)
    creation_page.fill_required_fields(input_data)

    for _ in range(5):
        analyse = AnalyseFactory.build(maladie=maladie, laboratoire=laboratoire, methode=methode)
        creation_page.add_analyse(analyse)

    assert creation_page.nb_analyse == 5
    assert creation_page.add_analyse_button.is_disabled()

    creation_page.submit_as_draft()
    assert EvenementAnimal.objects.get().analyses.count() == 5


def test_methode_options_are_filtered_by_selected_laboratoire(live_server, page: Page):
    input_data = EvenementAnimalFactory.build()
    maladie = MaladieFactory()
    espece = EspeceFactory()
    laboratoire_1 = LaboratoireFactory()
    laboratoire_2 = LaboratoireFactory()
    methode_1 = MethodeAnalyseFactory(laboratoires=[laboratoire_1])
    MethodeAnalyseFactory(laboratoires=[laboratoire_2])

    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.navigate(maladie, espece, input_data.statut_animal)
    creation_page.fill_required_fields(input_data)

    modal = creation_page.open_analyse_modal()
    methode_select = modal.locator('[id$="-methode"]')
    assert methode_select.is_disabled()

    creation_page.fill_analyse_laboratoire(modal, laboratoire_1)
    assert not methode_select.is_disabled()
    assert methode_select.locator("option").count() == 2  # placeholder + methode_1
    methode_select.select_option(str(methode_1.pk))

    creation_page.fill_analyse_laboratoire(modal, laboratoire_2)
    assert methode_select.locator("option").count() == 2  # placeholder + methode_2
    assert methode_select.input_value() == ""


def test_methode_stays_selected_when_new_laboratoire_also_offers_it(live_server, page: Page):
    input_data = EvenementAnimalFactory.build()
    maladie = MaladieFactory()
    espece = EspeceFactory()
    laboratoire_1 = LaboratoireFactory()
    laboratoire_2 = LaboratoireFactory()
    methode_commune = MethodeAnalyseFactory(laboratoires=[laboratoire_1, laboratoire_2])

    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.navigate(maladie, espece, input_data.statut_animal)
    creation_page.fill_required_fields(input_data)

    modal = creation_page.open_analyse_modal()
    methode_select = modal.locator('[id$="-methode"]')

    creation_page.fill_analyse_laboratoire(modal, laboratoire_1)
    methode_select.select_option(str(methode_commune.pk))

    creation_page.fill_analyse_laboratoire(modal, laboratoire_2)
    assert methode_select.input_value() == str(methode_commune.pk)


def test_methode_options_include_all_methodes_sorted_alphabetically_for_autre_laboratoire(live_server, page: Page):
    input_data = EvenementAnimalFactory.build()
    maladie = MaladieFactory()
    espece = EspeceFactory()
    laboratoire_autre = LaboratoireFactory(laboratoire_type=LaboratoireType.AUTRE)
    autre_laboratoire = LaboratoireFactory()
    MethodeAnalyseFactory(libelle="Culture cellulaire", laboratoires=[laboratoire_autre])
    MethodeAnalyseFactory(libelle="Analyse ELISA", laboratoires=[laboratoire_autre])
    MethodeAnalyseFactory(libelle="Bactériologie", laboratoires=[laboratoire_autre, autre_laboratoire])

    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.navigate(maladie, espece, input_data.statut_animal)
    creation_page.fill_required_fields(input_data)

    modal = creation_page.open_analyse_modal()
    creation_page.fill_analyse_laboratoire(modal, laboratoire_autre)

    methode_select = modal.locator('[id$="-methode"]')
    labels = methode_select.locator("option").all_inner_texts()
    assert labels == ["Choisir dans la liste", "Analyse ELISA", "Bactériologie", "Culture cellulaire"]


def test_changing_laboratoire_when_editing_saved_analyse_clears_incompatible_methode(live_server, page: Page):
    input_data = EvenementAnimalFactory.build()
    maladie = MaladieFactory()
    espece = EspeceFactory()
    laboratoire_1 = LaboratoireFactory()
    laboratoire_2 = LaboratoireFactory()
    methode_1 = MethodeAnalyseFactory(laboratoires=[laboratoire_1])
    MethodeAnalyseFactory(laboratoires=[laboratoire_2])
    analyse = AnalyseFactory.build(maladie=maladie, laboratoire=laboratoire_1, methode=methode_1)

    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.navigate(maladie, espece, input_data.statut_animal)
    creation_page.fill_required_fields(input_data)
    creation_page.add_analyse(analyse)

    creation_page.get_analyse_card(0).locator(".modify-button").click()
    modal = creation_page.current_modal
    methode_select = modal.locator('[id$="-methode"]')
    assert methode_select.input_value() == str(methode_1.pk)

    creation_page.fill_analyse_laboratoire(modal, laboratoire_2)
    assert methode_select.input_value() == ""
    assert methode_select.locator("option").count() == 2  # placeholder + methode_2


def test_methode_and_date_resultat_are_optional_when_resultat_is_en_attente(live_server, page: Page):
    input_data = EvenementAnimalFactory.build()
    maladie = MaladieFactory()
    espece = EspeceFactory()
    laboratoire = LaboratoireFactory()
    MethodeAnalyseFactory(laboratoires=[laboratoire])

    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.navigate(maladie, espece, input_data.statut_animal)
    creation_page.fill_required_fields(input_data)

    modal = creation_page.open_analyse_modal()
    creation_page.fill_analyse_maladie(modal, maladie)
    modal.locator('[id$="date_prelevement"]').fill("2024-01-01")
    creation_page.fill_analyse_laboratoire(modal, laboratoire)
    modal.locator('[id$="-resultat"]').select_option(ResultatAnalyse.EN_ATTENTE)
    creation_page.close_analyse_modal()

    assert creation_page.nb_analyse == 1

    creation_page.submit_as_draft()
    saved_analyse = EvenementAnimal.objects.get().analyses.get()
    assert saved_analyse.methode is None
    assert saved_analyse.resultat == ResultatAnalyse.EN_ATTENTE


def test_methode_becomes_required_when_resultat_is_not_en_attente(live_server, page: Page):
    input_data = EvenementAnimalFactory.build()
    maladie = MaladieFactory()
    espece = EspeceFactory()
    laboratoire = LaboratoireFactory()
    methode = MethodeAnalyseFactory(laboratoires=[laboratoire])

    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.navigate(maladie, espece, input_data.statut_animal)
    creation_page.fill_required_fields(input_data)

    modal = creation_page.open_analyse_modal()
    creation_page.fill_analyse_maladie(modal, maladie)
    modal.locator('[id$="date_prelevement"]').fill("2024-01-01")
    creation_page.fill_analyse_laboratoire(modal, laboratoire)
    modal.locator('[id$="-resultat"]').select_option(ResultatAnalyse.DETECTE)
    modal.locator('[id$="date_resultat"]').fill("2024-01-01")
    modal.locator(".save-btn").click()

    # Missing methode blocks the save: the modal stays open and no card is created.
    modal.wait_for(state="visible", timeout=2_000)
    assert creation_page.nb_analyse == 0

    modal.locator('[id$="-methode"]').select_option(str(methode.pk))
    creation_page.close_analyse_modal()

    assert creation_page.nb_analyse == 1
    creation_page.submit_as_draft()
    saved_analyse = EvenementAnimal.objects.get().analyses.get()
    assert saved_analyse.methode_id == methode.pk


def test_analyse_is_displayed_readonly_on_details_page(live_server, page: Page):
    laboratoire = LaboratoireFactory(laboratoire_type="lnr")
    methode = MethodeAnalyseFactory(laboratoires=[laboratoire])
    espece_concernee = EspeceConcerneeFactory()
    evenement = espece_concernee.evenement
    analyse = AnalyseFactory(
        evenement=evenement,
        espece_concernee=espece_concernee,
        laboratoire=laboratoire,
        methode=methode,
        resultat="detecte",
    )

    details_page = EvenementAnimalDetailsPage(page, live_server.url)
    details_page.navigate(evenement)

    assert details_page.nb_analyse == 1
    card = details_page.get_analyse_card(0)
    card.get_by_text(analyse.maladie.name, exact=True).wait_for(state="visible")
    assert laboratoire.name in card.inner_text()
    assert "LNR" in card.inner_text()
    assert card.locator(".modify-button").count() == 0
    assert card.get_by_role("button", name="Supprimer").count() == 0

    modal = details_page.open_analyse_detail(0)
    assert methode.libelle in modal.inner_text()
    assert espece_concernee.str_with_identifiant in modal.inner_text()


def test_deleting_evenement_deletes_its_analyses(live_server, page: Page, db):
    analyse = AnalyseFactory()
    evenement_id = analyse.evenement_id

    EvenementAnimal.objects.get(pk=evenement_id).delete()

    assert Analyse.objects.filter(evenement_id=evenement_id).count() == 0


def test_can_add_analyse_confirmed_will_change_statut_and_date(live_server, page: Page, assert_models_are_equal):
    input_data = EvenementAnimalFactory.build(statut_evenement=StatutEvenement.SUSPECT)
    maladie = MaladieFactory()
    espece = EspeceFactory()
    laboratoire = LaboratoireFactory()
    methode = MethodeAnalyseFactory(laboratoires=[laboratoire])
    analyse = AnalyseFactory.build(
        maladie=maladie,
        laboratoire=laboratoire,
        methode=methode,
        resultat=ResultatAnalyse.DETECTE,
        resultat_confirmation=True,
    )

    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.navigate(maladie, espece, input_data.statut_animal)
    creation_page.fill_required_fields(input_data)
    creation_page.add_analyse(analyse)

    assert creation_page.nb_analyse == 1

    creation_page.submit_as_draft()

    saved_analyse = EvenementAnimal.objects.get().analyses.get()
    assert_models_are_equal(analyse, saved_analyse, to_exclude=FIELDS_TO_EXCLUDE_ANALYSE)
    evenemment = EvenementAnimal.objects.get()
    assert evenemment.statut_evenement == StatutEvenement.CONFIRME
    assert evenemment.date_statut_changed == analyse.date_resultat


def test_analyse_maladie_treeselect_lists_all_maladies_without_groups_and_is_searchable(live_server, page: Page):
    input_data = EvenementAnimalFactory.build()
    maladie = MaladieFactory()
    other_maladie = MaladieFactory()
    Maladie.objects.filter(pk=maladie.pk).update(is_highlighted=True)
    espece = EspeceFactory()

    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.navigate(maladie, espece, input_data.statut_animal)
    creation_page.fill_required_fields(input_data)

    modal = creation_page.open_analyse_modal()
    treeselect = TreeselectPage(page, modal.locator('[id^="fr-treeselect-"][id$="-maladie"]'))
    treeselect.open_treeselect()
    assert treeselect.options_container.locator(".fr-treeselect__group").count() == 0
    assert treeselect.options_labels == [m.name_with_acronym for m in Maladie.objects.order_by("name")]

    treeselect.search(other_maladie.name)
    expect(treeselect.options_container.get_by_text(other_maladie.name_with_acronym, exact=True)).to_be_visible()
    expect(treeselect.options_container.get_by_text(maladie.name_with_acronym, exact=True)).not_to_be_visible()


def test_analyse_maladie_and_laboratoire_are_required(live_server, page: Page):
    input_data = EvenementAnimalFactory.build()
    maladie = MaladieFactory()
    espece = EspeceFactory()
    laboratoire = LaboratoireFactory()

    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.navigate(maladie, espece, input_data.statut_animal)
    creation_page.fill_required_fields(input_data)

    modal = creation_page.open_analyse_modal()
    TreeselectPage(page, modal.locator('[id^="fr-treeselect-"][id$="-maladie"]')).uncheck_by_tag(
        maladie.name_with_acronym
    )
    modal.locator('[id$="date_prelevement"]').fill("2024-01-01")
    modal.locator('[id$="-resultat"]').select_option(ResultatAnalyse.EN_ATTENTE)
    modal.locator(".save-btn").click()

    modal.wait_for(state="visible", timeout=2_000)
    assert creation_page.nb_analyse == 0

    creation_page.fill_analyse_maladie(modal, maladie)
    modal.locator(".save-btn").click()

    modal.wait_for(state="visible", timeout=2_000)
    assert creation_page.nb_analyse == 0

    creation_page.fill_analyse_laboratoire(modal, laboratoire)
    creation_page.close_analyse_modal()

    assert creation_page.nb_analyse == 1
    creation_page.submit_as_draft()
    assert EvenementAnimal.objects.get().analyses.get().maladie == maladie


def test_date_resultat_becomes_required_when_resultat_is_not_en_attente(live_server, page: Page):
    input_data = EvenementAnimalFactory.build()
    maladie = MaladieFactory()
    espece = EspeceFactory()
    laboratoire = LaboratoireFactory()
    methode = MethodeAnalyseFactory(laboratoires=[laboratoire])

    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.navigate(maladie, espece, input_data.statut_animal)
    creation_page.fill_required_fields(input_data)

    modal = creation_page.open_analyse_modal()
    creation_page.fill_analyse_maladie(modal, maladie)
    modal.locator('[id$="date_prelevement"]').fill("2024-01-01")
    creation_page.fill_analyse_laboratoire(modal, laboratoire)
    modal.locator('[id$="-resultat"]').select_option(ResultatAnalyse.DETECTE)
    modal.locator('[id$="-methode"]').select_option(str(methode.pk))
    modal.locator(".save-btn").click()

    # Missing methode blocks the save: the modal stays open and no card is created.
    modal.wait_for(state="visible", timeout=2_000)
    assert creation_page.nb_analyse == 0

    modal.locator('[id$="date_resultat"]').fill("2024-01-01")
    creation_page.close_analyse_modal()

    assert creation_page.nb_analyse == 1
    creation_page.submit_as_draft()
    saved_analyse = EvenementAnimal.objects.get().analyses.get()
    assert saved_analyse.date_resultat == datetime.date(2024, 1, 1)


def _get_laboratoire_groups(treeselect: TreeselectPage):
    frequent_group, other_group = treeselect.options_container.locator(".fr-treeselect__group").all()
    return frequent_group, other_group


def test_analyse_laboratoires_are_grouped_according_to_selected_maladie(live_server, page: Page):
    input_data = EvenementAnimalFactory.build()
    maladie, other_maladie = MaladieFactory(), MaladieFactory()
    espece = EspeceFactory()
    laboratoire_frequent = LaboratoireFactory(name="Laboratoire fréquent Alpha")
    laboratoire_autre = LaboratoireFactory(name="Laboratoire autre Beta")
    maladie.laboratoires_frequents.set([laboratoire_frequent])
    other_maladie.laboratoires_frequents.set([laboratoire_autre])

    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.navigate(maladie, espece, input_data.statut_animal)
    creation_page.fill_required_fields(input_data)

    modal = creation_page.open_analyse_modal()
    treeselect = creation_page.get_analyse_laboratoire_treeselect(modal)
    treeselect.open_treeselect()
    frequent_group, other_group = _get_laboratoire_groups(treeselect)
    expect(frequent_group.locator(".fr-treeselect__group-header")).to_have_text("Les plus fréquents")
    expect(other_group.locator(".fr-treeselect__group-header")).to_have_text("Autres")
    expect(frequent_group.locator("label")).to_have_text([laboratoire_frequent.name])
    expect(other_group.get_by_label(laboratoire_frequent.name, exact=True)).to_have_count(0)
    expect(other_group.get_by_label(laboratoire_autre.name, exact=True)).to_have_count(1)
    treeselect.close_treeselect()

    creation_page.fill_analyse_maladie(modal, other_maladie)

    treeselect.open_treeselect()
    expect(frequent_group.locator("label")).to_have_text([laboratoire_autre.name])
    expect(other_group.get_by_label(laboratoire_autre.name, exact=True)).to_have_count(0)
    expect(other_group.get_by_label(laboratoire_frequent.name, exact=True)).to_have_count(1)
    treeselect.close_treeselect()

    creation_page.fill_analyse_laboratoire(modal, laboratoire_autre)
    modal.locator('[id$="date_prelevement"]').fill("2024-01-01")
    modal.locator('[id$="-resultat"]').select_option(ResultatAnalyse.EN_ATTENTE)
    creation_page.close_analyse_modal()
    creation_page.submit_as_draft()

    saved_analyse = EvenementAnimal.objects.get().analyses.get()
    assert saved_analyse.maladie == other_maladie
    assert saved_analyse.laboratoire == laboratoire_autre


def test_analyse_laboratoires_are_not_grouped_when_maladie_has_no_frequent_laboratoire(live_server, page: Page):
    input_data = EvenementAnimalFactory.build()
    maladie = MaladieFactory()
    maladie.laboratoires_frequents.clear()
    espece = EspeceFactory()
    LaboratoireFactory.create_batch(2)

    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.navigate(maladie, espece, input_data.statut_animal)
    creation_page.fill_required_fields(input_data)

    modal = creation_page.open_analyse_modal()
    treeselect = creation_page.get_analyse_laboratoire_treeselect(modal)
    treeselect.open_treeselect()
    for header in treeselect.options_container.locator(".fr-treeselect__group-header").all():
        expect(header).to_be_hidden()
    assert treeselect.options_labels == [labo.name for labo in AnalyseForm().get_laboratoire_queryset()]
