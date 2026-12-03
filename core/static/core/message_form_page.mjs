import {applicationReady} from "Application"
import choicesDefaults from "choicesDefaults"
import {Controller} from "Stimulus"

/**
 * @property {HTMLFormElement} element
 * @property {HTMLButtonElement} draftBtnTarget
 * @property {HTMLButtonElement} sendBtnTarget
 */
export class MessageFormController extends Controller {
    static targets = ["recipients", "recipients_copy", "draftBtn", "sendBtn", "allowedExtensions"]
    documents = []

    configureChoicesForRecipients() {
        if (this.hasRecipientsTarget && this.recipientsTarget instanceof HTMLSelectElement) {
            this.recipientChoices = new Choices(this.recipientsTarget, {
                ...choicesDefaults,
                removeItemButton: true,
                searchResultLimit: 500,
                callbackOnInit: function () {
                    this.passedElement.element.addEventListener("change", () => {
                        this.hideDropdown(true)
                    })
                },
            })
        }
    }

    configureChoicesForCopy() {
        if (this.hasRecipients_copyTarget && this.recipients_copyTarget instanceof HTMLSelectElement) {
            this.recipientCopyChoices = new Choices(this.recipients_copyTarget, {
                ...choicesDefaults,
                removeItemButton: true,
                searchResultLimit: 500,
                callbackOnInit: function () {
                    this.passedElement.element.addEventListener("change", () => {
                        this.hideDropdown(true)
                    })
                },
            })
        }
    }

    /** @param {MouseEvent} event */
    onSend(event) {
        if (event.isTrusted === false) {
            // Make the form verification only for a human click: allows us to send the form for real when we need to
            return
        }

        event.preventDefault()
        event.target.click()
        if (this.element.reportValidity()) {
            if (this.hasDraftBtnTarget) {
                this.draftBtnTarget.disabled = true
            }
            this.sendBtnTarget.disabled = true
        }
    }

    #selectContacts(choices, inputs, event) {
        const ids = event.target.dataset.contacts.split(",")
        if (choices) {
            choices.setChoiceByValue(ids)
            return
        }
        for (const input of inputs) {
            if (ids.includes(input.value) && !input.checked) {
                input.checked = true
                input.dispatchEvent(new Event("change", {bubbles: true}))
            }
        }
    }

    onShortcutDestinataires(event) {
        this.#selectContacts(this.recipientChoices, this.recipientsTargets, event)
    }

    onShortcutCopie(event) {
        this.#selectContacts(this.recipientCopyChoices, this.recipients_copyTargets, event)
    }

    connect() {
        this.configureChoicesForRecipients()
        this.configureChoicesForCopy()
        this.currentDocumentID = 0
    }
}

applicationReady.then(app => {
    app.register("message-form", MessageFormController)
})
