"""Testes de autenticação, RBAC e rate limit de login."""

from __future__ import annotations

import pytest
from django.contrib.auth.models import Group, Permission
from django.core.cache import cache
from django.test import override_settings


@pytest.fixture(autouse=True)
def limpar_cache():
    cache.clear()
    yield
    cache.clear()


def test_grupos_iniciais_e_permissoes_existem(db):
    for nome in ("leitor", "gestor", "admin"):
        assert Group.objects.filter(name=nome).exists()

    leitor = Group.objects.get(name="leitor")
    admin = Group.objects.get(name="admin")
    codigos_leitor = set(leitor.permissions.values_list("codename", flat=True))
    assert {"view_vendedor", "view_vendadiariavendedor"} <= codigos_leitor
    assert "delete_vendedor" not in codigos_leitor
    codigos_admin = set(admin.permissions.values_list("codename", flat=True))
    assert "delete_vendedor" in codigos_admin
    assert Permission.objects.filter(content_type__app_label="vendas").count() >= 16


def test_login_publico_e_redireciona_autenticado(client, usuario_leitor):
    resposta = client.get("/login/")
    assert resposta.status_code == 200
    assert b"Acessar o WS-BI" in resposta.content

    client.force_login(usuario_leitor)
    resposta = client.get("/login/")
    assert resposta.status_code == 302
    assert resposta["Location"] == "/"


def test_login_com_credenciais_validas_redireciona_para_dashboard(client, usuario_leitor):
    resposta = client.post(
        "/login/",
        {"username": "leitor_teste", "password": "SenhaSeguraDeTeste#123"},
    )
    assert resposta.status_code == 302
    assert resposta["Location"] == "/"
    assert client.session.get("_auth_user_id") == str(usuario_leitor.pk)


def test_login_respeita_next_seguro_e_ignora_externo(client, usuario_leitor):
    resposta = client.post(
        "/login/?next=/relatorios/",
        {"username": "leitor_teste", "password": "SenhaSeguraDeTeste#123", "next": "/relatorios/"},
    )
    assert resposta.status_code == 302
    assert resposta["Location"] == "/relatorios/"

    client.logout()
    resposta = client.post(
        "/login/",
        {
            "username": "leitor_teste",
            "password": "SenhaSeguraDeTeste#123",
            "next": "https://malicioso.exemplo/",
        },
    )
    assert resposta.status_code == 302
    assert resposta["Location"] == "/"


def test_login_invalido_mostra_erro_e_nao_autentica(client, usuario_leitor):
    resposta = client.post("/login/", {"username": "leitor_teste", "password": "errada"})
    assert resposta.status_code == 200
    assert resposta.context["form"].errors
    assert b"alert-danger" in resposta.content
    assert "_auth_user_id" not in client.session


@override_settings(
    WSBI_LOGIN_MAX_TENTATIVAS=3,
    WSBI_LOGIN_JANELA_SEGUNDOS=60,
    WSBI_LOGIN_BLOQUEIO_SEGUNDOS=60,
)
def test_rate_limit_login_bloqueia_apos_tentativas(client, usuario_leitor):
    for _ in range(3):
        resposta = client.post("/login/", {"username": "leitor_teste", "password": "errada"})
        assert resposta.status_code == 200

    resposta_bloqueado = client.post(
        "/login/", {"username": "leitor_teste", "password": "SenhaSeguraDeTeste#123"}
    )
    assert resposta_bloqueado.status_code == 429
    assert b"Muitas tentativas de login" in resposta_bloqueado.content
    assert "_auth_user_id" not in client.session


def test_logout_exige_post_e_encerra_sessao(client, usuario_leitor):
    client.force_login(usuario_leitor)
    assert client.get("/logout/").status_code == 405

    resposta = client.post("/logout/")
    assert resposta.status_code == 302
    assert resposta["Location"] == "/login/"
    assert "_auth_user_id" not in client.session


def test_rotas_de_negocio_exigem_autenticacao_302(client):
    for rota in ("/", "/relatorios", "/relatorios/vendas-por-vendedor", "/atalhos"):
        resposta = client.get(rota)
        assert resposta.status_code == 302, rota
        assert resposta["Location"].startswith("/login/")


def test_apis_exigem_autenticacao_401_json(client):
    rotas = [
        "/api/v1/vendas/dia-por-vendedor",
        "/api/v1/vendas/dia-por-filial",
        "/api/v1/ultimo-pedido",
        "/api/v1/relatorios/vendas-por-vendedor",
    ]
    for rota in rotas:
        resposta = client.get(rota)
        assert resposta.status_code == 401, rota
        assert resposta.json()["codigo"] == "nao_autenticado"


def test_usuario_sem_perfil_recebe_403(client, django_user_model):
    usuario = django_user_model.objects.create_user(
        username="sem_grupo", password="SenhaSeguraDeTeste#123"
    )
    client.force_login(usuario)
    resposta = client.get("/")
    assert resposta.status_code == 403
    resposta_api = client.get("/api/v1/vendas/dia-por-vendedor")
    assert resposta_api.status_code == 403
    assert resposta_api.json()["codigo"] == "sem_perfil"


@pytest.mark.parametrize("perfil", ["leitor", "gestor", "admin"])
def test_perfis_de_negocio_acessam_dashboard_e_relatorios(client, criar_usuario, perfil):
    usuario = criar_usuario(f"user_{perfil}", perfil)
    client.force_login(usuario)
    assert client.get("/").status_code == 200
    assert client.get("/relatorios").status_code == 200
    assert client.get("/atalhos").status_code == 200
    assert client.get("/api/v1/vendas/dia-por-vendedor").status_code == 200


def test_superuser_acessa_sem_grupo(client, usuario_superuser):
    client.force_login(usuario_superuser)
    assert client.get("/").status_code == 200


def test_login_nao_expoe_senha_em_logs(client, usuario_leitor, caplog):
    with caplog.at_level("INFO"):
        client.post("/login/", {"username": "leitor_teste", "password": "SenhaQueNaoPodeLogar"})
    assert "SenhaQueNaoPodeLogar" not in caplog.text
