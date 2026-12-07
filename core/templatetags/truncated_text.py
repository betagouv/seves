import re

from django import template
from django.utils.text import normalize_newlines

register = template.Library()

MAX_CHARS = 500
MAX_LINES = 8
MIN_HIDDEN_CHARS = 100


def split_text(text: str) -> tuple[str, str]:
    text = normalize_newlines(text)
    cut = MAX_CHARS
    lines = text.split("\n")
    if len(lines) > MAX_LINES:
        cut = min(cut, len("\n".join(lines[:MAX_LINES])))

    if len(text) <= cut:
        return text, ""

    if not text[cut].isspace():
        word_start = re.search(r"\S*$", text[:cut]).start()
        if word_start > 0:
            cut = word_start

    visible = text[:cut].rstrip()
    hidden = text[len(visible) :]
    if len(hidden.strip()) < MIN_HIDDEN_CHARS:
        return text, ""
    return visible, hidden


@register.inclusion_tag("core/templatetags/truncated_text.html")
def truncated_text(text, label):
    visible, hidden = split_text(str(text or ""))
    return {"visible": visible, "hidden": hidden, "label": label}
