"""Garante grupos iniciais e suas permissões após cada migrate."""

from __future__ import annotations

from django.contrib.auth.models import Group, Permission
from django.contrib.contenttypes.models import ContentType

GRUPOS = ("leitor", "gestor", "admin")

MODELOS_VENDAS = (
    "vendedor",
    "filial",
    "vendadiariavendedor",
    "vendadiariafilial",
    "metavenda",
    "produtovencimento",
)


def atribuir_permissoes_grupos(sender, app_config=None, **kwargs) -> None:
    del sender, kwargs
    if app_config is not None and app_config.name != "vendas":
        return
    grupos = {nome: Group.objects.get_or_create(name=nome)[0] for nome in GRUPOS}

    content_types = ContentType.objects.filter(app_label="vendas", model__in=MODELOS_VENDAS)
    permissoes_vendas = Permission.objects.filter(content_type__in=content_types)

    leitura = permissoes_vendas.filter(codename__startswith="view_")
    grupos["leitor"].permissions.add(*leitura)
    grupos["gestor"].permissions.add(*leitura)
    grupos["admin"].permissions.add(*permissoes_vendas)
