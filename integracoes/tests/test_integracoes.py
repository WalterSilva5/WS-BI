"""Testes de último pedido, atalhos e higiene de URLs/estáticos."""

from __future__ import annotations

import io
import json
from pathlib import Path
from urllib.error import HTTPError, URLError

import pytest
from django.conf import settings
from django.test import override_settings

from integracoes import ultimo_pedido
from integracoes.ultimo_pedido import (
    UltimoPedidoIndisponivel,
    consultar_ultimo_pedido,
)

pytestmark = pytest.mark.django_db


class RespostaFake:
    def __init__(self, corpo: bytes | str, status: int = 200):
        self._corpo = corpo.encode("utf-8") if isinstance(corpo, str) else corpo
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, limite=-1):
        return self._corpo if limite < 0 else self._corpo[:limite]


def test_consultar_ultimo_pedido_sucesso_iso_com_fuso(monkeypatch):
    corpo = json.dumps({"ultimo_pedido": "2026-01-10T15:30:00Z"})
    monkeypatch.setattr(ultimo_pedido, "urlopen", lambda *a, **k: RespostaFake(corpo))
    resultado = consultar_ultimo_pedido(
        url="https://servico.invalid/api/ultimo_pedido", token="abc"
    )
    assert resultado["disponivel"] is True
    assert resultado["data"] == "2026-01-10"
    assert resultado["hora"] == "12:30:00"
    assert resultado["ultimo_pedido"].startswith("2026-01-10T12:30:00")
    assert resultado["texto"] == "10/01/2026 12:30:00"


@pytest.mark.parametrize(
    ("payload", "hora"),
    [
        ({"hora": "09:05"}, "09:05:00"),
        ({"horario": "23:59:59"}, "23:59:59"),
        ({"ultimo_pedido": {"hora": "08:00:00"}}, "08:00:00"),
        ("2026-01-10T15:30:00Z", "12:30:00"),
        ({"data_hora": "10/01/2026 14:45:00"}, "14:45:00"),
    ],
)
def test_consultar_ultimo_pedido_formatos(monkeypatch, payload, hora):
    monkeypatch.setattr(ultimo_pedido, "urlopen", lambda *a, **k: RespostaFake(json.dumps(payload)))
    resultado = consultar_ultimo_pedido(url="https://servico.invalid/api", backoff=0)
    assert resultado["hora"] == hora


def test_consultar_ultimo_pedido_timestamp_epoch(monkeypatch):
    monkeypatch.setattr(
        ultimo_pedido,
        "urlopen",
        lambda *a, **k: RespostaFake(json.dumps({"timestamp": 1768050000})),
    )
    resultado = consultar_ultimo_pedido(url="https://servico.invalid/api")
    assert resultado["hora"].count(":") == 2


def test_consultar_ultimo_pedido_retry_e_sucesso(monkeypatch):
    respostas = [URLError("falha"), RespostaFake(json.dumps({"hora": "10:00:00"}))]
    chamadas = []

    def fake_urlopen(*args, **kwargs):
        chamadas.append(args[0])
        item = respostas.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    monkeypatch.setattr(ultimo_pedido, "urlopen", fake_urlopen)
    resultado = consultar_ultimo_pedido(url="https://servico.invalid/api", retries=2, backoff=0)
    assert resultado["hora"] == "10:00:00"
    assert len(chamadas) == 2


def test_consultar_ultimo_pedido_timeout_esgota_retries(monkeypatch):
    chamadas = []

    def fake_urlopen(*args, **kwargs):
        chamadas.append(1)
        raise TimeoutError("timeout")

    monkeypatch.setattr(ultimo_pedido, "urlopen", fake_urlopen)
    with pytest.raises(UltimoPedidoIndisponivel, match="tempo esgotado"):
        consultar_ultimo_pedido(url="https://servico.invalid/api", retries=1, backoff=0)
    assert len(chamadas) == 2


def test_consultar_ultimo_pedido_resposta_invalida_sem_retry(monkeypatch):
    chamadas = []

    def fake_urlopen(*args, **kwargs):
        chamadas.append(1)
        return RespostaFake("não é json")

    monkeypatch.setattr(ultimo_pedido, "urlopen", fake_urlopen)
    with pytest.raises(UltimoPedidoIndisponivel, match="resposta inválida"):
        consultar_ultimo_pedido(url="https://servico.invalid/api", retries=3, backoff=0)
    assert len(chamadas) == 1


def test_consultar_ultimo_pedido_json_sem_campo(monkeypatch):
    monkeypatch.setattr(
        ultimo_pedido, "urlopen", lambda *a, **k: RespostaFake(json.dumps({"outro": 1}))
    )
    with pytest.raises(UltimoPedidoIndisponivel):
        consultar_ultimo_pedido(url="https://servico.invalid/api")


def test_consultar_ultimo_pedido_http_404_nao_retenta(monkeypatch):
    chamadas = []

    def fake_urlopen(*args, **kwargs):
        chamadas.append(1)
        raise HTTPError("https://servico.invalid/api", 404, "not found", hdrs=None, fp=io.BytesIO())

    monkeypatch.setattr(ultimo_pedido, "urlopen", fake_urlopen)
    with pytest.raises(UltimoPedidoIndisponivel, match="HTTP 404"):
        consultar_ultimo_pedido(url="https://servico.invalid/api", retries=3, backoff=0)
    assert len(chamadas) == 1


def test_consultar_ultimo_pedido_sem_url_ou_url_invalida():
    with pytest.raises(UltimoPedidoIndisponivel, match="não configurado"):
        consultar_ultimo_pedido(url="")
    with pytest.raises(UltimoPedidoIndisponivel, match="inválida"):
        consultar_ultimo_pedido(url="file:///etc/passwd")


def test_consultar_ultimo_pedido_resposta_grande(monkeypatch):
    grande = json.dumps({"hora": "10:00:00", "lixo": "x" * (70 * 1024)})
    monkeypatch.setattr(ultimo_pedido, "urlopen", lambda *a, **k: RespostaFake(grande))
    with pytest.raises(UltimoPedidoIndisponivel, match="limite"):
        consultar_ultimo_pedido(url="https://servico.invalid/api", retries=0)


# --- Endpoint proxy --------------------------------------------------------


@override_settings(WSBI_ULTIMO_PEDIDO_URL="")
def test_api_ultimo_pedido_indisponivel_503(client_leitor):
    resposta = client_leitor.get("/api/v1/ultimo-pedido")
    assert resposta.status_code == 503
    corpo = resposta.json()
    assert corpo["disponivel"] is False
    assert corpo["ultimo_pedido"] is None
    assert "não configurado" in corpo["erro"]


def test_api_ultimo_pedido_sucesso(client_leitor, monkeypatch):
    monkeypatch.setattr(
        "integracoes.views.consultar_ultimo_pedido",
        lambda: {
            "disponivel": True,
            "ultimo_pedido": "2026-01-10T12:00:00-03:00",
            "data": "2026-01-10",
            "hora": "12:00:00",
            "texto": "10/01/2026 12:00:00",
        },
    )
    resposta = client_leitor.get("/api/v1/ultimo-pedido")
    assert resposta.status_code == 200
    assert resposta.json()["hora"] == "12:00:00"


def test_api_ultimo_pedido_erro_tratado(client_leitor, monkeypatch):
    def falhar():
        raise UltimoPedidoIndisponivel("serviço fora")

    monkeypatch.setattr("integracoes.views.consultar_ultimo_pedido", falhar)
    resposta = client_leitor.get("/api/v1/ultimo-pedido")
    assert resposta.status_code == 503
    assert resposta.json()["erro"] == "serviço fora"


# --- Atalhos ---------------------------------------------------------------


@override_settings(
    WSBI_ATALHOS=[
        {
            "chave": "polibras",
            "nome": "Portal Polibras",
            "url": "https://polibras.exemplo.invalid/",
            "icone": "img/polibras.png",
            "descricao": "Portal corporativo",
        },
        {
            "chave": "sitef",
            "nome": "Sitef",
            "url": "https://sitef.exemplo.invalid/conciliacao",
            "icone": "img/sitef.png",
            "descricao": "Conciliação",
        },
        {
            "chave": "javascript",
            "nome": "Malicioso",
            "url": "javascript:alert(1)",
            "icone": "img/sitef.png",
            "descricao": "Ignorado",
        },
        {
            "chave": "vazio",
            "nome": "Sem URL",
            "url": "",
            "icone": "img/sitef.png",
            "descricao": "Ignorado",
        },
    ]
)
def test_atalhos_configurados_renderizam_links_seguros(client_leitor):
    resposta = client_leitor.get("/atalhos")
    assert resposta.status_code == 200
    html = resposta.content.decode()
    assert "https://polibras.exemplo.invalid/" in html
    assert "https://sitef.exemplo.invalid/conciliacao" in html
    assert html.count('target="_blank"') == 2
    assert html.count('rel="noopener noreferrer"') == 2
    assert "javascript:alert" not in html
    assert "Sem URL" not in html
    assert 'src="/static/img/polibras.png"' in html


@override_settings(WSBI_ATALHOS=[])
def test_atalhos_vazio_mostra_estado_vazio(client_leitor):
    resposta = client_leitor.get("/atalhos")
    assert resposta.status_code == 200
    assert b"Nenhum atalho configurado" in resposta.content


def test_atalhos_exige_login(client):
    assert client.get("/atalhos").status_code == 302


# --- Higiene de código/estáticos ------------------------------------------


def test_estaticos_locais_existem():
    raiz = Path(settings.BASE_DIR)
    for relativo in (
        "static/vendor/bootstrap.min.css",
        "static/vendor/bootstrap.bundle.min.js",
        "static/vendor/htmx.min.js",
        "static/vendor/echarts.min.js",
        "static/css/app.css",
        "static/js/dashboard.js",
        "static/js/relatorio.js",
        "static/img/polibras.png",
        "static/img/sitef.png",
    ):
        arquivo = raiz / relativo
        assert arquivo.is_file(), relativo
        assert arquivo.stat().st_size > 0, relativo


def test_sem_urls_ou_dados_fixos_legados_no_codigo_novo():
    raiz = Path(settings.BASE_DIR)
    proibidos = [
        "23.1.1.221",
        "sitefgwconciliacao",
        "localhost:8920",
        "relatorio_do_produto",
        "api_vendas_do_dia_por_vendedor",
        "api_vendas_do_dia_por_filial",
        "teste1",
        "teste2",
        "cdn.jsdelivr.net",
        "gstatic.com",
        "code.jquery.com",
    ]
    diretorios = ["templates", "core", "accounts", "vendas", "relatorios", "integracoes"]
    arquivos_extras = [
        raiz / "static/js/dashboard.js",
        raiz / "static/js/relatorio.js",
        raiz / "static/css/app.css",
    ]
    arquivos = list(arquivos_extras)
    for diretorio in diretorios:
        for caminho in (raiz / diretorio).rglob("*"):
            if caminho.is_file() and caminho.suffix in {".py", ".html", ".js", ".css", ".txt"}:
                if "tests" in caminho.parts:
                    continue
                arquivos.append(caminho)

    for arquivo in arquivos:
        conteudo = arquivo.read_text(encoding="utf-8")
        for termo in proibidos:
            assert termo not in conteudo.lower(), f"{termo} encontrado em {arquivo}"


def test_templates_nao_usam_cdn():
    raiz = Path(settings.BASE_DIR) / "templates"
    for caminho in raiz.rglob("*.html"):
        conteudo = caminho.read_text(encoding="utf-8").lower()
        assert "http://" not in conteudo, caminho
        assert "https://" not in conteudo, caminho
