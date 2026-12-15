import {Controller} from "Stimulus"

const DRAGGING_CLASS = "document-upload-drag-drop--dragging"

class BaseDragAndDropController extends Controller {
    static targets = ["documentModalDragDropContainer"]

    /**
     * Do not remove; this is needed to allow the controller to receive `drop` events
     * https://developer.mozilla.org/en-US/docs/Web/API/HTMLElement/dragover_event#examples
     * @param {DragEvent} evt
     */
    onDragOver(evt) {
        evt.preventDefault()
        evt.stopPropagation()
    }

    onDragEnter() {
        this.documentModalDragDropContainerTarget.classList.add(DRAGGING_CLASS)
    }

    onDragLeave() {
        this.documentModalDragDropContainerTarget.classList.remove(DRAGGING_CLASS)
    }
}

export {BaseDragAndDropController}
