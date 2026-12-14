from playwright.sync_api import Page, expect
import pytest

from core.constants import AC_STRUCTURE, BSA_STRUCTURE
from core.factories import ContactStructureFactory, StructureFactory
from core.mixins import WithEtatMixin
from sa.models import EvenementAnimal
from sa.models.evenement import StatutAnimal, StatutEvenement
from sa.notifications import notify_bsa
from sa.tests.factories import BrucelloseFactory, EspeceFactory, EvenementAnimalFactory, RageFactory
from sa.tests.pages import EvenementAnimalFormPage

SUSPECT = StatutEvenement.SUSPECT
CONFIRME = StatutEvenement.CONFIRME
INFIRME = StatutEvenement.INFIRME
NON_RETENU = StatutEvenement.NON_RETENU


@pytest.fixture
def bsa_contact():
    structure = StructureFactory(niveau1=AC_STRUCTURE, niveau2=BSA_STRUCTURE, libelle="BSA")
    return ContactStructureFactory(structure=structure)


@pytest.mark.parametrize(
    "maladie_factory,statuts,expected_subjects",
    [
        (RageFactory, [SUSPECT, CONFIRME], ["Suspicion de Rage", "Évolution : Rage confirmée"]),
        (RageFactory, [CONFIRME], ["Confirmation de Rage"]),
        (RageFactory, [SUSPECT, INFIRME], ["Suspicion de Rage", "Évolution : Rage infirmée"]),
        (BrucelloseFactory, [SUSPECT, CONFIRME], ["Confirmation de Brucellose"]),
        (BrucelloseFactory, [SUSPECT, INFIRME], []),
        (BrucelloseFactory, [SUSPECT, NON_RETENU], []),
        (
            BrucelloseFactory,
            [CONFIRME, NON_RETENU],
            ["Confirmation de Brucellose", "Évolution : Brucellose non retenue"],
        ),
        (BrucelloseFactory, [INFIRME], []),
        (BrucelloseFactory, [NON_RETENU], []),
        (
            RageFactory,
            [SUSPECT, INFIRME, NON_RETENU],
            ["Suspicion de Rage", "Évolution : Rage infirmée", "Évolution : Rage non retenue"],
        ),
        (RageFactory, [CONFIRME, SUSPECT], ["Confirmation de Rage", "Évolution : Rage de nouveau suspecte"]),
    ],
)
def test_bsa_notified_on_publication_and_statut_changes(
    bsa_contact, mailoutbox, maladie_factory, statuts, expected_subjects
):
    evenement = EvenementAnimalFactory(maladie=maladie_factory(), statut_evenement=statuts[0])
    evenement.publish()
    for statut in statuts[1:]:
        evenement.statut_evenement = statut
        evenement.save()
        notify_bsa(evenement)

    assert [mail.subject for mail in mailoutbox] == [
        f"[Sèves] {evenement.get_short_email_display_name()} - {subject}" for subject in expected_subjects
    ]
    assert all(mail.to == [bsa_contact.email] for mail in mailoutbox)


def test_bsa_not_notified_for_draft_or_evenement_created_by_bsa(bsa_contact, mailoutbox):
    draft = EvenementAnimalFactory(maladie=RageFactory(), statut_evenement=CONFIRME)
    notify_bsa(draft)

    evenement = EvenementAnimalFactory(maladie=RageFactory(), statut_evenement=CONFIRME, createur=bsa_contact.structure)
    evenement.publish()

    assert len(mailoutbox) == 0


def test_bsa_email_content(bsa_contact, mailoutbox):
    evenement = EvenementAnimalFactory(
        maladie=RageFactory(),
        statut_evenement=SUSPECT,
        statut_animal=StatutAnimal.SAUVAGE,
        commune="",
        date_first_symptoms=None,
    )
    evenement.publish()

    assert len(mailoutbox) == 1
    body = mailoutbox[0].body
    assert "Un événement suspect de Rage vient d'être publié dans Sèves." in body
    assert f"Espèce concernée : {evenement.espece}" in body
    assert "Statut de l'animal : Sauvage" in body
    assert "Localisation du foyer : Non renseignée" in body
    assert "Premiers symptômes : Non renseignée" in body
    assert f"Structure créatrice : {evenement.createur}" in body
    assert evenement.numero_identifiant_etablissement not in body


def test_bsa_notified_on_publication_from_creation_form(live_server, page: Page, bsa_contact, mailoutbox):
    input_data = EvenementAnimalFactory.build(statut_evenement=CONFIRME)
    maladie = BrucelloseFactory()

    creation_page = EvenementAnimalFormPage(page, live_server.url)
    creation_page.navigate(maladie, EspeceFactory(), input_data.statut_animal)
    creation_page.fill_required_fields(input_data)
    creation_page.publish()

    evenement = EvenementAnimal.objects.get()
    assert [mail.subject for mail in mailoutbox] == [
        f"[Sèves] {evenement.get_short_email_display_name()} - Confirmation de Brucellose"
    ]


def test_bsa_notified_only_when_statut_changes_from_update_form(live_server, page: Page, bsa_contact, mailoutbox):
    evenement = EvenementAnimalFactory(
        maladie=RageFactory(), statut_evenement=SUSPECT, etat=WithEtatMixin.Etat.EN_COURS
    )

    page.goto(f"{live_server.url}{evenement.get_update_url()}")
    page.locator("#id_commentaire").fill("Nouveau commentaire")
    page.get_by_role("button", name="Enregistrer").first.click()
    expect(page.get_by_text("L’évènement a bien été modifié.")).to_be_visible()
    assert len(mailoutbox) == 0

    page.goto(f"{live_server.url}{evenement.get_update_url()}")
    page.locator("#id_statut_evenement").select_option(CONFIRME)
    page.get_by_role("button", name="Enregistrer").first.click()
    expect(page.get_by_text("L’évènement a bien été modifié.")).to_be_visible()
    assert [mail.subject for mail in mailoutbox] == [
        f"[Sèves] {evenement.get_short_email_display_name()} - Confirmation de Rage"
    ]
