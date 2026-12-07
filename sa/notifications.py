from django.template.defaultfilters import linebreaksbr
from django.utils.html import format_html

from core.models import Contact
from core.notifications import send_as_seves
from sa.models import EvenementAnimal
from sa.models.evenement import StatutEvenement


def _is_bsa_notified_on_publication(evenement: EvenementAnimal):
    if evenement.statut_evenement == StatutEvenement.SUSPECT:
        return evenement.maladie.is_bsa_notified_on_suspicion
    return evenement.statut_evenement == StatutEvenement.CONFIRME


def _get_bsa_subject_and_intro(evenement: EvenementAnimal):
    maladie = evenement.maladie.name
    if not evenement.bsa_notified:
        if evenement.statut_evenement == StatutEvenement.CONFIRME:
            return f"Confirmation de {maladie}", f"Un événement confirmé de {maladie} vient d'être publié dans Sèves."
        return f"Suspicion de {maladie}", f"Un événement suspect de {maladie} vient d'être publié dans Sèves."

    match evenement.statut_evenement:
        case StatutEvenement.SUSPECT:
            return f"Évolution : {maladie} de nouveau suspecte", f"L'événement de {maladie} est de nouveau suspect."
        case StatutEvenement.CONFIRME:
            return f"Évolution : {maladie} confirmée", f"La suspicion de {maladie} est désormais confirmée."
        case StatutEvenement.INFIRME:
            return f"Évolution : {maladie} infirmée", f"L'événement de {maladie} est désormais infirmé."
        case StatutEvenement.NON_RETENU:
            return f"Évolution : {maladie} non retenue", f"L'événement de {maladie} est désormais non retenu."


def _get_bsa_details(evenement: EvenementAnimal):
    localisation = "Non renseignée"
    if evenement.commune:
        localisation = evenement.commune
        if evenement.departement:
            localisation = f"{evenement.commune} ({evenement.departement})"
    date_first_symptoms = "Non renseignée"
    if evenement.date_first_symptoms:
        date_first_symptoms = evenement.date_first_symptoms.strftime("%d/%m/%Y")
    return "\n".join(
        [
            f"Espèce concernée : {evenement.espece}",
            f"Statut de l'animal : {evenement.get_statut_animal_display()}",
            f"Localisation du foyer : {localisation}",
            f"Premiers symptômes : {date_first_symptoms}",
            f"Structure créatrice : {evenement.createur}",
        ]
    )


def notify_bsa(evenement: EvenementAnimal):
    if evenement.is_draft:
        return
    if not evenement.bsa_notified and not _is_bsa_notified_on_publication(evenement):
        return
    try:
        bsa = Contact.objects.get_bsa()
    except Contact.DoesNotExist:
        return
    if bsa.structure_id == evenement.createur_id:
        return

    subject, intro = _get_bsa_subject_and_intro(evenement)
    details = _get_bsa_details(evenement)
    send_as_seves(
        recipients=[bsa],
        object=evenement,
        subject=f"{evenement.get_short_email_display_name()} - {subject}",
        message=f"""
Bonjour,

{intro}

{details}
        """,
        html_message=format_html("<p>Bonjour,</p><p>{}</p><p>{}</p>", intro, linebreaksbr(details)),
    )
    evenement.bsa_notified = True
    evenement.save(update_fields=["bsa_notified"])
