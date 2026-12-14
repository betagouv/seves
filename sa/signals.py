from django.db.models import Q
from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver

from core.models import Document, Message
from core.notifications import send_as_seves
from sa.models import EvenementAnimal


def _send_message_document(instance: Document):
    if isinstance(instance.content_object, Message):
        content_object = instance.content_object.content_object
    else:
        content_object = instance.content_object

    if not isinstance(content_object, EvenementAnimal):
        return

    recipients = content_object.contacts.all()
    user = getattr(instance, "_user", None)
    agent = getattr(user, "agent", None)

    if agent is not None:
        recipients = recipients.exclude(Q(agent=agent) | Q(structure=agent.structure))

    message = f"""
            Bonjour,
            Un document a été ajouté à l'événement : {content_object.get_long_email_display_name()}
            -{instance.created_by_structure} : {instance.nom} [{instance.get_document_type_display()}]
                """

    html_message = f"""
            <p>Bonjour,<br>
            Un document a été ajouté à l'événement: <b>{content_object.get_long_email_display_name_as_html()}</b>
            <ul>
                <li>{instance.created_by_structure} : {instance.nom} [{instance.get_document_type_display()}]</li>
            </ul>
            </p>
            """
    send_as_seves(
        recipients=recipients,
        object=instance.content_object,
        subject=f" {content_object.get_short_email_display_name()} - Nouveau document",
        message=message,
        html_message=html_message,
    )


@receiver(pre_save, sender=Document)
def mark_document_needs_notification(sender, instance: Document, **kwargs):
    dirty_fields = instance.get_dirty_fields()
    types_with_notification = EvenementAnimal.document_types_with_notifications
    if (
        ("document_type" in dirty_fields)
        and instance.document_type in types_with_notification
        and dirty_fields["document_type"] not in types_with_notification
    ):
        instance._needs_notification = True


@receiver(post_save, sender=Document)
def send_notification_for_new_document_if_needed(sender, instance: Document, created, **kwargs):
    if (
        created
        and instance.document_type in EvenementAnimal.document_types_with_notifications
        or getattr(instance, "_needs_notification", False) is True
    ):
        _send_message_document(instance)
