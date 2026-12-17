from datetime import datetime, timedelta
import re
from typing import Literal
import zipfile

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from playwright.sync_api import Page, expect
from waffle.testutils import override_flag

from core.constants import AC_STRUCTURE, MUS_STRUCTURE, RECIPIENTS_TREESELECT_FLAG
from core.factories import (
    ContactAgentFactory,
    ContactStructureFactory,
    DocumentFactory,
    MessageFactory,
    RegionFactory,
)
from core.models import Contact, Document, FinSuiviContact, Message, Structure
from core.pages import CreateMessagePage, ListOfMessagesPage, UpdateMessagePage

User = get_user_model()


def generic_test_can_add_and_see_message_without_document(live_server, page: Page, choice_js_fill, object):
    active_contact = ContactAgentFactory(
        with_active_agent__with_groups=(settings.SSA_GROUP, settings.SV_GROUP, settings.SA_GROUP)
    ).agent

    page.goto(f"{live_server.url}{object.get_absolute_url()}")
    message_page = CreateMessagePage(page)
    message_page.new_message()
    message_page.pick_recipient(active_contact, choice_js_fill)
    expect(message_page.page.get_by_text(f"Ouvrir la fiche {object.numero}", exact=True)).to_be_visible()
    expect(message_page.message_form_title).to_have_text("Nouveau message")

    message_page.message_title.fill("Title of the message")
    message_page.message_content.type("My content \n with a line return")
    message_page.submit_message()

    page.wait_for_url(f"**{object.get_absolute_url()}#tabpanel-messages-panel")

    assert message_page.message_sender_in_table() == "Structure Test"
    assert message_page.message_recipient_in_table() == str(active_contact)
    assert message_page.message_title_in_table() == "Title of the message"
    assert message_page.message_type_in_table() == "Message"

    new_page = message_page.open_message()

    expect(new_page.get_by_text("Title of the message", exact=True)).to_be_visible()
    assert "<p>My content </p><p> with a line return</p>" in new_page.content()
    assert object.messages.get().status == Message.Status.FINALISE


def generic_test_can_add_and_see_message_with_rich_text_editor(live_server, page: Page, choice_js_fill, object):
    active_contact = ContactAgentFactory(
        with_active_agent__with_groups=(settings.SSA_GROUP, settings.SV_GROUP, settings.SA_GROUP)
    ).agent

    page.goto(f"{live_server.url}{object.get_absolute_url()}")
    message_page = CreateMessagePage(page)
    message_page.new_message()
    message_page.pick_recipient(active_contact, choice_js_fill)
    expect(message_page.page.get_by_text(f"Ouvrir la fiche {object.numero}", exact=True)).to_be_visible()
    expect(message_page.message_form_title).to_have_text("Nouveau message")
    expect(
        message_page.page.locator(
            '[data-placeholder="Seront automatiquement ajoutés à votre message : vos nom et prénom, structure, informations principales de l\'évènement et le lien vers la fiche Sèves."]'
        )
    ).to_have_count(1)

    message_page.message_title.fill("Title of the message")
    message_page.page.locator(".ql-bold").click()
    message_page.message_content.type("My content \n with a line return\n")
    message_page.page.locator(".ql-color.ql-picker.ql-color-picker").click()
    message_page.page.locator(".ql-primary").nth(1).click()
    message_page.message_content.type("Text in color\n")
    message_page.page.locator(".ql-list").click()
    message_page.message_content.type("Item 1\n")
    message_page.message_content.type("Item 2\n")

    message_page.submit_message()

    page.wait_for_url(f"**{object.get_absolute_url()}#tabpanel-messages-panel")

    assert message_page.message_sender_in_table() == "Structure Test"
    assert message_page.message_recipient_in_table() == str(active_contact)
    assert message_page.message_title_in_table() == "Title of the message"
    assert message_page.message_type_in_table() == "Message"

    new_page = message_page.open_message()
    expect(new_page.get_by_text("Title of the message", exact=True)).to_be_visible()
    assert (
        '<p><strong>My content </strong></p><p> with a line return</p><p><span class="text-color-blue-france-sun-113-625">Text in color</span></p><ul><li><span class="ql-ui"></span>Item 1</li><li><span class="ql-ui"></span>Item 2</li><li><span class="ql-ui"></span><br></li></ul>'
        in new_page.content()
    )
    assert object.messages.get().status == Message.Status.FINALISE


def generic_test_can_send_draft_message_with_rich_text_editor(
    live_server, page: Page, mocked_authentification_user, object
):
    contact = mocked_authentification_user.agent.structure.contact_set.get()
    object.contacts.add(contact)
    MessageFactory(
        content_object=object,
        status=Message.Status.BROUILLON,
        sender=mocked_authentification_user.agent.contact_set.get(),
        message_type=Message.MESSAGE,
        content="<p><strong>My content </strong></p>",
    )

    page.goto(f"{live_server.url}{object.get_absolute_url()}")
    message_page = UpdateMessagePage(page, "#message-form")
    message_page.open_message()

    message_page.submit_message()
    expect(page.get_by_text("Le message a bien été ajouté.")).to_be_visible()
    new_page = message_page.open_message()
    assert "<p><strong>My content </strong></p>" in new_page.content()


def generic_test_can_update_draft_message_in_new_tab(
    live_server, page: Page, choice_js_fill, mocked_authentification_user, object, mailoutbox
):
    contact, contact_cc, contact_to_add, contact_cc_to_add = ContactAgentFactory.create_batch(
        4, with_active_agent__with_groups=(settings.SSA_GROUP, settings.SV_GROUP, settings.SA_GROUP)
    )
    message = MessageFactory(
        content_object=object,
        status=Message.Status.BROUILLON,
        sender=mocked_authentification_user.agent.contact_set.get(),
        message_type=Message.MESSAGE,
        recipients=[contact],
        recipients_copy=[contact_cc],
    )

    page.goto(f"{live_server.url}{object.get_absolute_url()}")
    message_page = UpdateMessagePage(page, "#message-form")
    message_page.open_message()

    message_page.pick_recipient(contact_to_add.agent, choice_js_fill)
    page.keyboard.press("Escape")
    message_page.pick_recipient_copy(contact_cc_to_add.agent, choice_js_fill)
    message_page.message_title.fill("Titre mis à jour")
    message_page.erase_message_content()
    message_page.message_content.type("Contenu mis à jour")
    message_page.save_as_draft_message()

    message.refresh_from_db()
    assert message.message_type == Message.MESSAGE
    assert message.recipients.count() == 2
    assert message.recipients_copy.count() == 2
    assert set(message.recipients.all()) == {contact, contact_to_add}
    assert set(message.recipients_copy.all()) == {contact_cc, contact_cc_to_add}
    assert message.status == Message.Status.BROUILLON
    assert message.title == "Titre mis à jour"
    assert message.content == "<p>Contenu mis à jour</p>"
    assert len(mailoutbox) == 0


def generic_test_cant_see_drafts_from_other_users(live_server, page: Page, object):
    contact = ContactAgentFactory(with_active_agent=True)
    MessageFactory(
        content_object=object,
        status=Message.Status.BROUILLON,
        message_type=Message.MESSAGE,
        recipients=[contact],
    )

    page.goto(f"{live_server.url}{object.get_absolute_url()}")
    message_page = UpdateMessagePage(page)
    expect(message_page.page.get_by_text("Pas de message pour le moment", exact=True)).to_be_visible()


def generic_test_can_update_draft_note_in_new_tab(
    live_server, page: Page, mocked_authentification_user, object, mailoutbox
):
    message = MessageFactory(
        content_object=object,
        status=Message.Status.BROUILLON,
        sender=mocked_authentification_user.agent.contact_set.get(),
        message_type=Message.NOTE,
    )

    page.goto(f"{live_server.url}{object.get_absolute_url()}")
    message_page = UpdateMessagePage(page, container_id="#message-form")
    message_page.open_message()

    message_page.message_title.fill("Titre mis à jour")
    message_page.erase_message_content()
    message_page.message_content.type("Contenu mis à jour")
    message_page.save_as_draft_message()

    message.refresh_from_db()
    assert message.message_type == Message.NOTE
    assert message.status == Message.Status.BROUILLON
    assert message.title == "Titre mis à jour"
    assert message.content == "<p>Contenu mis à jour</p>"
    assert len(mailoutbox) == 0


def generic_test_can_update_draft_point_situation_in_new_tab(
    live_server, page: Page, mocked_authentification_user, object, mailoutbox
):
    message = MessageFactory(
        content_object=object,
        status=Message.Status.BROUILLON,
        sender=mocked_authentification_user.agent.contact_set.get(),
        message_type=Message.POINT_DE_SITUATION,
    )

    page.goto(f"{live_server.url}{object.get_absolute_url()}")
    message_page = UpdateMessagePage(page, "#message-form")
    message_page.open_message()

    message_page.message_title.fill("Titre mis à jour")
    message_page.erase_message_content()
    message_page.message_content.type("Contenu mis à jour")
    message_page.save_as_draft_message()

    message.refresh_from_db()
    assert message.message_type == Message.POINT_DE_SITUATION
    assert message.status == Message.Status.BROUILLON
    assert message.title == "Titre mis à jour"
    assert message.content == "<p>Contenu mis à jour</p>"
    assert len(mailoutbox) == 0


def generic_test_can_update_published_note_from_another_user(live_server, page: Page, object, mailoutbox):
    sender = ContactAgentFactory(
        with_active_agent__with_groups=(settings.SSA_GROUP, settings.SV_GROUP, settings.SA_GROUP)
    )
    date_picked = timezone.make_aware(datetime(2025, 1, 1, 15, 0, 0))
    note = MessageFactory(
        content_object=object,
        sender=sender,
        message_type=Message.NOTE,
        recipients=[],
        date_picked=date_picked,
    )
    message = MessageFactory(content_object=object, message_type=Message.MESSAGE)

    page.goto(f"{live_server.url}{object.get_absolute_url()}")
    expect(page.get_by_test_id(f"message-edit-{message.pk}")).to_have_count(0)
    expect(page.locator("table.fil-de-suivi .fr-icon-edit-line[disabled]")).to_have_count(1)

    page.get_by_test_id(f"message-edit-{note.pk}").click()
    page.wait_for_url(f"**{note.get_update_url()}")

    message_page = UpdateMessagePage(page)
    expect(message_page.save_as_draft_button).to_have_count(0)
    expect(page.get_by_test_id("fildesuivi-update-cancel")).to_be_visible()
    expect(message_page.submit_button).to_have_text("Enregistrer")
    expect(message_page.message_date).to_have_value("2025-01-01T15:00")

    message_page.message_title.fill("Titre mis à jour")
    message_page.erase_message_content()
    message_page.message_content.type("Contenu mis à jour")
    message_page.submit_message()

    page.wait_for_url(f"**{object.get_absolute_url()}#tabpanel-messages-panel")
    expect(page.get_by_text("L'élément a bien été modifié.")).to_be_visible()

    note.refresh_from_db()
    assert note.message_type == Message.NOTE
    assert note.status == Message.Status.FINALISE
    assert note.title == "Titre mis à jour"
    assert note.content == "<p>Contenu mis à jour</p>"
    assert note.date_picked == date_picked
    assert note.sender == sender
    assert note.sender_structure == sender.agent.structure
    assert len(mailoutbox) == 0


def generic_test_can_update_draft_demande_intervention_in_new_tab(
    live_server, page: Page, choice_js_fill, mocked_authentification_user, object, mailoutbox
):
    contact, contact_cc, contact_to_add, contact_cc_to_add = ContactStructureFactory.create_batch(
        4, with_one_active_agent__with_groups=(settings.SSA_GROUP, settings.SV_GROUP, settings.SA_GROUP)
    )
    message = MessageFactory(
        content_object=object,
        status=Message.Status.BROUILLON,
        sender=mocked_authentification_user.agent.contact_set.get(),
        message_type=Message.DEMANDE_INTERVENTION,
        recipients=[contact],
        recipients_copy=[contact_cc],
    )

    page.goto(f"{live_server.url}{object.get_absolute_url()}")
    message_page = UpdateMessagePage(page, "#message-form")
    message_page.open_message()

    message_page.pick_recipient(contact_to_add.structure, choice_js_fill)
    page.keyboard.press("Escape")
    message_page.pick_recipient_copy(contact_cc_to_add.structure, choice_js_fill)
    message_page.message_title.fill("Titre mis à jour")
    message_page.erase_message_content()
    message_page.message_content.type("Contenu mis à jour")
    message_page.save_as_draft_message()

    message.refresh_from_db()
    assert message.message_type == Message.DEMANDE_INTERVENTION
    assert message.recipients.count() == 2
    assert message.recipients_copy.count() == 2
    assert set(message.recipients.all()) == {contact, contact_to_add}
    assert set(message.recipients_copy.all()) == {contact_cc, contact_cc_to_add}
    assert message.status == Message.Status.BROUILLON
    assert message.title == "Titre mis à jour"
    assert message.content == "<p>Contenu mis à jour</p>", f"{message.content} différent de <p>Contenu mis à jour</p>"
    assert len(mailoutbox) == 0


def generic_test_can_send_draft_message_in_new_tab(
    live_server, page: Page, mocked_authentification_user, object, mailoutbox
):
    contact = mocked_authentification_user.agent.structure.contact_set.get()
    object.contacts.add(contact)
    message = MessageFactory(
        content_object=object,
        status=Message.Status.BROUILLON,
        sender=mocked_authentification_user.agent.contact_set.get(),
        message_type=Message.MESSAGE,
    )

    page.goto(f"{live_server.url}{object.get_absolute_url()}")
    message_page = UpdateMessagePage(page, "#message-form")
    message_page.open_message()

    message_page.submit_message()
    expect(page.get_by_text("Le message a bien été ajouté.")).to_be_visible()

    message.refresh_from_db()
    assert message.status == Message.Status.FINALISE
    assert len(mailoutbox) == 1


def generic_test_can_only_see_own_document_types_in_message_form(
    live_server, page: Page, check_select_options_from_element, object
):
    page.goto(f"{live_server.url}{object.get_absolute_url()}")
    message_page = CreateMessagePage(page)
    message_page.new_message()
    message_page.open_document_modal()

    expected = [settings.SELECT_EMPTY_CHOICE, *[t.label for t in object.get_allowed_document_types()]]
    check_select_options_from_element(message_page.global_document_type_input, expected, False)

    message_page.add_basic_document(close=False)
    check_select_options_from_element(message_page.document_type_input, expected, False)


def generic_test_can_see_delete_and_modify_documents_from_draft_message_in_new_tab(
    live_server, page, object, mocked_authentification_user, mailoutbox
):
    message = MessageFactory(
        content_object=object,
        status=Message.Status.BROUILLON,
        sender=mocked_authentification_user.agent.contact_set.get(),
        message_type=Message.MESSAGE,
    )
    document_to_remove = DocumentFactory(content_object=message)
    document_to_remove_2 = DocumentFactory(content_object=message)
    document_to_keep = DocumentFactory(content_object=message)
    document_to_edit = DocumentFactory(content_object=message)

    page.goto(f"{live_server.url}{object.get_absolute_url()}")
    message_page = UpdateMessagePage(page, "#message-form")
    message_page.open_message()

    assert len(message_page.get_existing_documents_title) == 4, (
        f"Expected 4 got {len(message_page.get_existing_documents_title)}"
    )
    assert document_to_remove.nom in ".".join(message_page.get_existing_documents_title)
    assert document_to_remove_2.nom in ".".join(message_page.get_existing_documents_title)
    assert document_to_keep.nom in message_page.get_existing_documents_title
    assert document_to_edit.nom in message_page.get_existing_documents_title

    # Add new document
    message_page.add_basic_document()
    assert len(message_page.get_existing_documents_title) == 5

    # Remove previous document from the document aside
    message_page.remove_document_by_name_from_aside(document_to_remove.nom)
    assert len(message_page.get_existing_documents_title) == 4

    # Remove previous document from the document modal
    message_page.remove_document_by_name_from_modal(document_to_remove_2.nom)
    # Asserts that removed document won't be checked during form submission
    assert len(message_page.get_existing_documents_title) == 3

    # Test that adding document without validating doesn't add document
    message_page.add_basic_document(close=False)
    message_page.close_document_modal_no_validate()
    assert len(message_page.get_existing_documents_title) == 3

    # Edit document
    with message_page.modify_document_by_name(document_to_edit.nom) as accordion:
        accordion.locator('[name$="nom"]').fill(f"New {document_to_edit.nom}")
    expect(page.get_by_test_id("document-card").filter(has_text=f"New {document_to_edit.nom}")).to_have_count(1)
    message_page.submit_message()

    # Wait for the page to confirm message was sent
    expect(page.locator(".fr-alert.fr-alert--success").get_by_text("Le message a bien été ajouté.")).to_be_visible()

    message.refresh_from_db()
    document_to_edit_nom_old = document_to_edit.nom
    document_to_edit.refresh_from_db()
    assert message.status == Message.Status.FINALISE
    not_deleted = message.documents.filter(is_deleted=False).all()
    assert not_deleted.count() == 3, f"Expected 3 documents found {not_deleted.count()}"
    assert document_to_keep in not_deleted.all()
    assert document_to_remove not in not_deleted.all()
    assert document_to_remove_2 not in not_deleted.all()
    assert document_to_edit.nom == f"New {document_to_edit_nom_old}"
    assert len(mailoutbox) == 1


def generic_test_document_removed_from_modal_after_upload_is_not_attached_to_draft(live_server, page: Page, object):
    page.goto(f"{live_server.url}{object.get_absolute_url()}")
    message_page = CreateMessagePage(page)
    message_page.new_note()
    expect(message_page.page.get_by_text("Nouvelle note")).to_be_visible()
    message_page.message_title.fill("Title of the message")
    message_page.message_content.type("My content")

    message_page.add_basic_document()
    assert message_page.get_existing_documents_title == [message_page.BASIC_DOCUMENT_NAME]

    message_page.open_document_modal()
    message_page.get_accordion(message_page.BASIC_DOCUMENT_NAME).get_by_role("button", name="Supprimer").click()
    expect(message_page.get_accordion(message_page.BASIC_DOCUMENT_NAME)).to_have_count(0)
    message_page.close_document_modal_no_validate()
    expect(page.get_by_text("Aucun document ajouté", exact=True)).to_be_visible()

    message_page.save_as_draft_message()
    page.wait_for_url(f"**{object.get_absolute_url()}#tabpanel-messages-panel")

    message = Message.objects.get()
    assert message.is_draft
    assert message.documents.filter(is_deleted=False).count() == 0
    expect(page.locator("#table-sm-row-key-1 .ri-attachment-line")).to_have_count(0)

    message_page.open_message()
    expect(page.get_by_text("Aucun document ajouté", exact=True)).to_be_visible()
    assert message_page.get_existing_documents_title == []


def generic_test_handle_document_validation_error(live_server, page: Page, choice_js_fill, object):
    active_contact = ContactAgentFactory(
        with_active_agent__with_groups=(settings.SSA_GROUP, settings.SV_GROUP, settings.SA_GROUP)
    ).agent

    page.goto(f"{live_server.url}{object.get_absolute_url()}")
    message_page = CreateMessagePage(page)
    message_page.new_message()
    message_page.pick_recipient(active_contact, choice_js_fill)
    expect(message_page.message_form_title).to_have_text("Nouveau message")
    message_page.message_title.fill("Title of the message")
    message_page.message_content.type("My content \n with a line return")

    message_page.add_basic_document(close=False)
    message_page.document_type_input.select_option("Choisir dans la liste")
    message_page.validate_document_modal(expect_error=True)

    assert (
        message_page.document_type_input.evaluate("el => el.validationMessage") == "Please select an item in the list."
    )


def generic_test_only_displays_app_contacts(live_server, page: Page, record, app: Literal["sv", "ssa", "sa"]):
    ContactAgentFactory(with_active_agent__with_groups=[])
    ContactStructureFactory(with_one_active_agent__with_groups=[])
    sv_contacts = (
        ContactAgentFactory(with_active_agent__with_groups=[settings.SV_GROUP]),
        ContactStructureFactory(with_one_active_agent__with_groups=[settings.SV_GROUP]),
    )
    ssa_contacts = (
        ContactStructureFactory(with_one_active_agent__with_groups=[settings.SSA_GROUP]),
        ContactAgentFactory(with_active_agent__with_groups=[settings.SSA_GROUP]),
    )
    sa_contacts = (
        ContactStructureFactory(with_one_active_agent__with_groups=[settings.SA_GROUP]),
        ContactAgentFactory(with_active_agent__with_groups=[settings.SA_GROUP]),
    )

    match app:
        case "sv":
            present = sv_contacts
            absent = ssa_contacts + sa_contacts
        case "ssa":
            present = ssa_contacts
            absent = sv_contacts + sa_contacts
        case "sa":
            present = sa_contacts
            absent = sv_contacts + ssa_contacts

    page.goto(f"{live_server.url}{record.get_absolute_url()}")
    message_page = CreateMessagePage(page)
    message_page.new_message()

    dropdown_items = {item.inner_text() for item in message_page.recipents_dropdown_items.all()}

    # Assert all of the expected items are there
    assert {contact.display_with_agent_unit for contact in present} <= dropdown_items
    # Assert none of the unexpected items are there
    assert dropdown_items - {contact.display_with_agent_unit for contact in absent} == dropdown_items


def generic_test_structure_show_only_one_entry_in_select(live_server, page: Page, mocked_authentification_user, record):
    user = mocked_authentification_user
    Contact.objects.filter(email="service_account@seves.com").delete()
    contact_structure = ContactStructureFactory()
    agent_1 = ContactAgentFactory(
        agent__structure=contact_structure.structure,
        with_active_agent__with_groups=(settings.SSA_GROUP, settings.SV_GROUP, settings.SA_GROUP),
    )
    agent_2 = ContactAgentFactory(
        agent__structure=contact_structure.structure,
        with_active_agent__with_groups=(settings.SSA_GROUP, settings.SV_GROUP, settings.SA_GROUP),
    )

    page.goto(f"{live_server.url}{record.get_absolute_url()}")
    message_page = CreateMessagePage(page)
    message_page.new_message()

    dropdown_items = [item.inner_text() for item in message_page.recipents_dropdown_items.all()]
    expected = sorted(
        [
            str(contact_structure),
            agent_1.display_with_agent_unit,
            agent_2.display_with_agent_unit,
            user.agent.contact_set.get().display_with_agent_unit,
            str(user.agent.structure.contact_set.get()),
        ]
    )
    assert sorted(dropdown_items) == expected, f"Got {dropdown_items}, expected {expected}"


def generic_test_can_add_and_see_message_in_new_tab_without_document(
    live_server, page: Page, choice_js_fill, object, mocked_authentification_user
):
    active_contact = ContactAgentFactory(
        with_active_agent__with_groups=(settings.SSA_GROUP, settings.SV_GROUP, settings.SA_GROUP)
    ).agent

    page.goto(f"{live_server.url}{object.get_absolute_url()}")
    message_page = CreateMessagePage(page, container_id="#message-form")
    message_page.new_message()
    message_page.add_basic_message(active_contact, choice_js_fill)
    message_page.submit_message()

    page.wait_for_url(f"**{object.get_absolute_url()}#tabpanel-messages-panel")

    assert message_page.message_sender_in_table() == "Structure Test"
    assert message_page.message_recipient_in_table() == str(active_contact)
    assert message_page.message_title_in_table() == "Title of the message"
    assert message_page.message_type_in_table() == "Message"

    new_page = message_page.open_message()

    expect(new_page.get_by_text("Title of the message", exact=True)).to_be_visible()
    expect(new_page.get_by_text("My content with a line return")).to_be_visible()
    expect(
        new_page.get_by_text(
            f"De : {mocked_authentification_user.agent.contact_set.get().display_with_agent_unit}", exact=True
        )
    ).to_be_visible()
    expect(
        new_page.get_by_text(f"À : {active_contact.contact_set.get().display_with_agent_unit}", exact=True)
    ).to_be_visible()
    expect(new_page.get_by_text("Aucun document ajouté", exact=True)).to_be_visible()


def generic_test_can_add_see_message_in_new_tab_without_document_in_draft(
    live_server, page: Page, choice_js_fill, object
):
    active_contact = ContactAgentFactory(
        with_active_agent__with_groups=(settings.SSA_GROUP, settings.SV_GROUP, settings.SA_GROUP)
    ).agent

    page.goto(f"{live_server.url}{object.get_absolute_url()}")
    message_page = CreateMessagePage(page, container_id="#message-form")
    message_page.new_message()
    message_page.add_basic_message(active_contact, choice_js_fill)
    message_page.save_as_draft_message()
    page.wait_for_url(f"**{object.get_absolute_url()}#tabpanel-messages-panel")

    message = Message.objects.get()
    assert message.is_draft
    assert message_page.message_type_in_table() == "Message [BROUILLON]"


def generic_test_can_add_and_see_note_in_new_tab_without_document(live_server, page: Page, object):
    page.goto(f"{live_server.url}{object.get_absolute_url()}")
    message_page = CreateMessagePage(page, container_id="#message-form")
    message_page.new_note()
    expect(message_page.page.get_by_text("Nouvelle note")).to_be_visible()
    expect(message_page.submit_button).to_have_text("Publier")

    expect(
        message_page.page.locator(
            '[data-placeholder="Seront automatiquement ajoutés à votre message : vos nom et prénom, structure, informations principales de l\'évènement et le lien vers la fiche Sèves."]'
        )
    ).to_have_count(0)
    message_page.message_title.fill("Title of the message")
    message_page.message_content.type("My content \n with a line return")
    message_page.submit_message()

    page.wait_for_url(f"**{object.get_absolute_url()}#tabpanel-messages-panel")

    assert message_page.message_sender_in_table() == "Structure Test"
    assert message_page.message_recipient_in_table() == "Pas de destinataire"
    assert message_page.message_title_in_table() == "Title of the message"
    assert message_page.message_type_in_table() == "Note"

    new_page = message_page.open_message()

    expect(new_page.get_by_text("Title of the message", exact=True)).to_be_visible()
    expect(new_page.get_by_text("My content with a line return")).to_be_visible()
    expect(new_page.get_by_text("Aucun document ajouté", exact=True)).to_be_visible()


def generic_test_can_add_and_see_note_with_content_pasted_from_email(live_server, page: Page, object):
    page.goto(f"{live_server.url}{object.get_absolute_url()}")
    message_page = CreateMessagePage(page, container_id="#message-form")
    message_page.new_note()
    expect(message_page.page.get_by_text("Nouvelle note")).to_be_visible()

    message_page.message_title.fill("Title of the message")
    message_page.paste_html_in_message_content(
        "<table><tr><td>"
        '<p><span style="color: rgba(0, 0, 0, 0.87)">Bonjour,</span></p>'
        '<p>Contactez <a href="mailto:test@example.com">test@example.com</a></p>'
        "</td></tr></table>"
        "<blockquote>Message d'origine</blockquote>"
    )
    message_page.submit_message()

    page.wait_for_url(f"**{object.get_absolute_url()}#tabpanel-messages-panel")
    assert object.messages.get().content == "<p>Bonjour,</p><p>Contactez test@example.com</p><p>Message d'origine</p>"

    new_page = message_page.open_message()
    expect(new_page.get_by_text("Contactez test@example.com")).to_be_visible()
    expect(new_page.get_by_text("Message d'origine")).to_be_visible()


def generic_test_can_add_and_see_note_in_new_tab_with_specific_date(live_server, page: Page, object):
    page.goto(f"{live_server.url}{object.get_absolute_url()}")
    message_page = CreateMessagePage(page, container_id="#message-form")
    message_page.new_note()
    expect(message_page.page.get_by_text("Nouvelle note")).to_be_visible()

    message_page.message_title.fill("Title of the message")
    message_page.message_date.fill("2026-02-02T11:33")
    message_page.message_content.type("My content \n with a line return")
    message_page.submit_message()

    page.wait_for_url(f"**{object.get_absolute_url()}#tabpanel-messages-panel")

    assert message_page.message_date_in_table() == "2 février 2026 11:33"
    assert message_page.message_sender_in_table() == "Structure Test"
    assert message_page.message_recipient_in_table() == "Pas de destinataire"
    assert message_page.message_title_in_table() == "Title of the message"
    assert message_page.message_type_in_table() == "Note"

    new_page = message_page.open_message()

    expect(new_page.get_by_text("Title of the message", exact=True)).to_be_visible()
    expect(new_page.get_by_text("2 février 2026 11:33", exact=True)).to_be_visible()
    expect(new_page.get_by_text("My content with a line return")).to_be_visible()
    expect(new_page.get_by_text("Aucun document ajouté", exact=True)).to_be_visible()

    message = Message.objects.get()
    assert message.date_picked.strftime("%Y-%m-%dT%H:%M") == "2026-02-02T10:33"


def generic_test_can_add_and_see_demande_intervention_in_new_tab_without_document(
    live_server, page: Page, choice_js_fill, object, mocked_authentification_user, mailoutbox
):
    structure, _ = Structure.objects.get_or_create(niveau1=AC_STRUCTURE, niveau2=MUS_STRUCTURE, libelle=MUS_STRUCTURE)
    ContactStructureFactory(structure=structure)
    agent = mocked_authentification_user.agent
    agent.structure = structure
    agent.save()
    groups = (settings.SSA_GROUP, settings.SV_GROUP, settings.SA_GROUP)
    contact = ContactStructureFactory(structure__libelle="Foo", with_one_active_agent__with_groups=groups)
    contact_cc = ContactStructureFactory(structure__libelle="Bar", with_one_active_agent__with_groups=groups)
    contact_cc_agent = ContactAgentFactory(
        with_active_agent__with_groups=(settings.SSA_GROUP, settings.SV_GROUP, settings.SA_GROUP)
    )
    page.goto(f"{live_server.url}{object.get_absolute_url()}")
    message_page = CreateMessagePage(page, container_id="#message-form")
    message_page.new_demande_intervention()
    message_page.pick_recipient(contact.structure, choice_js_fill)
    page.keyboard.press("Escape")
    message_page.pick_recipient_copy(contact_cc.structure, choice_js_fill)
    message_page.pick_recipient_copy(contact_cc_agent.agent, choice_js_fill)
    message_page.save_as_draft_message()

    expect(message_page.page.get_by_text("Nouvelle demande d'intervention")).to_be_visible()

    message_page.message_title.fill("Title of the message")
    message_page.message_content.type("My content \n with a line return")
    message_page.submit_message()

    page.wait_for_url(f"**{object.get_absolute_url()}#tabpanel-messages-panel")

    assert message_page.message_sender_in_table() == "MUS"
    assert message_page.message_recipient_in_table() == str(contact.structure)
    assert message_page.message_title_in_table() == "Title of the message"
    assert message_page.message_type_in_table() == "Demande d'intervention"

    new_page = message_page.open_message()

    expect(new_page.get_by_text("Title of the message", exact=True)).to_be_visible()
    expect(new_page.get_by_text("My content with a line return")).to_be_visible()
    expect(new_page.get_by_text("Aucun document ajouté", exact=True)).to_be_visible()
    expect(
        new_page.get_by_text(
            f"De : {mocked_authentification_user.agent.contact_set.get().display_with_agent_unit}", exact=True
        )
    ).to_be_visible()
    expect(new_page.get_by_text(f"À : {contact.display_with_agent_unit}", exact=True)).to_be_visible()
    expect(
        new_page.get_by_text(
            f"CC : {contact_cc.display_with_agent_unit}, {contact_cc_agent.display_with_agent_unit}", exact=True
        )
    ).to_be_visible()

    assert len(mailoutbox) == 1
    mail = mailoutbox[0]
    assert "Title of the message" in mail.body
    assert set(mail.to) == {contact.email}
    assert set(mail.cc) == {contact_cc.email, contact_cc_agent.email}


def generic_test_can_add_and_see_point_de_situation_in_new_tab_without_document(live_server, page: Page, object):
    page.goto(f"{live_server.url}{object.get_absolute_url()}")
    message_page = CreateMessagePage(page, container_id="#message-form")
    message_page.new_point_de_situation()
    expect(message_page.page.get_by_text("Nouveau point de situation")).to_be_visible()

    message_page.message_title.fill("Title of the message")
    message_page.message_content.type("My content \n with a line return")
    message_page.submit_message()

    page.wait_for_url(f"**{object.get_absolute_url()}#tabpanel-messages-panel")

    assert message_page.message_sender_in_table() == "Structure Test"
    assert message_page.message_recipient_in_table() == "Pas de destinataire"
    assert message_page.message_title_in_table() == "Title of the message"
    assert message_page.message_type_in_table() == "Point de situation"

    new_page = message_page.open_message()

    expect(new_page.get_by_text("Title of the message", exact=True)).to_be_visible()
    expect(new_page.get_by_text("My content with a line return")).to_be_visible()
    expect(new_page.get_by_text("Aucun document ajouté", exact=True)).to_be_visible()


def generic_test_can_add_message_in_new_tab_with_documents(live_server, page: Page, choice_js_fill, object, mailoutbox):
    active_contact = ContactAgentFactory(
        with_active_agent__with_groups=(settings.SSA_GROUP, settings.SV_GROUP, settings.SA_GROUP)
    ).agent

    page.goto(f"{live_server.url}{object.get_absolute_url()}")
    message_page = CreateMessagePage(page, container_id="#message-form")
    message_page.new_message()
    message_page.add_basic_message(active_contact, choice_js_fill)
    message_page.add_basic_document()
    assert len(message_page.get_existing_documents_title) == 1

    message_page.add_basic_document(suffix=" numero 2")
    message_page.add_basic_document(suffix=" numero 3")
    assert len(message_page.get_existing_documents_title) == 3

    message_page.remove_document_by_name_from_aside("Mon document numero 2")
    assert len(message_page.get_existing_documents_title) == 2

    message_page.submit_message()

    page.wait_for_url(f"**{object.get_absolute_url()}#tabpanel-messages-panel")

    assert message_page.message_sender_in_table() == "Structure Test"
    message = Message.objects.get()
    not_deleted = message.documents.filter(is_deleted=False)
    assert not_deleted.count() == 2
    assert {d.nom for d in not_deleted.all()} == {"Mon document", "Mon document numero 3"}

    assert len(mailoutbox) == 1
    mail = mailoutbox[0]
    assert "Documents déposés sur Sèves en pièce jointe de ce message" in mail.body
    assert "Mon document numero 3 (Autre document)" in mail.body
    assert "Mon document (Autre document)" in mail.body
    assert "Mon document numero 2" not in mail.body


def generic_test_can_delete_my_own_message(live_server, page: Page, object, mocked_authentification_user, mailoutbox):
    assert Message.objects.count() == 0
    assert Message._base_manager.count() == 0

    message = MessageFactory(
        content_object=object, title="Mon titre", sender=mocked_authentification_user.agent.contact_set.get()
    )

    page.goto(f"{live_server.url}{object.get_absolute_url()}")
    message_page = CreateMessagePage(page)

    assert message_page.message_title_in_table() == message.title

    message_page.delete_message()
    assert Message.objects.filter(is_deleted=False).count() == 0
    assert Message._base_manager.count() == 1

    assert len(mailoutbox) == 1
    mail = mailoutbox[0]
    assert "Suppression d’un élément du fil de suivi" in mail.subject
    assert "a été supprimé." in mail.body


def generic_test_can_delete_my_own_draft_message(
    live_server, page: Page, object, mocked_authentification_user, mailoutbox
):
    assert Message.objects.count() == 0
    assert Message._base_manager.count() == 0

    message = MessageFactory(
        content_object=object,
        sender=mocked_authentification_user.agent.contact_set.get(),
        status=Message.Status.BROUILLON,
        title="Short title",
    )

    page.goto(f"{live_server.url}{object.get_absolute_url()}")
    message_page = CreateMessagePage(page)

    assert message_page.message_title_in_table() == f"[BROUILLON] {message.title}"

    message_page.delete_message()
    assert Message.objects.filter(is_deleted=False).count() == 0
    assert Message._base_manager.count() == 1

    assert len(mailoutbox) == 0


def generic_test_can_reply_to_message(live_server, page: Page, choice_js_fill, object, type_message):
    contact = ContactAgentFactory(
        with_active_agent__with_groups=(settings.SSA_GROUP, settings.SV_GROUP, settings.SA_GROUP)
    )
    sender = ContactAgentFactory(
        with_active_agent__with_groups=(settings.SSA_GROUP, settings.SV_GROUP, settings.SA_GROUP)
    )
    message = MessageFactory(content_object=object, message_type=type_message, sender=sender)
    contact_sender_structure = ContactStructureFactory(structure=message.sender_structure)

    page.goto(f"{live_server.url}{message.get_absolute_url()}")
    message_page = CreateMessagePage(page, container_id="#message-form")
    message_page.page.get_by_text("Répondre", exact=True).click()

    assert message_page.message_title.input_value() == f"{settings.REPLY_PREFIX} {message.title}"
    assert message_page.message_content.inner_text().replace("\n", "") == message.get_reply_intro_text().replace(
        "\n", ""
    )

    message_page.erase_message_content()
    message_page.message_content.type("Ma réponse")
    message_page.pick_recipient_copy(contact.agent, choice_js_fill)
    message_page.submit_message()

    assert Message.objects.count() == 2
    reply = Message.objects.first()

    expected_title = f"{settings.REPLY_PREFIX} {message.title}"
    expected_content = "<p>Ma réponse</p>"
    expected_recipients = [contact_sender_structure]

    assert reply.title == expected_title, f"{reply.title=!r} != {expected_title=!r}"
    assert reply.content == expected_content, f"{reply.content=!r} != {expected_content=!r}"
    assert list(reply.recipients.all()) == expected_recipients, (
        f"{list(reply.recipients.all())=!r} != {expected_recipients=!r}"
    )
    recipients = reply.recipients_copy.all()
    assert len(recipients) == 2
    assert contact in recipients
    assert sender in recipients


def generic_test_can_reply_all_to_message(live_server, page: Page, object, mocked_authentification_user):
    groups = (settings.SSA_GROUP, settings.SV_GROUP, settings.SA_GROUP)
    sender = ContactAgentFactory(with_active_agent__with_groups=groups)
    recipient_agent = ContactAgentFactory(with_active_agent__with_groups=groups)
    recipient_structure = ContactStructureFactory(structure=recipient_agent.agent.structure)
    copy_agent = ContactAgentFactory(with_active_agent__with_groups=groups)
    message = MessageFactory(
        content_object=object,
        message_type=Message.MESSAGE,
        sender=sender,
        recipients=[recipient_structure, recipient_agent, mocked_authentification_user.agent.contact_set.get()],
        recipients_copy=[copy_agent],
    )
    sender_structure = ContactStructureFactory(structure=message.sender_structure)

    page.goto(f"{live_server.url}{message.get_absolute_url()}")
    page.get_by_title("Autres options de réponse").click()
    page.get_by_role("link", name="Répondre à tous").click()
    page.wait_for_url("**/message-add/**")
    CreateMessagePage(page, container_id="#message-form").submit_message()
    page.wait_for_url(f"**{object.get_absolute_url()}**")

    reply = Message.objects.exclude(pk=message.pk).get()
    assert set(reply.recipients.all()) == {sender_structure, recipient_structure, recipient_agent}
    assert set(reply.recipients_copy.all()) == {sender, copy_agent}


def generic_test_contact_shorcut_excludes_agent_and_structures_in_fin_suivi(
    live_server, page: Page, choice_js_get_values, object
):
    contact_structure = ContactStructureFactory()
    contact_agent = ContactAgentFactory(
        agent__structure=contact_structure.structure,
        with_active_agent__with_groups=(settings.SSA_GROUP, settings.SV_GROUP, settings.SA_GROUP),
    )
    other_contact_structure = ContactStructureFactory()
    other_contact_agent = ContactAgentFactory(
        agent__structure=other_contact_structure.structure,
        with_active_agent__with_groups=(settings.SSA_GROUP, settings.SV_GROUP, settings.SA_GROUP),
    )
    object.contacts.add(contact_structure, contact_agent, other_contact_structure, other_contact_agent)

    page.goto(f"{live_server.url}{object.get_absolute_url()}")
    message_page = CreateMessagePage(page, container_id="#message-form")
    message_page.new_message()
    message_page.page.wait_for_url("**/message-add/**")

    message_page.page.locator(".destinataires-contacts-shortcut").click()
    expected = {
        contact_agent.display_with_agent_unit,
        contact_structure.display_with_agent_unit,
        other_contact_structure.display_with_agent_unit,
        other_contact_agent.display_with_agent_unit,
    }
    locator = "#id_recipients"
    assert set(choice_js_get_values(page, locator, delete_remove_link=True)) == expected, (
        f"Got {set(choice_js_get_values(page, locator, delete_remove_link=True))}"
    )

    FinSuiviContact.objects.create(
        content_object=object,
        contact=contact_structure,
    )

    message_page.page.reload()
    message_page.page.locator(".destinataires-contacts-shortcut").click()
    expected = {
        other_contact_structure.display_with_agent_unit,
        other_contact_agent.display_with_agent_unit,
    }
    assert set(choice_js_get_values(page, locator, delete_remove_link=True)) == expected, (
        f"Got {set(choice_js_get_values(page, locator, delete_remove_link=True))}"
    )


def generic_test_can_search_in_message_list(live_server, page: Page, object):
    params = {"content_object": object, "message_type": Message.MESSAGE}

    agent_prenom = ContactAgentFactory(agent__prenom="Ma phrase")
    agent_nom = ContactAgentFactory(agent__prenom="Ma phrase")
    structure = ContactStructureFactory(structure__libelle="Ma phrase")

    expected_messages = [
        MessageFactory(title="Ma phrase", **params),
        MessageFactory(content="Ma phrase", **params),
        MessageFactory(sender__agent__prenom="Ma phrase", **params),
        MessageFactory(sender__agent__nom="Ma phrase", **params),
        MessageFactory(sender__agent__structure__libelle="Ma phrase", **params),
        MessageFactory(recipients=[agent_prenom], **params),
        MessageFactory(recipients=[agent_nom], **params),
        MessageFactory(recipients=[structure], **params),
        MessageFactory(recipients_copy=[agent_prenom], **params),
        MessageFactory(recipients_copy=[agent_nom], **params),
        MessageFactory(recipients_copy=[structure], **params),
    ]

    not_expected_1 = MessageFactory(**params)
    not_expected_2 = MessageFactory(**params)
    not_expected_3 = MessageFactory(**params)

    message = MessageFactory(**params)
    DocumentFactory(nom="Ma phrase", description="", content_object=message, is_infected=False)
    expected_messages.append(message)

    message = MessageFactory(**params)
    DocumentFactory(description="Ma phrase", content_object=message, is_infected=False)
    expected_messages.append(message)

    page.goto(f"{live_server.url}{object.get_absolute_url()}")
    message_page = CreateMessagePage(page)
    message_page.search_in_message_list("Ma phrase")

    expect(message_page.page.locator("#tabpanel-messages-panel").get_by_text("13 messages trouvés")).to_be_visible()

    for message in expected_messages:
        expect(
            message_page.page.locator("#tabpanel-messages-panel .fr-cell--multiline").get_by_text(message.title[:25])
        ).to_be_visible()

    expect(
        message_page.page.locator("#tabpanel-messages-panel .fr-cell--multiline").get_by_text(not_expected_1.title[:25])
    ).not_to_be_visible()
    expect(
        message_page.page.locator("#tabpanel-messages-panel .fr-cell--multiline").get_by_text(not_expected_2.title[:25])
    ).not_to_be_visible()
    expect(
        message_page.page.locator("#tabpanel-messages-panel .fr-cell--multiline").get_by_text(not_expected_3.title[:25])
    ).not_to_be_visible()

    message_page.page.locator("#tabpanel-messages-panel").get_by_text("Effacer la recherche").click()
    expect(
        message_page.page.locator("#tabpanel-messages-panel .cell-link").get_by_text("Message", exact=True)
    ).to_have_count(16)


def generic_test_cant_see_messages_in_internal_state(live_server, page: Page, mocked_authentification_user, obj):
    params = {
        "content_object": obj,
        "message_type": Message.MESSAGE,
        "sender": mocked_authentification_user.agent.contact_set.get(),
    }
    msg1 = MessageFactory(status=Message.Status.AVANT_SAUVEGARDE, **params)
    msg2 = MessageFactory(status=Message.Status.BROUILLON, **params)
    msg3 = MessageFactory(status=Message.Status.FINALISE, **params)

    page.goto(f"{live_server.url}{obj.get_absolute_url()}#tabpanel-messages-panel")
    obj.refresh_from_db()
    assert obj.messages.get_base_queryset().count() == 3
    expect(page.locator("#tabpanel-messages-panel")).not_to_contain_text(msg1.title, use_inner_text=True)
    expect(page.locator("#tabpanel-messages-panel")).to_contain_text(msg2.title, use_inner_text=True)
    expect(page.locator("#tabpanel-messages-panel")).to_contain_text(msg3.title, use_inner_text=True)


def generic_test_message_ordering(live_server, page: Page, mocked_authentification_user, object):
    sender = mocked_authentification_user.agent.contact_set.get()
    common_kwargs = {"content_object": object, "sender": sender}
    finalise_oldest = MessageFactory(
        title="finalisé le plus ancien",
        status=Message.Status.FINALISE,
        **common_kwargs,
    )
    Message.objects.filter(pk=finalise_oldest.pk).update(
        date_publication=timezone.make_aware(datetime(2025, 1, 1, 10, 0, 0))
    )
    brouillon_older = MessageFactory(
        title="Brouillon ancien",
        status=Message.Status.BROUILLON,
        **common_kwargs,
    )
    Message.objects.filter(pk=brouillon_older.pk).update(
        date_creation=timezone.make_aware(datetime(2025, 2, 1, 10, 0, 0))
    )
    finalise_recent = MessageFactory(
        title="finalisé récent",
        status=Message.Status.FINALISE,
        **common_kwargs,
    )
    Message.objects.filter(pk=finalise_recent.pk).update(
        date_publication=timezone.make_aware(datetime(2025, 3, 1, 10, 0, 0))
    )
    brouillon_newest = MessageFactory(
        title="Brouillon le plus récent",
        status=Message.Status.BROUILLON,
        date_creation=timezone.make_aware(datetime(2025, 4, 1, 10, 0, 0)),
        **common_kwargs,
    )
    Message.objects.filter(pk=brouillon_newest.pk).update(
        date_creation=timezone.make_aware(datetime(2025, 4, 1, 10, 0, 0))
    )
    finalise_newest = MessageFactory(
        title="finalisé le plus récent",
        status=Message.Status.FINALISE,
        **common_kwargs,
    )
    Message.objects.filter(pk=finalise_newest.pk).update(
        date_publication=timezone.make_aware(datetime(2025, 5, 1, 10, 0, 0))
    )
    old_draft_updated_recently = MessageFactory(
        title="Brouillon ancien mis à jour",
        status=Message.Status.BROUILLON,
        last_updated=timezone.now(),
        **common_kwargs,
    )
    Message.objects.filter(pk=finalise_newest.pk).update(
        date_creation=timezone.make_aware(datetime(2024, 2, 1, 10, 0, 0))
    )
    old_draft_recently_published = MessageFactory(
        title="Brouillon ancien mais envoyé récemment",
        status=Message.Status.FINALISE,
        date_publication=timezone.now(),
        **common_kwargs,
    )
    Message.objects.filter(pk=old_draft_recently_published.pk).update(
        date_creation=timezone.make_aware(datetime(2024, 2, 1, 10, 0, 0))
    )
    note_with_specific_picked_date = MessageFactory(
        title="Note avec une date choisie à la main dans l'interface",
        message_type=Message.NOTE,
        date_picked=timezone.make_aware(datetime(2025, 1, 1, 15, 0, 0)),
        status=Message.Status.FINALISE,
        **common_kwargs,
    )

    page.goto(f"{live_server.url}{object.get_absolute_url()}")
    message_page = ListOfMessagesPage(page)

    assert message_page.message_title_in_table(1) == f"[BROUILLON] {old_draft_updated_recently.title}"
    assert message_page.message_title_in_table(2) == f"[BROUILLON] {brouillon_newest.title}"
    assert message_page.message_title_in_table(3) == f"[BROUILLON] {brouillon_older.title}"
    assert message_page.message_title_in_table(4) == old_draft_recently_published.title
    assert message_page.message_title_in_table(5) == finalise_newest.title
    assert message_page.message_title_in_table(6) == finalise_recent.title
    assert message_page.message_title_in_table(7) == note_with_specific_picked_date.title
    assert message_page.message_title_in_table(8) == finalise_oldest.title


def generic_test_unread_messages_are_highlighted(live_server, page: Page, mocked_authentification_user, object):
    own_message = MessageFactory(
        content_object=object,
        message_type=Message.MESSAGE,
        sender=mocked_authentification_user.agent.contact_set.get(),
    )
    Message.objects.filter(pk=own_message.pk).update(date_publication=timezone.now() - timedelta(hours=1))
    MessageFactory(content_object=object, message_type=Message.MESSAGE)

    page.goto(f"{live_server.url}{object.get_absolute_url()}")
    unread_row = page.locator("#table-sm-row-key-1")
    expect(unread_row).to_have_class(re.compile("message-unread"))
    expect(unread_row.locator("td:nth-child(4) a")).to_have_css("font-weight", "700")
    expect(page.locator("#table-sm-row-key-2")).not_to_have_class(re.compile("message-unread"))

    new_page = ListOfMessagesPage(page).open_message(1)
    new_page.wait_for_load_state()
    expect(unread_row).not_to_have_class(re.compile("message-unread"))

    page.reload()
    expect(page.locator(".message-unread")).to_have_count(0)


def generic_test_can_preview_image_from_message_details(live_server, page: Page, target_object):
    path = settings.BASE_DIR / "static/images/marianne.png"
    file = SimpleUploadedFile(
        name="test.png",
        content=path.read_bytes(),
        content_type="image/png",
    )
    infected_file = SimpleUploadedFile(
        name="virus.png",
        content=path.read_bytes(),
        content_type="image/png",
    )
    message = MessageFactory(content_object=target_object)
    DocumentFactory(content_object=message, is_infected=False, file=file)
    document = DocumentFactory(content_object=message, file=infected_file)
    Document.objects.filter(id=document.id).update(is_infected=True)

    page.goto(f"{live_server.url}{target_object.get_absolute_url()}")
    message_page = ListOfMessagesPage(page)
    page.locator("#tabpanel-messages").click()
    new_page = message_page.open_message()

    new_page.locator(".fr-icon-eye-line").first.click()
    img = new_page.locator('img[src*="_test.png"]')
    expect(img).to_be_visible()
    expect(page.locator("html")).not_to_contain_text("virus.png")


def generic_test_can_download_zip_attachments_of_message(live_server, page: Page, object):
    message = MessageFactory(content_object=object)
    expected_1 = DocumentFactory(content_object=message)
    expected_2 = DocumentFactory(content_object=message)
    _not_expected_1 = DocumentFactory(content_object=MessageFactory(content_object=object))
    _not_expected_2 = DocumentFactory(content_object=object)
    _not_expected_3 = DocumentFactory(content_object=message, is_deleted=True)
    not_expected_4 = DocumentFactory(content_object=message)
    Document.objects.filter(pk=not_expected_4.pk).update(is_infected=True)

    page.goto(f"{live_server.url}{message.get_absolute_url()}")

    with page.expect_download() as download_info:
        page.get_by_role("button", name="Télécharger les pièces jointes (zip)").click()

    download = download_info.value
    assert download.suggested_filename.endswith(".zip") is True
    download_path = download.path()
    with zipfile.ZipFile(download_path, "r") as z:
        files = z.namelist()
        expected = [expected_1.file.name, expected_2.file.name]
        expected = sorted([e.replace("documents/", "") for e in expected])
        assert sorted(files) == expected, f"Expected {expected} and got {files}"


def generic_test_can_add_all_structures_of_a_region_at_once(live_server, page: Page, object):
    app_groups = (settings.SSA_GROUP, settings.SV_GROUP, settings.SA_GROUP)
    region = RegionFactory(nom="Normandie")
    other_region = RegionFactory(nom="Bretagne")
    in_region = [
        ContactStructureFactory(
            structure__libelle=libelle,
            structure__region=region,
            structure__departement=None,
            with_one_active_agent__with_groups=app_groups,
        )
        for libelle in ("DDPP du Calvados", "DDPP de l'Orne", "DRAAF Normandie")
    ]
    out_of_region = ContactStructureFactory(
        structure__libelle="DDPP du Finistère",
        structure__region=other_region,
        structure__departement=None,
        with_one_active_agent__with_groups=app_groups,
    )

    with override_flag(RECIPIENTS_TREESELECT_FLAG, active=True):
        page.goto(f"{live_server.url}{object.get_absolute_url()}")
        message_page = CreateMessagePage(page)
        message_page.new_message()

        treeselect = message_page.recipients_treeselect
        treeselect.check_option("Services déconcentrés", region.nom, close_after=False)
        for contact in in_region:
            expect(treeselect.selected_tags.filter(has_text=contact.display_with_agent_unit)).to_have_count(1)
        expect(treeselect.selected_tags.filter(has_text=out_of_region.display_with_agent_unit)).to_have_count(0)
        treeselect.close_treeselect()

        message_page.add_basic_message_content()
        message_page.submit_message()

        page.wait_for_url(f"**{object.get_absolute_url()}#tabpanel-messages-panel")

    message = object.messages.get()
    assert set(message.recipients.all()) == set(in_region)
