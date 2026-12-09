from django import template

register = template.Library()


STATUTS_COLORS = {
    "Complet": "fr-badge--success",
    "Partiel": "fr-badge--green-tilleul-verveine",
}


@register.filter(name="import_statut_color")
def import_statut_color(value):
    return STATUTS_COLORS.get(value)
