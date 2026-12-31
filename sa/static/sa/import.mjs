import {applicationReady} from "Application"
import {BaseDragAndDropController} from "BaseDragAndDropController"

function getCookie(name) {
    const value = `; ${document.cookie}`
    const parts = value.split(`; ${name}=`)
    if (parts.length === 2) return parts.pop().split(";").shift()
}

class ImportController extends BaseDragAndDropController {
    static targets = [
        "file",
        "fileName",
        "submit",
        "result",
        "submitCreate",
        "resultCreation",
        "error",
        "errorText",
        "description",
        "errorDetails",
        "errorDetailsContent",
        "count",
        "skippedDeletionsWarning",
        "nothingToImport",
        "preview",
        "previewLabel",
        "previewContent",
    ]
    static values = {url: String}

    /** @param {DragEvent} evt */
    onDrop({dataTransfer: {files}}) {
        this.onDragLeave()
        this.fileTarget.files = files
        this.onFileSelect()
    }

    reset() {
        this.fileTarget.value = ""
        this.onFileSelect()
        this.documentModalDragDropContainerTarget.classList.remove("fr-hidden")
        this.descriptionTarget.classList.add("fr-hidden")
        this.errorDetailsTarget.classList.add("fr-hidden")
        this.errorDetailsContentTarget.replaceChildren()
        this.previewTarget.classList.add("fr-hidden")
        this.previewContentTarget.replaceChildren()
    }

    onFileSelect() {
        const file = this.fileTarget.files[0]
        this.fileNameTarget.textContent = file?.name ?? ""
        this.submitTarget.disabled = !file
        this.submitTarget.classList.remove("fr-hidden")
        this.submitCreateTarget.disabled = false
        this.submitCreateTarget.classList.add("fr-hidden")
        this.resultTarget.classList.add("fr-hidden")
        this.resultCreationTarget.classList.add("fr-hidden")
        this.errorTarget.classList.add("fr-hidden")
    }

    async getData(response) {
        const data = await response.json().catch(() => ({}))
        if (response.ok) {
            this.submitTarget.disabled = false
            return data
        }

        this.errorTextTarget.textContent = data.error ?? "Une erreur est survenue lors du traitement du fichier."
        this.errorTarget.classList.remove("fr-hidden")
    }

    showErrorTable(errors) {
        if (!errors?.length) return
        this.errorDetailsTarget.classList.remove("fr-hidden")

        for (const error of errors) {
            const row = this.errorDetailsContentTarget.insertRow()

            for (const key of ["line", "id", "field", "value", "message"]) {
                row.insertCell().textContent = error[key] ?? ""
            }
        }
    }

    showPreviewTable(preview) {
        this.previewContentTarget.replaceChildren()
        this.previewTarget.classList.toggle("fr-hidden", !preview?.length)
        if (!preview?.length) return

        this.previewLabelTarget.textContent =
            preview.length === 1
                ? "Voir l'aperçu de la première ligne valide"
                : `Voir l'aperçu des ${preview.length} premières lignes valides`

        for (const line of preview) {
            const row = this.previewContentTarget.insertRow()

            for (const key of ["line", "id", "espece", "maladie", "date", "code_insee", "ede", "serotype"]) {
                row.insertCell().textContent = line[key] ?? ""
            }
        }
    }

    /** @param {Object<string, number>} data */
    fillCounts(data) {
        for (const count of this.countTargets) {
            if (count.dataset.field in data) count.textContent = data[count.dataset.field]
        }
    }

    async onSubmit() {
        const body = new FormData()
        body.append("file", this.fileTarget.files[0])
        body.append("action", "test")

        this.submitTarget.disabled = true
        const response = await fetch(this.urlValue, {
            method: "POST",
            headers: {"X-CSRFToken": getCookie("csrftoken")},
            body,
        })
        const data = await this.getData(response)
        if (!data) return

        const hasValidRows = data.to_create + data.to_update + data.unchanged > 0
        this.fillCounts(data)
        this.skippedDeletionsWarningTarget.classList.toggle("fr-hidden", !data.skipped_deletions)
        this.nothingToImportTarget.classList.toggle("fr-hidden", hasValidRows)
        this.resultTarget.classList.remove("fr-hidden")
        this.submitCreateTarget.classList.toggle("fr-hidden", !hasValidRows)
        this.submitTarget.classList.add("fr-hidden")
        this.documentModalDragDropContainerTarget.classList.add("fr-hidden")
        this.descriptionTarget.classList.remove("fr-hidden")
        this.showPreviewTable(data.preview)
        this.showErrorTable(data.errors)
    }

    async onSubmitForCreation() {
        this.submitCreateTarget.disabled = true
        const body = new FormData()
        body.append("file", this.fileTarget.files[0])
        body.append("action", "create")

        this.submitTarget.disabled = true
        const response = await fetch(this.urlValue, {
            method: "POST",
            headers: {"X-CSRFToken": getCookie("csrftoken")},
            body,
        })
        const data = await this.getData(response)
        if (!data) {
            this.submitCreateTarget.disabled = false
            return
        }

        this.fillCounts(data)
        this.resultCreationTarget.classList.remove("fr-hidden")
        this.resultTarget.classList.add("fr-hidden")
    }
}

applicationReady.then(app => app.register("import", ImportController))
