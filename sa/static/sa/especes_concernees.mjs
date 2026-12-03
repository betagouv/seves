import {applicationReady} from "Application"
import {BaseFormSetController} from "BaseFormset"
import {Controller} from "Stimulus"

let sharedIdentifiantPlaceholders = null

function getIdentifiantPlaceholders() {
    if (sharedIdentifiantPlaceholders === null) {
        const el = document.getElementById("espece-identifiant-placeholders")
        sharedIdentifiantPlaceholders = el ? JSON.parse(el.textContent) : {}
    }
    return sharedIdentifiantPlaceholders
}

/**
 * @return {{prefix: string, label: string}[]}
 */
export function getEspecesConcernees() {
    return [...document.querySelectorAll("[data-espece-concernee-prefix]")].flatMap(row => {
        const target = name => row.querySelector(`[data-especes-concernees-row-target="${name}"]`)
        const espece = target("especeField").querySelector('input[type="radio"]:checked')?.labels[0]
        if (target("deleteInput").value === "on" || !espece) return []

        const identifiant = target("identifiantInput").value.trim()
        const especeName = espece.textContent.trim()
        return [
            {
                prefix: row.dataset.especeConcerneePrefix,
                label: identifiant ? `${especeName} (${identifiant})` : especeName,
            },
        ]
    })
}

/** @param {string} prefix */
function isUsedByAnalyse(prefix) {
    return [...document.querySelectorAll('[data-analyse-form-target="especeConcerneeSelect"]')].some(select => {
        const deleteInput = select
            .closest('[data-controller~="analyse-form"]')
            .querySelector('[data-analyse-form-target="deleteInput"]')
        return select.value === prefix && deleteInput.value !== "on"
    })
}

/**
 * @property {HTMLButtonElement} deleteButtonTarget
 * @property {boolean} hasDeleteButtonTarget
 */
class EspeceConcerneeRowController extends Controller {
    static targets = ["deleteInput", "deleteButton", "deleteWrapper", "especeField", "identifiantInput"]
    static values = {defaultPlaceholder: String}
    static outlets = ["treeselect"]

    connect() {
        this.refreshIdentifiantPlaceholder()
        this.refreshAnalyseLock()
    }

    treeselectOutletConnected() {
        this.refreshAnalyseLock()
    }

    refreshAnalyseLock() {
        if (!this.hasDeleteButtonTarget) return

        const isLocked = isUsedByAnalyse(this.element.dataset.especeConcerneePrefix)
        this.deleteButtonTarget.disabled = isLocked
        for (const element of [this.deleteWrapperTarget, this.especeFieldTarget]) {
            element.classList.toggle("espece-concernee-locked", isLocked)
            if (isLocked) {
                element.tabIndex = 0
            } else {
                element.removeAttribute("tabindex")
            }
        }
        if (this.hasTreeselectOutlet) {
            this.treeselectOutlet.setDisabledState(isLocked)
        }
    }

    get especeId() {
        const checked = this.especeFieldTarget.querySelector("input[type=radio]:checked")
        return checked ? checked.value : ""
    }

    onEspeceChange() {
        this.refreshIdentifiantPlaceholder()
    }

    refreshIdentifiantPlaceholder() {
        const placeholder = getIdentifiantPlaceholders()[this.especeId]
        this.identifiantInputTarget.placeholder = placeholder || this.defaultPlaceholderValue
    }

    onNumeroIdentifiantDetenteurChanged({detail: {value}}) {
        this.identifiantInputTarget.value = value
        this.notifyChanged()
    }

    onDelete() {
        this.deleteInputTarget.value = "on"
        this.element.classList.add("fr-hidden")
        this.notifyChanged()
    }

    notifyChanged() {
        this.dispatch("changed")
    }
}

applicationReady.then(app => {
    app.register("especes-concernees-formset", BaseFormSetController)
    app.register("especes-concernees-row", EspeceConcerneeRowController)
})
