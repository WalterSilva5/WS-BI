"""Testes de healthchecks, observabilidade, headers e configuração."""

from __future__ import annotations

import json
import logging

from django.conf import settings
from django.db import DatabaseError
from django.test import Client, override_settings

from core import observability
from core.logging import JsonFormatter


def test_healthz_publico_retorna_200(client):
    resposta = client.get("/healthz")
    assert resposta.status_code == 200
    assert resposta.json() == {"status": "ok"}


def test_readyz_ok_com_banco_disponivel(client, db):
    resposta = client.get("/readyz")
    assert resposta.status_code == 200
    assert resposta.json() == {"status": "ok", "banco": "ok"}


def test_readyz_retorna_503_sem_banco(client, monkeypatch):
    from core import views

    class ConexaoComFalha:
        def __enter__(self):
            raise DatabaseError("banco fora")

        def __exit__(self, *args):
            return False

    monkeypatch.setattr(views.connection, "cursor", lambda: ConexaoComFalha())
    resposta = client.get("/readyz")
    assert resposta.status_code == 503
    assert resposta.json()["banco"] == "erro"


def test_request_id_propagado_e_gerado(client):
    resposta = client.get("/healthz", HTTP_X_REQUEST_ID="abc-123")
    assert resposta["X-Request-ID"] == "abc-123"

    resposta2 = client.get("/healthz", HTTP_X_REQUEST_ID="inválido com espaço")
    assert resposta2["X-Request-ID"] != "inválido com espaço"
    assert len(resposta2["X-Request-ID"]) == 32


def test_cabecalhos_de_seguranca_presentes(client):
    resposta = client.get("/login/")
    assert resposta.status_code == 200
    assert "Content-Security-Policy" in resposta
    assert "default-src 'self'" in resposta["Content-Security-Policy"]
    assert resposta["X-Content-Type-Options"] == "nosniff"
    assert resposta["X-Frame-Options"] == "DENY"
    assert resposta["Referrer-Policy"] == "same-origin"
    assert "Permissions-Policy" in resposta


def test_json_formatter_nao_vaza_campos_nao_permitidos():
    formatter = JsonFormatter()
    registro = logging.LogRecord(
        name="wsbi.teste",
        level=logging.INFO,
        pathname=__file__,
        lineno=10,
        msg="evento de teste",
        args=(),
        exc_info=None,
    )
    registro.event = "teste"
    registro.path = "/relatorios/vendas-por-vendedor"
    registro.status = 200
    registro.senha = "nao-deve-aparecer"
    registro.query = "vendedor=1&token=segredo"

    saida = json.loads(formatter.format(registro))
    assert saida["message"] == "evento de teste"
    assert saida["event"] == "teste"
    assert saida["status"] == 200
    assert "senha" not in saida
    assert "query" not in saida
    assert "nao-deve-aparecer" not in json.dumps(saida)


def test_scrub_event_remove_segredos():
    evento = {
        "request": {
            "headers": {"Authorization": "Bearer segredo", "X-Normal": "ok"},
            "cookies": "sessionid=abc",
            "data": {"senha": "123", "vendedor": "1"},
        },
        "extra": {"token": "xyz", "lista": [{"secret": "a", "ok": 1}]},
    }
    limpo = observability.scrub_event(evento)
    serializado = json.dumps(limpo)
    assert "segredo" not in serializado
    assert "sessionid=abc" not in serializado
    assert '"senha": "123"' not in serializado
    assert limpo["request"]["data"]["vendedor"] == "1"
    assert limpo["request"]["headers"]["X-Normal"] == "ok"
    assert limpo["extra"]["lista"][0]["ok"] == 1
    assert limpo["request"]["cookies"] == "[REDACTED]"


def test_init_sentry_sem_dsn_nao_inicializa():
    assert observability.init_sentry("", "test") is False


def test_configuracao_segura_por_padrao():
    assert settings.DEBUG is False
    assert settings.TIME_ZONE == "America/Sao_Paulo"
    assert settings.LANGUAGE_CODE == "pt-br"
    assert settings.SESSION_COOKIE_HTTPONLY is True
    assert settings.SESSION_COOKIE_SAMESITE == "Lax"
    assert settings.CSRF_COOKIE_SAMESITE == "Lax"
    assert settings.X_FRAME_OPTIONS == "DENY"
    assert settings.SECURE_CONTENT_TYPE_NOSNIFF is True


@override_settings(ALLOWED_HOSTS=["testserver"])
def test_rota_inexistente_404_amigavel(client_leitor):
    resposta = client_leitor.get("/nao-existe")
    assert resposta.status_code == 404
    assert b"P\xc3\xa1gina n\xc3\xa3o encontrada" in resposta.content or b"404" in resposta.content


def test_html_sem_stacktrace_em_404(settings):
    settings.DEBUG = False
    client = Client(raise_request_exception=False)
    resposta = client.get("/rota-que-nao-existe")
    assert resposta.status_code == 404
    assert b"Traceback" not in resposta.content


def test_admin_restrito_para_anonimo_e_nao_staff(client, usuario_leitor, usuario_superuser):
    resposta_anon = client.get("/admin/")
    assert resposta_anon.status_code == 302
    assert "/admin/login/" in resposta_anon["Location"]

    client.force_login(usuario_leitor)
    resposta_leitor = client.get("/admin/")
    assert resposta_leitor.status_code == 403

    client.force_login(usuario_superuser)
    resposta_admin = client.get("/admin/")
    assert resposta_admin.status_code == 200


def test_admin_permite_staff_do_grupo_admin(criar_usuario, client):
    staff = criar_usuario("staff_admin", "admin", is_staff=True)
    client.force_login(staff)
    resposta = client.get("/admin/")
    assert resposta.status_code == 200
