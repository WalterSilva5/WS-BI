from django.apps import AppConfig
from django.db.models.signals import post_migrate


class AccountsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "accounts"

    def ready(self) -> None:
        from accounts.signals import atribuir_permissoes_grupos

        # Sem sender fixo: as permissões dos modelos de `vendas` só existem depois
        # que o post_migrate do app `vendas` roda; o handler age apenas nesse momento.
        post_migrate.connect(atribuir_permissoes_grupos, dispatch_uid="wsbi_grupos")
