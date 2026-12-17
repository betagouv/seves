from abc import ABC, abstractmethod
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

from django.conf import settings
from playwright.sync_api import Locator, Page, expect
import pytest

from core.models import Agent, Structure
from core.tests.pages import TreeselectPage, playwright_repeatable


class BaseDocumentPage(ABC):
    BASIC_DOCUMENT_NAME = "Mon document"

    def __init__(self, page: Page):
        self.page = page

    @property
    def document_modal(self):
        return self.page.locator("#document-modal")

    @property
    def global_document_type_input(self):
        return self.page.locator("#document-upload-type-all")

    @property
    def document_type_input(self):
        return self.page.locator('[name$="document_type"]')

    @property
    def get_existing_documents_title(self):
        cards = (
            self.page.get_by_test_id("document-card").get_by_test_id("document-card-title").filter(visible=True).all()
        )

        return [c.inner_text() for c in cards]

    @property
    def modal_submit_btn(self):
        return self.page.locator("#document-modal").get_by_test_id("document-submit-btn")

    def open_document_modal(self):
        if self.document_modal.is_hidden():
            self.page.get_by_test_id("add-document-btn").click()
            expect(self.document_modal).to_be_visible()

    def validate_document_modal(self, *, expect_error=False):
        if self.document_modal.is_visible():
            self.modal_submit_btn.click()
            if expect_error:
                expect(self.document_modal).to_contain_text(
                    "Le formulaire contient des erreurs. Vous pouvez consulter ci-dessous les fichiers problématiques "
                    "(intitulé en rouge) avant de réessayer.",
                    use_inner_text=True,
                )
            else:
                expect(self.document_modal).not_to_be_visible()
        elif expect_error:
            pytest.fail("Modal is expected to generate an error but it is already closed")

    def close_document_modal_no_validate(self):
        if self.document_modal.is_visible():
            self.page.locator("#document-modal").get_by_role("button", name="Fermer").click()
            expect(self.document_modal).not_to_be_visible()

    def set_global_document_type(self, select_option: str):
        self.page.locator("#document-upload-type-all").locator("visible=true").select_option(select_option)

    def set_input_file(self, document: str | Path):
        document = Path(document).resolve()
        self.page.get_by_test_id("filechooser-link").set_input_files(document)
        # There's a bug in Chrome where the event is never dispatched again if the field is not reset
        self.page.get_by_test_id("filechooser-link").set_input_files([])

    def add_basic_document(
        self, suffix="", *, close=True, document: Path | str | None = None, document_type="Autre document"
    ):
        self.open_document_modal()

        # Open file chooser and select file
        self.set_global_document_type(document_type)

        document = Path(document or settings.BASE_DIR / "static/images/login.jpeg").resolve()
        document_name = document.name
        self.set_input_file(document)

        # Open modification accordion
        accordion = self.page.locator(".fr-accordion", has_text=document_name)
        expect(accordion).to_be_visible()
        accordion.get_by_test_id("open-accordion").click()

        document_name = f"{self.BASIC_DOCUMENT_NAME}{suffix}"
        accordion.locator('[name$="nom"]').fill(document_name)

        # Accordion title changed so we must reselect
        accordion = self.page.locator(".fr-accordion", has_text=document_name)
        accordion.locator('[name$="document_type"]').last.select_option(document_type)
        accordion.locator('[name$="description"]').last.fill(f"Ma description {suffix}")
        if close:
            self.validate_document_modal()

    def get_accordion(self, document_name):
        return (
            self.page.get_by_test_id("document-upload-title")
            .get_by_text(document_name, exact=True)
            .locator('xpath=./ancestor::*[@data-testid="document-upload"]')
        )

    def remove_document_by_name_from_modal(self, document_name):
        self.open_document_modal()
        accordions = self.page.get_by_test_id("document-upload").filter(visible=True)
        count = accordions.count()
        self.get_accordion(document_name).get_by_role(role="button", name="Supprimer").click()
        expect(accordions).to_have_count(count - 1)
        self.validate_document_modal()

    @contextmanager
    def modify_document_by_name(self, document_name, *, validate_modal=True) -> Generator[Locator, None, None]:
        accordion = self.get_accordion(document_name)
        # Setting a temporary data-testid to resist `nom` field changes
        # language=javascript
        accordion.evaluate('el => el.setAttribute("data-testid", "document-upload-tmp")')
        accordion = self.page.get_by_test_id("document-upload-tmp")
        self.open_document_modal()
        if not accordion.locator('[name$="nom"]').is_visible():
            accordion.get_by_role(role="button", name="Modifier").click()
        expect(accordion.locator('[name$="nom"]')).to_be_visible()
        yield accordion
        accordion.get_by_role(role="button", name="Modifier").click()
        expect(accordion.locator('[name$="nom"]')).not_to_be_visible()
        accordion.evaluate('el => el.setAttribute("data-testid", "document-upload")')
        if validate_modal:
            self.validate_document_modal()


class ListOfMessagesPage:
    def __init__(self, page: Page):
        self.page = page

    def message_date_in_table(self, index=1):
        return self.page.text_content(f"#table-sm-row-key-{index} td:nth-child(1) a")

    def message_sender_in_table(self, index=1):
        return self.page.text_content(f"#table-sm-row-key-{index} td:nth-child(2) a")

    def message_recipient_in_table(self, index=1):
        return self.page.text_content(f"#table-sm-row-key-{index} td:nth-child(3) a").strip()

    def message_title_in_table(self, index=1):
        return self.page.text_content(f"#table-sm-row-key-{index} td:nth-child(4) a")

    def message_type_in_table(self, index=1):
        return self.page.text_content(f"#table-sm-row-key-{index} td:nth-child(6) a")

    def open_message(self, index=1) -> Page:
        """Returns the new message page if page was opened in a new tab"""
        link = self.page.locator(f"#table-sm-row-key-{index} td:nth-child(6) a")
        if link.get_attribute("target") == "_blank":
            with self.page.context.expect_page() as new_page_info:
                link.click()
            return new_page_info.value
        else:
            link.click()
            self.page.wait_for_url("**/core/message/**/")
            return self.page

    def search_in_message_list(self, query):
        self.page.locator("#id_full_text_search").fill(query)
        self.page.locator(".fr-icon-search-line").click()
        self.page.wait_for_load_state("load")


class BaseMessagePage(BaseDocumentPage, ListOfMessagesPage, ABC):
    TITLE_ID = "#id_title"
    DRAFT_BTN_TEST_ID = "draft-fildesuivi-add-submit"
    SUBMIT_BTN_TEST_ID = "fildesuivi-add-submit"

    @property
    @abstractmethod
    def container_id(self):
        return ""

    @property
    def recipients_locator(self):
        return f'{self.container_id} label[for="id_recipients"] ~ div.choices'

    @property
    def recipients_treeselect(self):
        return TreeselectPage(self.page, self.page.locator("#fr-treeselect-id_recipients"))

    def new_message(self):
        self.page.get_by_test_id("element-actions").click()
        self.page.locator(".fr-menu__list").get_by_role("link", name="Message", exact=True).click()
        self.page.wait_for_url("**/core/message-add/**")

    def delete_message(self):
        self.page.locator("table .fr-icon-delete-bin-line").click()
        self.page.locator(".fr-modal__body").locator("visible=true").get_by_role("button", name="Supprimer").click()

    def new_note(self):
        self.page.get_by_test_id("element-actions").click()
        self.page.get_by_role("link", name="Note").click()
        self.page.wait_for_timeout(600)

    def new_point_de_situation(self):
        self.page.get_by_test_id("element-actions").click()
        self.page.get_by_role("link", name="Point de situation").click()
        self.page.wait_for_timeout(600)

    def new_compte_rendu(self):
        self.page.get_by_test_id("element-actions").click()
        self.page.get_by_role("link", name="Compte-rendu d'intervention").click()
        self.page.wait_for_timeout(600)

    def new_demande_intervention(self):
        self.page.get_by_test_id("element-actions").click()
        self.page.get_by_role("link", name="Demande d'intervention", exact=True).click()
        self.page.wait_for_timeout(600)

    def pick_recipient(self, contact, choice_js_fill):
        if isinstance(contact, Agent):
            choice_js_fill(
                self.page,
                self.recipients_locator,
                contact.nom,
                contact.contact_set.get().display_with_agent_unit,
            )
        elif isinstance(contact, Structure):
            choice_js_fill(
                self.page,
                self.recipients_locator,
                contact.libelle,
                contact.libelle,
            )
        else:
            raise NotImplementedError

    def pick_recipient_copy(self, contact, choice_js_fill):
        if isinstance(contact, Agent):
            choice_js_fill(
                self.page,
                f'{self.container_id} label[for="id_recipients_copy"] ~ div.choices',
                contact.nom,
                contact.contact_set.get().display_with_agent_unit,
            )
        elif isinstance(contact, Structure):
            choice_js_fill(
                self.page,
                f'{self.container_id} label[for="id_recipients_copy"] ~ div.choices',
                contact.libelle,
                contact.libelle,
            )
        else:
            raise NotImplementedError

    @property
    def message_form_title(self):
        return self.page.locator("h1")

    @property
    def message_date(self):
        return self.page.locator(f"{self.container_id}").locator("#id_date_picked")

    @property
    def message_title(self):
        return self.page.locator(f"{self.container_id}").locator(f"{self.TITLE_ID}")

    @property
    def message_content(self):
        return self.page.locator("#rich-text-editor .ql-editor")

    def paste_html_in_message_content(self, html):
        self.message_content.click()
        self.message_content.evaluate(
            """(editor, html) => {
                const clipboardData = new DataTransfer()
                clipboardData.setData("text/html", html)
                editor.dispatchEvent(new ClipboardEvent("paste", {clipboardData, bubbles: true, cancelable: true}))
            }""",
            html,
        )

    def erase_message_content(self):
        self.message_content.click()
        expect(self.message_content).to_be_focused()
        self.page.keyboard.press("ControlOrMeta+A")
        self.page.keyboard.press("Backspace")
        expect(self.message_content).to_have_text("")

    @property
    def submit_button(self):
        return self.page.locator(self.container_id).get_by_test_id(self.SUBMIT_BTN_TEST_ID)

    @property
    def save_as_draft_button(self):
        return self.page.locator(self.container_id).get_by_test_id(self.DRAFT_BTN_TEST_ID)

    def submit_message(self):
        self.submit_button.click()

    def save_as_draft_message(self):
        self.save_as_draft_button.click()

    def add_basic_message_content(self):
        self.page.wait_for_function("""
        () => {
            const editor = document.querySelector(".ql-editor");
            return editor && editor.isContentEditable;
        }
        """)
        self.message_title.fill("Title of the message")
        self.message_content.fill("My content \n with a line return")

    def add_basic_message(self, contact, choice_js_fill):
        self.pick_recipient(contact, choice_js_fill)
        expect(self.page.get_by_text("Nouveau message")).to_be_visible()

        self.add_basic_message_content()

    def remove_document_by_name_from_aside(self, document_name):
        aside_card_list = self.page.get_by_test_id("document-card")
        count = aside_card_list.count()
        aside_card_list.filter(has_text=document_name).get_by_role(role="button", name="Supprimer").click()
        expect(aside_card_list).to_have_count(count - 1)

    @property
    def recipents_dropdown_items(self):
        return self.page.locator(f"{self.recipients_locator} .choices__item")


class CreateMessagePage(BaseMessagePage):
    def __init__(self, page: Page, container_id="#message-form"):
        super().__init__(page)
        self._container_id = container_id

    @property
    def container_id(self):
        return self._container_id


class UpdateMessagePage(BaseMessagePage):
    def __init__(self, page: Page, container_id="#message-form"):
        super().__init__(page)
        self._container_id = container_id

    @property
    def container_id(self) -> str:
        return self._container_id


class WithDocumentsPage(BaseDocumentPage):
    @property
    def container_id(self):
        return "#tabpanel-documents-panel"

    @property
    def download_documents_zip(self):
        return self.page.get_by_test_id("document-download-zip")

    def open_document_tab(self):
        if not self.page.locator(self.container_id).is_visible():
            self.page.get_by_test_id("documents").click()
            expect(self.page.locator(self.container_id)).to_be_visible()

    def open_contact_tab(self):
        self.page.get_by_test_id("contacts").click()
        expect(self.page.locator("#tabpanel-contacts-panel")).to_be_visible()

    def open_document_modal(self):
        self.open_document_tab()
        super().open_document_modal()

    def open_edit_document(self, doc_id):
        self.page.locator(f'.fr-btns-group button[aria-controls="fr-modal-edit-{doc_id}"]').click()
        expect(self.page.locator(f"#fr-modal-edit-{doc_id}")).to_be_visible()

    def document_title(self, doc_id):
        return self.page.get_by_test_id(f"document-title-{doc_id}")

    def document_edit_title(self, doc_id):
        return self.page.locator(f"#fr-modal-edit-{doc_id} #id_nom")

    def document_edit_type(self, doc_id):
        return self.page.locator(f"#fr-modal-edit-{doc_id} #id_document_type")

    def document_edit_description(self, doc_id):
        return self.page.locator(f"#fr-modal-edit-{doc_id} #id_description")

    def document_edit_save(self, doc_id):
        self.page.get_by_test_id(f"documents-edit-{doc_id}").click()

    def delete_document(self, doc_id):
        self.open_document_tab()
        self.page.locator(f'.fr-icon-delete-line[aria-controls="fr-modal-{doc_id}"]').click()
        expect(self.page.locator(f"#fr-modal-{doc_id}")).to_be_visible()
        self.page.get_by_test_id(f"documents-delete-{doc_id}").click()


class WithContactsPage:
    def __init__(self, page: Page):
        self.page = page
        self.go_to_contact_tab()

    def go_to_contact_tab(self):
        self.page.get_by_role("tab", name="Contacts").click()
        self.page.get_by_role("tab", name="Contacts").evaluate("el => el.scrollIntoView()")

    def add_agent(self, choice_js_fill, contact):
        choice_js_fill(
            self.page, "#add-contact-agent-form .choices", contact.agent.nom, contact.display_with_agent_unit
        )
        self.page.locator("#add-contact-agent-form").get_by_role("button", name="Ajouter").click()

    def add_agents(self, choice_js_fill, contacts):
        for contact in contacts:
            choice_js_fill(
                self.page, "#add-contact-agent-form .choices", contact.agent.nom, contact.display_with_agent_unit
            )
            self.page.keyboard.press("Escape")
        self.page.locator("#add-contact-agent-form").get_by_role("button", name="Ajouter").click()

    def add_structure(self, choice_js_fill, contact):
        choice_js_fill(self.page, "#add-contact-structure-form .choices", str(contact), str(contact))
        self.page.locator("#add-contact-structure-form").get_by_role("button", name="Ajouter").click()

    def remove_contact(self, contact):
        self.page.locator(f'a[aria-controls="fr-modal-contact-{contact.id}"]').click()
        expect(
            self.page.locator(".fr-modal__body")
            .locator("visible=true")
            .get_by_text(str(contact.agent or contact.structure))
        ).to_be_visible()
        expect(self.page.locator(f"#fr-modal-contact-{contact.id}")).to_be_visible()
        self.page.get_by_test_id(f"contact-delete-{contact.id}").click()


class WithActionsPage:
    @property
    def action_dropdown(self):
        return self.page.locator("#action-1")

    @playwright_repeatable
    def download(self):
        if not self.action_dropdown.is_visible():
            self.page.get_by_role("button", name="Actions").click()
            expect(self.action_dropdown).to_be_visible()
        with self.page.expect_download() as download_info:
            self.page.get_by_text("Télécharger le document", exact=True).click()
        return download_info

    def cloturer(self, wording="Clôturer l'événement"):
        self.page.get_by_role("button", name="Actions").click()
        self.page.get_by_role("link", name=wording).click()
        self.page.get_by_role("button", name="Clôturer").click()

    def delete(self):
        self.page.get_by_role("button", name="Actions").click()
        self.action_dropdown.get_by_text("Supprimer l'événement", exact=True).click()
        self.page.get_by_test_id("submit-delete-modal").click()


class WithMassActionsPage:
    @property
    def mass_actions_button(self):
        return self.page.get_by_role("button", name="Actions groupées")

    @property
    def mass_actions_dropdown(self):
        return self.page.locator("#action-1")

    @property
    def master_checkbox(self):
        return self.page.locator("#master-checkbox")

    @property
    def row_checkboxes(self):
        return self.page.locator('[data-mass-actions-target="checkbox"]')

    def checkbox_for(self, obj):
        return self.page.locator(f'input[type="checkbox"][name="{obj.pk}"]')

    def select(self, *objects):
        for obj in objects:
            self.checkbox_for(obj).check(force=True)

    def select_all(self):
        self.master_checkbox.check(force=True)

    def unselect_all(self):
        self.master_checkbox.uncheck(force=True)

    def open_mass_actions(self):
        self.mass_actions_button.click()
        expect(self.mass_actions_dropdown).to_be_visible()

    @property
    def selection_count(self):
        return self.page.get_by_test_id("mass-actions-selection-count")

    @property
    def selection_banner(self):
        return self.page.get_by_test_id("mass-actions-banner")

    def select_all_filtered(self):
        self.selection_banner.get_by_role("button", name="correspondant aux filtres").click()

    @property
    def mass_action_modal(self):
        return self.page.locator("#modal-mass-action")

    @property
    def mass_action_modal_content(self):
        return self.mass_action_modal.locator('[data-mass-actions-target="modalContent"]')

    @property
    def mass_action_submit_button(self):
        return self.mass_action_modal.locator('[data-mass-actions-target="submit"]')

    @property
    def mass_action_cancel_button(self):
        return self.mass_action_modal.locator('[data-mass-actions-target="cancel"]')

    @property
    def mass_action_close_button(self):
        return self.mass_action_modal.locator('[data-mass-actions-target="close"]')

    def open_mass_action_modal(self, action_name):
        self.open_mass_actions()
        self.mass_actions_dropdown.get_by_role("button", name=action_name).click()
        expect(self.mass_action_modal).to_be_visible()

    def open_fin_de_suivi_modal(self):
        self.open_mass_action_modal("Signaler la fin de suivi")

    def open_reprise_suivi_modal(self):
        self.open_mass_action_modal("Reprendre le suivi")

    def confirm_mass_action(self):
        self.mass_action_submit_button.click()

    @property
    def cloture_modal(self):
        return self.page.locator("#modal-cloture")

    @property
    def cloture_modal_content(self):
        return self.cloture_modal.locator('[data-mass-actions-target="modalContent"]')

    @property
    def cloture_submit_button(self):
        return self.cloture_modal.locator('[data-mass-actions-target="submit"]')

    @property
    def cloture_cancel_button(self):
        return self.cloture_modal.locator('[data-mass-actions-target="cancel"]')

    @property
    def cloture_close_button(self):
        return self.cloture_modal.locator('[data-mass-actions-target="close"]')

    def open_cloture_modal(self):
        self.open_mass_actions()
        self.mass_actions_dropdown.get_by_role("button", name="Clôturer").click()
        expect(self.cloture_modal).to_be_visible()

    def confirm_cloture(self):
        self.cloture_submit_button.click()


class WithSyntheseBlockMixin:
    @property
    def synthese_block(self):
        return self.page.get_by_test_id("synthese-content")

    def open_synthese(self):
        self.page.locator('label[for="synthese-btn"]').click()
        expect(self.page.locator("#synthese-btn")).to_be_checked()
        expect(self.page.get_by_test_id("synthese-content")).to_be_visible()
