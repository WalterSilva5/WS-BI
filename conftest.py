"""Configuração de testes: ambiente isolado, sem segredos reais."""

from __future__ import annotations

import os

os.environ.setdefault("DJANGO_ENV", "test")
os.environ.setdefault("DJANGO_DEBUG", "false")
os.environ.setdefault(
    "DJANGO_SECRET_KEY",
    "chave-de-teste-apenas-para-suite-local-nao-usar-em-producao-1234567890!",
)
os.environ.setdefault("DJANGO_ALLOWED_HOSTS", "testserver,localhost,127.0.0.1")
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("DJANGO_LOG_LEVEL", "WARNING")
os.environ.setdefault("WSBI_ULTIMO_PEDIDO_BACKOFF", "0")
os.environ.setdefault("WSBI_FILIAL_FONTE_CONFIGURADA", "false")

from pathlib import Path

# Evita aviso do WhiteNoise por STATIC_ROOT inexistente durante os testes.
(Path(__file__).resolve().parent / "staticfiles").mkdir(exist_ok=True)

import pytest  # noqa: E402
from django.contrib.auth.models import Group  # noqa: E402


def pytest_configure(config):
    del config


@pytest.fixture
def criar_usuario(db, django_user_model):
    def _criar(username="usuario", grupo="leitor", **extra):
        extra.setdefault("password", "SenhaSeguraDeTeste#123")
        usuario = django_user_model.objects.create_user(username=username, **extra)
        if grupo:
            grupo_obj, _ = Group.objects.get_or_create(name=grupo)
            usuario.groups.add(grupo_obj)
        return usuario

    return _criar


@pytest.fixture
def usuario_leitor(criar_usuario):
    return criar_usuario("leitor_teste", "leitor")


@pytest.fixture
def usuario_gestor(criar_usuario):
    return criar_usuario("gestor_teste", "gestor")


@pytest.fixture
def usuario_admin(criar_usuario):
    return criar_usuario("admin_teste", "admin")


@pytest.fixture
def usuario_superuser(db, django_user_model):
    return django_user_model.objects.create_superuser(
        username="super_teste",
        password="SenhaSuperSegura#123",
        email="super@exemplo.invalid",
    )


@pytest.fixture
def client_leitor(client, usuario_leitor):
    client.force_login(usuario_leitor)
    return client


@pytest.fixture
def client_gestor(client, usuario_gestor):
    client.force_login(usuario_gestor)
    return client


@pytest.fixture
def client_admin_site(client, usuario_superuser):
    client.force_login(usuario_superuser)
    return client
