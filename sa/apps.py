from django.apps import AppConfig


class SaConfig(AppConfig):
    name = "sa"

    def ready(self):
        import sa.signals  # noqa
