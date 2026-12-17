import {collectFormValues, removeRequired, resetChoiceJsValue, restoreFormValues} from "Forms"
import {Controller} from "Stimulus"

/**
 * Base controller for forms that generate cards and handle deletion.
 * @property {HTMLElement[]} cardContainerTargets
 * @property {HTMLFieldSetElement} fieldsetTarget
 * @property {HTMLInputElement} deleteInputTarget
 * @property {HTMLDialogElement} dialogTarget
 * @property {HTMLDialogElement} deleteModalTarget
 * @property {String} formPrefixValue
 */
export class BaseFormInModal extends Controller {
    static targets = ["fieldset", "deleteInput", "dialog", "cardContainer", "deleteModal"]
    static values = {
        formPrefix: String,
        shouldImmediatelyShow: {type: Boolean, default: false},
        keepChanges: {type: Boolean, default: false},
    }

    dialogTargetConnected(el) {
        const actions = (el.dataset.action ?? "").split(/\s+/g)
        el.dataset.action = [`dsfr.conceal->${this.identifier}#onCloseForm:self`, ...actions].join(" ")
    }

    openDialog() {
        this.initialValues = collectFormValues(this.fieldsetTarget, {
            nameTransform: name => name,
            skipValidation: true,
        })
        dsfr(this.dialogTarget).modal.disclose()
    }

    closeDialog() {
        dsfr(this.dialogTarget).modal.conceal()
    }

    /**
     * Performs additionnal validation. Can be overriden in children
     * @param formValues
     */
    clean(formValues) {
        return true
    }

    onValidateForm() {
        const formValues = collectFormValues(this.fieldsetTarget, {
            nameTransform: name => name.replace(`${this.formPrefixValue}-`, ""),
        })
        if (formValues === undefined) {
            return
        }
        if (!this.clean(formValues)) return
        this.keepChangesValue = true
        this.initCard(formValues)
    }

    onCloseForm() {
        // this.shouldImmediatelyShowValue indicates that the card has not be rendered yet.
        // In this case, the form is not considered valid and it should be deleted on close
        if (this.shouldImmediatelyShowValue) this.forceDelete()
    }

    onModify() {
        this.openDialog()
    }

    onDelete() {
        dsfr(this.deleteModalTarget).modal.disclose()
    }

    onDeleteConfirm() {
        this.forceDelete()
        dsfr(this.deleteModalTarget).modal.conceal()
    }

    onCancelDelete() {
        dsfr(this.deleteModalTarget).modal.conceal()
    }

    forceDelete() {
        this.deleteInputTarget.value = "on"
        removeRequired(this.fieldsetTarget)
        this.element.classList.add("fr-hidden")
    }

    restoreForm() {
        restoreFormValues(this.fieldsetTarget, this.initialValues)
    }

    resetChoiceJs(choice, key) {
        resetChoiceJsValue(choice, this.initialValues, key)
    }

    /**
     * Initializes the card with form data.
     * @abstract
     * @param {Object} _data - The data to display.
     */
    initCard(_data) {
        throw new Error("initCard must be implemented in the child class.")
    }

    /**
     * Renders the HTML for the card.
     * @abstract
     * @param {Object} _data - The data to render.
     * @returns {string} HTML
     */
    renderCard(_data) {
        throw new Error("renderCard must be implemented in the child class.")
    }

    /**
     * @abstract
     * @param {Object} _data
     * @return {string}
     */
    getDeleteConfirmationSentence(_data) {
        throw new Error("getDeleteConfirmationSentence must be implemented in the child class.")
    }

    /**
     * @abstract
     * @param {Object} _data
     * @return {string}
     */
    getDeleteConfirmationTitle(_data) {
        throw new Error("getDeleteConfirmationTitle must be implemented in the child class.")
    }

    optionalText(value, text) {
        return value ? text || `${value}` : ""
    }

    joinText(delimiter, ...items) {
        return items.filter(it => !!it.length).join(delimiter)
    }

    renderBadges(items) {
        return items
            .filter(item => !!item?.length)
            .map(
                (it, index) =>
                    `<p class="fr-badge fr-badge--sm fr-badge--info fr-badge--no-icon fr-m-0 fr-mt-2v${index > 0 ? " fr-ml-1v" : ""}">${it}</p>`,
            )
            .join("")
    }

    formatDate(value) {
        const [date, time] = value.split("T")
        const [year, month, day] = date.split("-")
        return `${day}/${month}/${year} ${time}`
    }

    /**
     * Renders the HTML for the delete confirmation modal.
     * @param {Object} data - The data for the modal.
     * @returns {string} HTML
     */
    renderDeleteConfirmationDialog(data) {
        // This can be a generic template or a method to be overridden.
        // languague=HTML
        return `<button class="fr-btn fr-hidden" data-fr-opened="false" aria-controls="${this.formPrefixValue}-delete-modal">Confirmer la suppression</button>
            <dialog
                id="${this.formPrefixValue}-delete-modal"
                class="fr-modal delete-modal"
                aria-labelledby="delete-modal-title"
                aria-modal="true"
                data-${this.identifier}-target="deleteModal"
                data-testid="deletion-confirmation"
            >
                <div class="fr-container fr-container--fluid">
                    <div class="fr-grid-row fr-grid-row--center">
                        <div class="fr-col-12 fr-col-md-8 fr-col-lg-6">
                            <div class="fr-modal__body">
                                <div class="fr-modal__header">
                                    <button
                                        class="fr-btn--close fr-btn"
                                        title="Fermer"
                                        aria-controls="${this.formPrefixValue}-delete-modal"
                                        type="button"
                                    >Fermer</button>
                                </div>
                                <div class="fr-modal__content">
                                    <h3 id="delete-modal-title" class="fr-modal__title">
                                        <span class="fr-icon-arrow-right-line fr-icon--lg" aria-hidden="true"></span>
                                        ${this.getDeleteConfirmationTitle(data)}
                                    </h3>
                                    <p>${this.getDeleteConfirmationSentence(data)}</p>
                                </div>
                                <div class="fr-modal__footer">
                                    <div class="fr-btns-group fr-btns-group--right fr-btns-group--inline-lg">
                                        <button
                                            class="fr-btn fr-btn--secondary delete-cancel"
                                            data-action="${this.identifier}#onCancelDelete:prevent:default"
                                        >Annuler</button>
                                        <button
                                            class="fr-btn delete-confirmation"
                                            data-action="${this.identifier}#onDeleteConfirm:prevent:default"
                                        >Supprimer</button>
                                    </div>
                                </div>
                            </div>
                        </div>
                    </div>
                </div>
            </dialog>`
    }
}
