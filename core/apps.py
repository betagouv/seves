from django.apps import AppConfig


def patch_dsfr_bound_field():
    from dsfr.forms import DsfrBoundField

    original = DsfrBoundField.template_name.fget

    def template_name(self):
        return self.field.template_name or getattr(self.field.widget, "field_template_name", None) or original(self)

    DsfrBoundField.template_name = property(template_name)


class CoreConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "core"

    def ready(self):
        import core.signals  # noqa

        patch_dsfr_bound_field()
