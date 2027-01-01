"""Testes das telas SSR: dashboard, menu, relatório e compatibilidade."""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal
from html.parser import HTMLParser

import pytest
from django.test import Client, override_settings

from vendas import services
from vendas.models import VendaDiariaVendedor, Vendedor

pytestmark = pytest.mark.django_db


@pytest.fixture
def vendas_hoje():
    ana = Vendedor.objects.create(codigo=101, nome="Ana Silva", email="ana@exemplo.com")
    bruno = Vendedor.objects.create(codigo=102, nome="Bruno Costa")
    hoje = services.hoje()
    VendaDiariaVendedor.objects.create(vendedor=ana, data=hoje, valor=Decimal("100.50"))
    VendaDiariaVendedor.objects.create(vendedor=bruno, data=hoje, valor=Decimal("75.00"))
    return {"ana": ana, "bruno": bruno, "hoje": hoje}


class ColetorDeIds(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = []

    def handle_starttag(self, tag, attrs):
        for nome, valor in attrs:
            if nome == "id" and valor:
                self.ids.append(valor)


def ids_do_html(html: str) -> list[str]:
    coletor = ColetorDeIds()
    coletor.feed(html)
    return coletor.ids


def test_dashboard_exige_login(client):
    resposta = client.get("/")
    assert resposta.status_code == 302
    assert resposta["Location"].startswith("/login/")


def test_dashboard_mostra_dados_reais_e_totais(client_leitor, vendas_hoje):
    resposta = client_leitor.get("/")
    assert resposta.status_code == 200
    html = resposta.content.decode()
    assert "Relatório do dia" in html
    assert "Ana Silva" in html
    assert "Bruno Costa" in html
    assert "R$ 175,50" in html
    assert "Fonte de vendas por filial não configurada" in html
    assert 'id="dashboard-dados"' in html
    assert "/static/vendor/echarts.min.js" in html
    assert "/static/js/dashboard.js" in html
    assert "relatorio_do_produto" not in html
    assert "teste1" not in html
    assert "teste2" not in html
    assert "localhost" not in html
    assert "23.1.1.221" not in html

    ids = ids_do_html(html)
    assert len(ids) == len(set(ids))


def test_dashboard_seleciona_data_e_ignora_data_invalida(client_leitor, vendas_hoje):
    data = date(2026, 3, 15)
    ana = vendas_hoje["ana"]
    VendaDiariaVendedor.objects.create(vendedor=ana, data=data, valor=Decimal("55.00"))

    resposta = client_leitor.get("/", {"data": "2026-03-15"})
    assert resposta.status_code == 200
    html = resposta.content.decode()
    assert "15/03/2026" in html
    assert "R$ 55,00" in html
    assert "Ana Silva" in html

    resposta_invalida = client_leitor.get("/", {"data": "data-invalida"})
    assert resposta_invalida.status_code == 200
    assert vendas_hoje["hoje"].strftime("%d/%m/%Y") in resposta_invalida.content.decode()


def test_dashboard_escapa_conteudo_de_vendedor(client_leitor):
    hoje = services.hoje()
    vendedor = Vendedor.objects.create(codigo=555, nome="<script>alert(1)</script>")
    VendaDiariaVendedor.objects.create(vendedor=vendedor, data=hoje, valor=Decimal("1.00"))
    resposta = client_leitor.get("/")
    html = resposta.content.decode()
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html


def test_menu_relatorios_apenas_com_rotas_existentes(client_leitor):
    resposta = client_leitor.get("/relatorios")
    assert resposta.status_code == 200
    html = resposta.content.decode()
    assert "Vendas por vendedor" in html
    assert "/relatorios/vendas-por-vendedor" in html
    assert "OPÇÃO" not in html
    assert "Ferramentas" not in html


def test_relatorio_get_renderiza_formulario(client_leitor, vendas_hoje):
    resposta = client_leitor.get("/relatorios/vendas-por-vendedor")
    assert resposta.status_code == 200
    html = resposta.content.decode()
    assert 'name="csrfmiddlewaretoken"' in html
    assert 'name="vendedor"' in html
    assert "Ana Silva" in html
    assert 'name="data_inicial"' in html
    assert 'name="data_final"' in html
    assert 'name="agrupar"' in html
    assert "Inativo" not in html


def test_relatorio_post_valido_renderiza_grafico_tabela_e_total(client_leitor, vendas_hoje):
    hoje = vendas_hoje["hoje"]
    inicio = hoje.replace(day=1)
    resposta = client_leitor.post(
        "/relatorios/vendas-por-vendedor",
        {
            "vendedor": "101",
            "data_inicial": inicio.isoformat(),
            "data_final": hoje.isoformat(),
            "agrupar": "dia",
        },
    )
    assert resposta.status_code == 200
    html = resposta.content.decode()
    assert "Ana Silva" in html
    assert "R$ 100,50" in html
    assert 'id="dados-relatorio"' in html
    assert "/static/js/relatorio.js" in html
    assert hoje.strftime("%d/%m/%Y") in html
    assert "Total do período" in html
    ids = ids_do_html(html)
    assert len(ids) == len(set(ids))

    resposta_mes = client_leitor.post(
        "/relatorios/vendas-por-vendedor",
        {
            "vendedor": "101",
            "data_inicial": inicio.isoformat(),
            "data_final": hoje.isoformat(),
            "agrupar": "mes",
        },
    )
    assert resposta_mes.status_code == 200
    html_mes = resposta_mes.content.decode()
    assert "R$ 100,50" in html_mes
    assert hoje.strftime("%m/%Y") in html_mes


def test_relatorio_post_sem_dados_exibe_estado_vazio(client_leitor, vendas_hoje):
    resposta = client_leitor.post(
        "/relatorios/vendas-por-vendedor",
        {
            "vendedor": "101",
            "data_inicial": "2020-01-01",
            "data_final": "2020-01-31",
            "agrupar": "dia",
        },
    )
    assert resposta.status_code == 200
    html = resposta.content.decode()
    assert "R$ 0,00" in html
    assert "Nenhuma venda encontrada" in html


def test_relatorio_post_invalido_retorna_400_com_mensagens(client_leitor, vendas_hoje):
    resposta = client_leitor.post(
        "/relatorios/vendas-por-vendedor",
        {
            "vendedor": "101",
            "data_inicial": "2026-02-01",
            "data_final": "2026-01-01",
            "agrupar": "dia",
        },
    )
    assert resposta.status_code == 400
    assert b"A data final deve ser maior ou igual" in resposta.content

    resposta_sem_vendedor = client_leitor.post(
        "/relatorios/vendas-por-vendedor",
        {"data_inicial": "2026-01-01", "data_final": "2026-01-31", "agrupar": "dia"},
    )
    assert resposta_sem_vendedor.status_code == 400
    assert b"Selecione um vendedor" in resposta_sem_vendedor.content

    resposta_agrupamento = client_leitor.post(
        "/relatorios/vendas-por-vendedor",
        {
            "vendedor": "101",
            "data_inicial": "2026-01-01",
            "data_final": "2026-01-31",
            "agrupar": "semana",
        },
    )
    assert resposta_agrupamento.status_code == 400
    assert b"Agrupamento inv" in resposta_agrupamento.content


@override_settings(WSBI_RELATORIO_MAX_DIAS=10)
def test_relatorio_post_respeita_limite_de_periodo(client_leitor, vendas_hoje):
    resposta = client_leitor.post(
        "/relatorios/vendas-por-vendedor",
        {
            "vendedor": "101",
            "data_inicial": "2026-01-01",
            "data_final": "2026-01-31",
            "agrupar": "dia",
        },
    )
    assert resposta.status_code == 400
    assert b"per\xc3\xadodo m\xc3\xa1ximo" in resposta.content


def test_relatorio_post_exige_csrf(usuario_leitor, vendas_hoje):
    client_sem_csrf = Client(enforce_csrf_checks=True)
    client_sem_csrf.force_login(usuario_leitor)
    resposta = client_sem_csrf.post(
        "/relatorios/vendas-por-vendedor",
        {
            "vendedor": "101",
            "data_inicial": "2026-01-01",
            "data_final": "2026-01-31",
            "agrupar": "dia",
        },
    )
    assert resposta.status_code == 403


def test_relatorio_com_csrf_valido(usuario_leitor, vendas_hoje):
    client = Client(enforce_csrf_checks=True)
    client.force_login(usuario_leitor)
    pagina = client.get("/relatorios/vendas-por-vendedor")
    token = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', pagina.content.decode()).group(
        1
    )
    resposta = client.post(
        "/relatorios/vendas-por-vendedor",
        {
            "csrfmiddlewaretoken": token,
            "vendedor": "101",
            "data_inicial": "2026-01-01",
            "data_final": "2026-01-31",
            "agrupar": "dia",
        },
    )
    assert resposta.status_code == 200


def test_rota_legada_redireciona_permanentemente(client_leitor):
    resposta = client_leitor.get("/relatorios/vendas_por_vendedor")
    assert resposta.status_code == 301
    assert resposta["Location"] == "/relatorios/vendas-por-vendedor"


def test_rotas_antigas_de_api_e_placeholders_removidas(client_leitor):
    for rota in (
        "/api/api_vendas_do_dia_por_vendedor",
        "/api/api_vendas_do_dia_por_filial",
        "/alertas",
        "/ferramentas",
    ):
        assert client_leitor.get(rota).status_code == 404, rota
