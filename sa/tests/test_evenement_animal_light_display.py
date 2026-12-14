from django.urls import reverse
from playwright.sync_api import Page, expect
import pytest

from sa.models import EvenementAnimal
from sa.models.evenement import LIGHT_DISPLAY_HIDDEN_FIELDS, StatutAnimal
from sa.tests.factories import (
    EspeceFactory,
    EvenementAnimalFactory,
    FCOFactory,
    TuberculoseFactory,
    VeterinaireFactory,
)
from sa.tests.pages import EvenementAnimalDetailsPage, EvenementAnimalFormPage

HIDDEN_BLOCKS = [
    "Espèces concernées et exposées",
    "Éléments de contexte de la suspicion",
    "Vétérinaires",
    "Enquête épidémiologique",
    "Mesures de gestion",
    "ADIS",
]


def _light_display_evenement(**kwargs):
    empty_hidden_fields = {
        field: EvenementAnimal._meta.get_field(field).get_default() for field in LIGHT_DISPLAY_HIDDEN_FIELDS
    }
    return EvenementAnimalFactory(
        **{"maladie": FCOFactory(), "statut_animal": StatutAnimal.DETENU, **empty_hidden_fields, **kwargs}
    )


def _expect_only_light_display_blocks(block_locator):
    for title in HIDDEN_BLOCKS:
        expect(block_locator(title)).to_have_count(0)
    for title in ["Informations", "Détenteur", "Localisation", "Analyses", "Typage"]:
        expect(block_locator(title).first).to_be_visible()


@pytest.mark.django_db
def test_evenement_has_light_display_only_for_fco_or_mhe_without_data_in_hidden_blocks():
    assert _light_display_evenement().has_light_display is True
    assert _light_display_evenement(maladie=TuberculoseFactory()).has_light_display is False
    assert _light_display_evenement(decert_id="123", commentaire="Repris de DECERT").has_light_display is False

    with_veterinaire = _light_display_evenement()
    VeterinaireFactory(evenement=with_veterinaire)
    assert EvenementAnimal.objects.get(pk=with_veterinaire.pk).has_light_display is False


def test_details_page_light_display(live_server, page: Page):
    details_page = EvenementAnimalDetailsPage(page, live_server.url)
    details_page.navigate(_light_display_evenement())

    _expect_only_light_display_blocks(lambda title: page.locator(".detail-content").get_by_role("heading", name=title))


def test_can_create_evenement_with_light_display(live_server, ac_user, page: Page):
    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.navigate(FCOFactory(), EspeceFactory(), StatutAnimal.DETENU)
    _expect_only_light_display_blocks(lambda title: page.locator("legend", has_text=title))
    creation_page.fill_required_fields(EvenementAnimalFactory.build(statut_animal=StatutAnimal.DETENU))
    creation_page.publish()

    expect(page.get_by_text("L’évènement a été publié avec succès.")).to_be_visible()
    assert EvenementAnimal.objects.get().has_light_display is True


def test_can_update_evenement_with_light_display(live_server, page: Page):
    evenement = _light_display_evenement(etat=EvenementAnimal.Etat.EN_COURS)

    form_page = EvenementAnimalFormPage(page, live_server.url)
    page.goto(f"{live_server.url}{reverse('sa:evenement-animal-update', kwargs={'pk': evenement.pk})}")
    _expect_only_light_display_blocks(lambda title: page.locator("legend", has_text=title))
    form_page.typage_champ_libre.fill("Nouveau variant")
    page.get_by_role("button", name="Enregistrer").first.click()

    expect(page.get_by_text("L’évènement a bien été modifié.")).to_be_visible()
    evenement.refresh_from_db()
    assert evenement.typage_champ_libre == "Nouveau variant"
