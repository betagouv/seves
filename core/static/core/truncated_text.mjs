import {applicationReady} from "Application"
import {Controller} from "Stimulus"

/**
 * @property {HTMLElement} hiddenTarget
 * @property {HTMLElement} ellipsisTarget
 * @property {HTMLButtonElement} toggleTarget
 * @property {HTMLElement} expandLabelTarget
 * @property {HTMLElement} collapseLabelTarget
 */
class TruncatedText extends Controller {
    static targets = ["hidden", "ellipsis", "toggle", "expandLabel", "collapseLabel"]

    toggle() {
        if (this.toggleTarget.getAttribute("aria-expanded") === "true") {
            this.collapse()
        } else {
            this.expand()
        }
    }

    expand() {
        this.hiddenTarget.removeAttribute("hidden")
        this.#setExpanded(true)
    }

    collapse() {
        this.hiddenTarget.setAttribute("hidden", "until-found")
        this.#setExpanded(false)
        this.element.scrollIntoView({block: "nearest"})
    }

    #setExpanded(expanded) {
        this.ellipsisTarget.hidden = expanded
        this.expandLabelTarget.hidden = expanded
        this.collapseLabelTarget.hidden = !expanded
        this.toggleTarget.setAttribute("aria-expanded", `${expanded}`)
    }
}

applicationReady.then(app => app.register("truncated-text", TruncatedText))
