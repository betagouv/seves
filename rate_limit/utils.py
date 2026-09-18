import time

from django.core.cache import caches

from rate_limit.conf import app_settings


def get_cache():
    return caches[app_settings.CACHE_ALIAS]


def build_cache_key(key, bucket):
    return f"{app_settings.CACHE_KEY_PREFIX}:{key}:{bucket}"


def get_current_bucket_and_previous_weight():
    """Numéro de la sous-fenêtre en cours, et poids à donner à la précédente."""
    window_seconds = app_settings.WINDOW_SECONDS
    now = time.time()
    return int(now // window_seconds), 1 - (now % window_seconds) / window_seconds


def get_count(key):
    """Estimation du nombre de requêtes comptées sous `key` sur la fenêtre glissante qui finit maintenant."""
    cache = get_cache()
    bucket, previous_weight = get_current_bucket_and_previous_weight()
    current = cache.get(build_cache_key(key, bucket), 0)
    previous = cache.get(build_cache_key(key, bucket - 1), 0)
    return current + previous * previous_weight


def increment_count(key):
    """Compte la requête dans la sous-fenêtre en cours, et renvoie le total glissant estimé."""
    cache = get_cache()
    bucket, previous_weight = get_current_bucket_and_previous_weight()
    cache_key = build_cache_key(key, bucket)
    try:
        current = cache.incr(cache_key)
    except ValueError:
        cache.add(cache_key, 0, timeout=2 * app_settings.WINDOW_SECONDS)
        current = cache.incr(cache_key)
    previous = cache.get(build_cache_key(key, bucket - 1), 0)
    return current + previous * previous_weight
