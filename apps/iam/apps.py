from django.apps import AppConfig


class IamConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.iam"
    label = "iam"

    def ready(self):
        from . import services  # noqa: F401  (registers login signal)
