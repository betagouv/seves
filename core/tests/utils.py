from urllib.parse import urlparse

from django.urls import resolve


def to_match_viewname(viewname):
    return lambda url: resolve(urlparse(url).path).view_name == viewname
