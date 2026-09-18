from django.conf import settings

DEFAULTS = {
    "ENABLED": True,
    "MAX_REQUESTS_PER_HOUR": 100,
    "WINDOW_SECONDS": 3600,
    "EXCLUDED_PATH_PREFIXES": ["/static/", "/media/"],
    "EXCLUDED_URL_NAMES": [],
    "EXCLUDED_NAMESPACES": [],
    "CACHE_ALIAS": "default",
    "CACHE_KEY_PREFIX": "ratelimit",
    "KEY": "rate_limit.keys.user_key",
    "STATUS_CODE": 429,
    "RESPONSE_MESSAGE": "Trop de requêtes, veuillez réessayer plus tard.",
}


class AppSettings:
    def __getattr__(self, name):
        if name not in DEFAULTS:
            raise AttributeError(f"Réglage inconnu pour RATELIMIT: {name}")
        user_settings = getattr(settings, "RATELIMIT", {})
        return user_settings.get(name, DEFAULTS[name])


app_settings = AppSettings()
