from django.conf import settings
from playwright.sync_api import Page, expect
import pytest

from core.factories import ContactAgentFactory, ContactStructureFactory, MessageFactory
from core.models import Message
from core.pages import CreateMessagePage, UpdateMessagePage
from core.tests.generic_tests.fin_suivi import generic_test_notify_fin_de_suivi_exclude_inactive_users
from core.tests.generic_tests.messages import (
    generic_test_can_add_all_structures_of_a_region_at_once,
    generic_test_can_add_and_see_demande_intervention_in_new_tab_without_document,
    generic_test_can_add_and_see_message_in_new_tab_without_document,
    generic_test_can_add_and_see_message_with_rich_text_editor,
    generic_test_can_add_and_see_message_without_document,
    generic_test_can_add_and_see_note_in_new_tab_with_specific_date,
    generic_test_can_add_and_see_note_in_new_tab_without_document,
    generic_test_can_add_and_see_note_with_content_pasted_from_email,
    generic_test_can_add_and_see_point_de_situation_in_new_tab_without_document,
    generic_test_can_add_message_in_new_tab_with_documents,
    generic_test_can_add_see_message_in_new_tab_without_document_in_draft,
    generic_test_can_delete_my_own_draft_message,
    generic_test_can_delete_my_own_message,
    generic_test_can_download_zip_attachments_of_message,
    generic_test_can_only_see_own_document_types_in_message_form,
    generic_test_can_preview_image_from_message_details,
    generic_test_can_reply_all_to_message,
    generic_test_can_reply_to_message,
    generic_test_can_search_in_message_list,
    generic_test_can_see_delete_and_modify_documents_from_draft_message_in_new_tab,
    generic_test_can_send_draft_message_in_new_tab,
    generic_test_can_send_draft_message_with_rich_text_editor,
    generic_test_can_update_draft_note_in_new_tab,
    generic_test_can_update_draft_point_situation_in_new_tab,
    generic_test_can_update_published_note_from_another_user,
    generic_test_cant_see_drafts_from_other_users,
    generic_test_cant_see_messages_in_internal_state,
    generic_test_contact_shorcut_excludes_agent_and_structures_in_fin_suivi,
    generic_test_document_removed_from_modal_after_upload_is_not_attached_to_draft,
    generic_test_handle_document_validation_error,
    generic_test_message_ordering,
    generic_test_only_displays_app_contacts,
    generic_test_structure_show_only_one_entry_in_select,
    generic_test_unread_messages_are_highlighted,
)
from ssa.factories import EvenementProduitFactory
from ssa.models import EvenementProduit


def test_can_add_and_see_message_without_document(live_server, page: Page, choice_js_fill):
    evenement_produit = EvenementProduitFactory(etat=EvenementProduit.Etat.EN_COURS)
    generic_test_can_add_and_see_message_without_document(live_server, page, choice_js_fill, evenement_produit)


def test_can_add_all_structures_of_a_region_at_once(live_server, page: Page):
    evenement_produit = EvenementProduitFactory(etat=EvenementProduit.Etat.EN_COURS)
    generic_test_can_add_all_structures_of_a_region_at_once(live_server, page, evenement_produit)


def test_can_add_and_see_message_with_rich_text_editor(live_server, page: Page, choice_js_fill):
    evenement_produit = EvenementProduitFactory(etat=EvenementProduit.Etat.EN_COURS)
    generic_test_can_add_and_see_message_with_rich_text_editor(live_server, page, choice_js_fill, evenement_produit)


def test_can_send_draft_message_with_rich_text_editor(live_server, page: Page, mocked_authentification_user):
    evenement_produit = EvenementProduitFactory(etat=EvenementProduit.Etat.EN_COURS)
    generic_test_can_send_draft_message_with_rich_text_editor(
        live_server, page, mocked_authentification_user, evenement_produit
    )


def test_can_add_and_see_message_in_new_tab_without_document(
    live_server, page: Page, choice_js_fill, mocked_authentification_user
):
    evenement_produit = EvenementProduitFactory(etat=EvenementProduit.Etat.EN_COURS)
    generic_test_can_add_and_see_message_in_new_tab_without_document(
        live_server, page, choice_js_fill, evenement_produit, mocked_authentification_user
    )


def test_can_add_in_new_tab_without_document_in_draft(live_server, page: Page, choice_js_fill):
    evenement_produit = EvenementProduitFactory(etat=EvenementProduit.Etat.EN_COURS)
    generic_test_can_add_see_message_in_new_tab_without_document_in_draft(
        live_server, page, choice_js_fill, evenement_produit
    )


def test_can_add_and_see_note_in_new_tab_without_document(live_server, page: Page):
    evenement_produit = EvenementProduitFactory(etat=EvenementProduit.Etat.EN_COURS)
    generic_test_can_add_and_see_note_in_new_tab_without_document(live_server, page, evenement_produit)


def test_can_add_and_see_note_with_content_pasted_from_email(live_server, page: Page):
    evenement_produit = EvenementProduitFactory(etat=EvenementProduit.Etat.EN_COURS)
    generic_test_can_add_and_see_note_with_content_pasted_from_email(live_server, page, evenement_produit)


def test_can_add_and_see_note_in_new_tab_with_specific_date(live_server, page: Page):
    evenement_produit = EvenementProduitFactory(etat=EvenementProduit.Etat.EN_COURS)
    generic_test_can_add_and_see_note_in_new_tab_with_specific_date(live_server, page, evenement_produit)


def test_can_add_and_see_point_de_situation_in_new_tab_without_document(live_server, page: Page):
    evenement_produit = EvenementProduitFactory(etat=EvenementProduit.Etat.EN_COURS)
    generic_test_can_add_and_see_point_de_situation_in_new_tab_without_document(live_server, page, evenement_produit)


def test_can_add_and_see_demande_intervention_in_new_tab_without_document(
    live_server, page: Page, choice_js_fill, mocked_authentification_user, mailoutbox
):
    evenement_produit = EvenementProduitFactory(etat=EvenementProduit.Etat.EN_COURS)
    generic_test_can_add_and_see_demande_intervention_in_new_tab_without_document(
        live_server, page, choice_js_fill, evenement_produit, mocked_authentification_user, mailoutbox
    )


def test_can_add_and_see_compte_rendu_in_new_tab(live_server, page: Page, choice_js_fill, mus_contact):
    evenement = EvenementProduitFactory(etat=EvenementProduit.Etat.EN_COURS)

    contact_copy_agent = ContactAgentFactory(with_active_agent__with_groups=[settings.SSA_GROUP])
    contact_copy_structure = ContactStructureFactory(with_one_active_agent__with_groups=[settings.SSA_GROUP])

    page.goto(f"{live_server.url}{evenement.get_absolute_url()}")
    message_page = CreateMessagePage(page)
    message_page.new_compte_rendu()
    expect(page.get_by_text("Nouveau compte-rendu d'intervention")).to_be_visible()
    message_page.add_basic_message_content()
    message_page.pick_recipient(mus_contact.structure, choice_js_fill)
    message_page.pick_recipient_copy(contact_copy_agent.agent, choice_js_fill)
    message_page.pick_recipient_copy(contact_copy_structure.structure, choice_js_fill)
    message_page.submit_message()

    page.wait_for_url(f"**{evenement.get_absolute_url()}#tabpanel-messages-panel")

    assert message_page.message_sender_in_table() == "Structure Test"
    assert message_page.message_recipient_in_table() == "MUS"
    assert message_page.message_title_in_table() == "Title of the message"
    assert message_page.message_type_in_table() == "Compte-rendu d'intervention"

    message = evenement.messages.get()
    assert message.recipients_copy.all().count() == 2
    assert contact_copy_structure in message.recipients_copy.all()
    assert contact_copy_agent in message.recipients_copy.all()


def test_cant_see_drafts_from_other_users(live_server, page: Page):
    evenement_produit = EvenementProduitFactory(etat=EvenementProduit.Etat.EN_COURS)
    generic_test_cant_see_drafts_from_other_users(live_server, page, evenement_produit)


def test_message_ordering(live_server, page: Page, mocked_authentification_user):
    evenement_produit = EvenementProduitFactory(etat=EvenementProduit.Etat.EN_COURS)
    generic_test_message_ordering(live_server, page, mocked_authentification_user, evenement_produit)


def test_unread_messages_are_highlighted(live_server, page: Page, mocked_authentification_user):
    evenement_produit = EvenementProduitFactory(etat=EvenementProduit.Etat.EN_COURS)
    generic_test_unread_messages_are_highlighted(live_server, page, mocked_authentification_user, evenement_produit)


def test_can_preview_image_from_message_details(live_server, page: Page, mocked_authentification_user):
    evenement_produit = EvenementProduitFactory(etat=EvenementProduit.Etat.EN_COURS)
    generic_test_can_preview_image_from_message_details(live_server, page, evenement_produit)


def test_can_download_zip_attachments_of_message(live_server, page: Page, mocked_authentification_user):
    evenement_produit = EvenementProduitFactory(etat=EvenementProduit.Etat.EN_COURS)
    generic_test_can_download_zip_attachments_of_message(live_server, page, evenement_produit)


def test_can_update_draft_note_in_new_tab(
    live_server, page: Page, choice_js_fill, mocked_authentification_user, mailoutbox
):
    evenement_produit = EvenementProduitFactory(etat=EvenementProduit.Etat.EN_COURS)
    generic_test_can_update_draft_note_in_new_tab(
        live_server, page, mocked_authentification_user, evenement_produit, mailoutbox
    )


def test_can_update_published_note_from_another_user(live_server, page: Page, mailoutbox):
    generic_test_can_update_published_note_from_another_user(
        live_server, page, EvenementProduitFactory(etat=EvenementProduit.Etat.EN_COURS), mailoutbox
    )


def test_can_update_draft_point_situation_in_new_tab(live_server, page: Page, mocked_authentification_user, mailoutbox):
    evenement_produit = EvenementProduitFactory(etat=EvenementProduit.Etat.EN_COURS)
    generic_test_can_update_draft_point_situation_in_new_tab(
        live_server, page, mocked_authentification_user, evenement_produit, mailoutbox
    )


def test_can_update_draft_demande_intervention_in_new_tab(
    live_server, page: Page, mocked_authentification_user, mailoutbox
):
    evenement_produit = EvenementProduitFactory(etat=EvenementProduit.Etat.EN_COURS)
    generic_test_can_update_draft_point_situation_in_new_tab(
        live_server, page, mocked_authentification_user, evenement_produit, mailoutbox
    )


def test_can_send_draft_message_in_new_tab(live_server, page: Page, mocked_authentification_user, mailoutbox):
    evenement_produit = EvenementProduitFactory(etat=EvenementProduit.Etat.EN_COURS)
    generic_test_can_send_draft_message_in_new_tab(
        live_server, page, mocked_authentification_user, evenement_produit, mailoutbox
    )


def test_can_send_draft_compte_rendu(live_server, page: Page, mocked_authentification_user, mailoutbox):
    evenement_produit = EvenementProduitFactory(etat=EvenementProduit.Etat.EN_COURS)
    contact = mocked_authentification_user.agent.structure.contact_set.get()
    evenement_produit.contacts.add(contact)
    message = MessageFactory(
        content_object=evenement_produit,
        status=Message.Status.BROUILLON,
        sender=mocked_authentification_user.agent.contact_set.get(),
        message_type=Message.COMPTE_RENDU,
    )
    message.recipients.set(
        [ContactStructureFactory(structure__libelle="BAMRA"), ContactStructureFactory(structure__libelle="BEPIAS")]
    )

    page.goto(f"{live_server.url}{evenement_produit.get_absolute_url()}")
    message_page = UpdateMessagePage(page)
    message_page.open_message()
    message_page.submit_message()

    message.refresh_from_db()
    assert message.status == Message.Status.FINALISE
    assert len(mailoutbox) == 1


def test_can_only_see_own_document_types_in_message_form(live_server, page: Page, check_select_options_from_element):
    generic_test_can_only_see_own_document_types_in_message_form(
        live_server,
        page,
        check_select_options_from_element,
        EvenementProduitFactory(etat=EvenementProduit.Etat.EN_COURS),
    )


def test_can_see_and_delete_documents_from_draft_message_in_new_tab(
    live_server, page: Page, mocked_authentification_user, mailoutbox
):
    generic_test_can_see_delete_and_modify_documents_from_draft_message_in_new_tab(
        live_server,
        page,
        EvenementProduitFactory(etat=EvenementProduit.Etat.EN_COURS),
        mocked_authentification_user,
        mailoutbox,
    )


def test_handle_document_validation_error(live_server, page: Page, choice_js_fill, mocked_authentification_user):
    generic_test_handle_document_validation_error(
        live_server,
        page,
        choice_js_fill,
        EvenementProduitFactory(etat=EvenementProduit.Etat.EN_COURS),
    )


def test_only_displays_ssa_contacts(live_server, page: Page, mocked_authentification_user):
    evenement_produit = EvenementProduitFactory(etat=EvenementProduit.Etat.EN_COURS)
    generic_test_only_displays_app_contacts(live_server, page, evenement_produit, "ssa")


def test_structure_show_only_one_entry_in_select(live_server, page: Page, mocked_authentification_user):
    evenement_produit = EvenementProduitFactory(etat=EvenementProduit.Etat.EN_COURS)
    generic_test_structure_show_only_one_entry_in_select(
        live_server, page, mocked_authentification_user, evenement_produit
    )


def test_can_add_message_in_new_tab_with_documents(live_server, page: Page, choice_js_fill, mailoutbox):
    evenement_produit = EvenementProduitFactory(etat=EvenementProduit.Etat.EN_COURS)
    generic_test_can_add_message_in_new_tab_with_documents(
        live_server, page, choice_js_fill, evenement_produit, mailoutbox
    )


def test_document_removed_from_modal_after_upload_is_not_attached_to_draft(live_server, page: Page):
    generic_test_document_removed_from_modal_after_upload_is_not_attached_to_draft(
        live_server, page, EvenementProduitFactory(etat=EvenementProduit.Etat.EN_COURS)
    )


def test_can_delete_my_own_message(live_server, page: Page, mocked_authentification_user, mailoutbox):
    evenement_produit = EvenementProduitFactory(etat=EvenementProduit.Etat.EN_COURS)
    generic_test_can_delete_my_own_message(
        live_server, page, evenement_produit, mocked_authentification_user, mailoutbox
    )


def test_can_delete_my_own_draft_message(live_server, page: Page, mocked_authentification_user, mailoutbox):
    evenement_produit = EvenementProduitFactory(etat=EvenementProduit.Etat.EN_COURS)
    generic_test_can_delete_my_own_draft_message(
        live_server, page, evenement_produit, mocked_authentification_user, mailoutbox
    )


@pytest.mark.parametrize(
    "type_message", [Message.MESSAGE, Message.POINT_DE_SITUATION, Message.DEMANDE_INTERVENTION, Message.COMPTE_RENDU]
)
def test_can_reply_to_message(live_server, page: Page, choice_js_fill, type_message):
    evenement_produit = EvenementProduitFactory(etat=EvenementProduit.Etat.EN_COURS)
    generic_test_can_reply_to_message(live_server, page, choice_js_fill, evenement_produit, type_message)


def test_can_reply_all_to_message(live_server, page: Page, mocked_authentification_user):
    generic_test_can_reply_all_to_message(
        live_server, page, EvenementProduitFactory(etat=EvenementProduit.Etat.EN_COURS), mocked_authentification_user
    )


def test_contact_shorcut_excludes_agent_and_structures_in_fin_suivi(live_server, page: Page, choice_js_get_values):
    evenement_produit = EvenementProduitFactory(etat=EvenementProduit.Etat.EN_COURS)
    generic_test_contact_shorcut_excludes_agent_and_structures_in_fin_suivi(
        live_server, page, choice_js_get_values, evenement_produit
    )


def test_can_search_in_message_list(live_server, page: Page):
    evenement_produit = EvenementProduitFactory(etat=EvenementProduit.Etat.EN_COURS)
    generic_test_can_search_in_message_list(live_server, page, evenement_produit)


def test_cant_see_messages_in_internal_state(live_server, page: Page, mocked_authentification_user):
    evenement_produit = EvenementProduitFactory(etat=EvenementProduit.Etat.EN_COURS)
    generic_test_cant_see_messages_in_internal_state(live_server, page, mocked_authentification_user, evenement_produit)


@pytest.mark.django_db
def test_notify_fin_de_suivi(mailoutbox):
    evenement = EvenementProduitFactory(etat=EvenementProduit.Etat.EN_COURS)
    generic_test_notify_fin_de_suivi_exclude_inactive_users(mailoutbox, evenement)
