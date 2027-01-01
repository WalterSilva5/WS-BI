"""Testes dos serviços de agregação e da API JSON v1."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from django.db.models import Sum
from django.test import override_settings

from relatorios.api import parse_data_parametro
from vendas import services
from vendas.models import Filial, VendaDiariaFilial, VendaDiariaVendedor, Vendedor

pytestmark = pytest.mark.django_db


@pytest.fixture
def cenario():
    ana = Vendedor.objects.create(codigo=101, nome="Ana Silva", email="ana@exemplo.com")
    bruno = Vendedor.objects.create(codigo=102, nome="Bruno Costa")
    Vendedor.objects.create(codigo=103, nome="Inativo", ativo=False)
    VendaDiariaVendedor.objects.create(
        vendedor=ana, data=date(2026, 1, 10), valor=Decimal("100.50")
    )
    VendaDiariaVendedor.objects.create(vendedor=ana, data=date(2026, 1, 11), valor=Decimal("50.25"))
    VendaDiariaVendedor.objects.create(vendedor=ana, data=date(2026, 2, 1), valor=Decimal("200.00"))
    VendaDiariaVendedor.objects.create(
        vendedor=bruno, data=date(2026, 1, 10), valor=Decimal("75.00")
    )
    matriz = Filial.objects.create(codigo=1, nome="Matriz")
    sul = Filial.objects.create(codigo=2, nome="Filial Sul")
    VendaDiariaFilial.objects.create(filial=matriz, data=date(2026, 1, 10), valor=Decimal("300.00"))
    VendaDiariaFilial.objects.create(filial=sul, data=date(2026, 1, 10), valor=Decimal("25.50"))
    return {"ana": ana, "bruno": bruno}


# --- Serviços -------------------------------------------------------------


def test_resumo_dia_por_vendedor(cenario):
    resumo = services.resumo_dia_por_vendedor(date(2026, 1, 10))
    assert resumo["data"] == "2026-01-10"
    assert resumo["total"] == "175.50"
    assert resumo["itens"] == [
        {"vendedor_codigo": 101, "vendedor_nome": "Ana Silva", "valor": "100.50"},
        {"vendedor_codigo": 102, "vendedor_nome": "Bruno Costa", "valor": "75.00"},
    ]


def test_resumo_dia_por_vendedor_dia_vazio():
    assert services.resumo_dia_por_vendedor(date(2026, 1, 10)) == {
        "data": "2026-01-10",
        "total": "0.00",
        "itens": [],
    }


def test_resumo_dia_por_filial_sem_fonte_configurada(cenario):
    resumo = services.resumo_dia_por_filial(date(2026, 1, 10))
    assert resumo["fonte_configurada"] is False
    assert resumo["itens"] == []
    assert resumo["total"] == "0.00"
    assert "não configurada" in resumo["mensagem"]


@override_settings(WSBI_FILIAL_FONTE_CONFIGURADA=True)
def test_resumo_dia_por_filial_configurada(cenario):
    resumo = services.resumo_dia_por_filial(date(2026, 1, 10))
    assert resumo["fonte_configurada"] is True
    assert resumo["total"] == "325.50"
    assert resumo["itens"] == [
        {"filial_codigo": 1, "filial_nome": "Matriz", "valor": "300.00"},
        {"filial_codigo": 2, "filial_nome": "Filial Sul", "valor": "25.50"},
    ]


def test_vendas_por_vendedor_agrupamento_dia(cenario):
    resultado = services.vendas_por_vendedor(101, date(2026, 1, 10), date(2026, 1, 11), "dia")
    assert resultado["total"] == "150.75"
    assert resultado["agrupamento"] == "dia"
    assert [item["rotulo_iso"] for item in resultado["itens"]] == ["2026-01-10", "2026-01-11"]
    assert [item["rotulo_br"] for item in resultado["itens"]] == ["10/01/2026", "11/01/2026"]
    assert [item["valor"] for item in resultado["itens"]] == ["100.50", "50.25"]


def test_vendas_por_vendedor_agrupamento_mes(cenario):
    resultado = services.vendas_por_vendedor(101, date(2026, 1, 1), date(2026, 2, 28), "mes")
    assert resultado["total"] == "350.75"
    assert [item["rotulo_iso"] for item in resultado["itens"]] == ["2026-01", "2026-02"]
    assert [item["rotulo_br"] for item in resultado["itens"]] == ["01/2026", "02/2026"]
    assert [item["data"] for item in resultado["itens"]] == ["2026-01-01", "2026-02-01"]
    assert [item["valor"] for item in resultado["itens"]] == ["150.75", "200.00"]


def test_vendas_por_vendedor_sem_dados_e_validacoes(cenario):
    resultado = services.vendas_por_vendedor(102, date(2026, 2, 1), date(2026, 2, 28), "dia")
    assert resultado["itens"] == []
    assert resultado["total"] == "0.00"

    with pytest.raises(ValueError, match="Agrupamento inválido"):
        services.vendas_por_vendedor(101, date(2026, 1, 1), date(2026, 1, 31), "semana")
    with pytest.raises(ValueError, match="data inicial"):
        services.vendas_por_vendedor(101, date(2026, 2, 1), date(2026, 1, 1), "dia")


def test_arredondar_moeda_half_up():
    assert services.arredondar_moeda("10.005") == Decimal("10.01")
    assert services.arredondar_moeda("10.004") == Decimal("10.00")
    assert services.formatar_moeda(Decimal("1234.5")) == "1234.50"


# --- API vendas do dia -----------------------------------------------------


def test_api_dia_por_vendedor_com_dados(client_leitor, cenario):
    resposta = client_leitor.get("/api/v1/vendas/dia-por-vendedor?data=2026-01-10")
    assert resposta.status_code == 200
    corpo = resposta.json()
    assert corpo["data"] == "2026-01-10"
    assert corpo["total"] == "175.50"
    assert [item["vendedor_codigo"] for item in corpo["itens"]] == [101, 102]
    soma_direta = VendaDiariaVendedor.objects.filter(data="2026-01-10").aggregate(
        total=Sum("valor")
    )["total"]
    assert f"{Decimal(soma_direta):.2f}" == corpo["total"]


def test_api_dia_por_vendedor_vazio_e_data_omitida(client_leitor, cenario):
    resposta_vazia = client_leitor.get("/api/v1/vendas/dia-por-vendedor?data=2026-03-01")
    assert resposta_vazia.status_code == 200
    assert resposta_vazia.json() == {"data": "2026-03-01", "total": "0.00", "itens": []}

    hoje = services.hoje()
    ana = cenario["ana"]
    VendaDiariaVendedor.objects.create(vendedor=ana, data=hoje, valor=Decimal("42.10"))
    resposta_hoje = client_leitor.get("/api/v1/vendas/dia-por-vendedor")
    assert resposta_hoje.status_code == 200
    assert resposta_hoje.json()["data"] == hoje.isoformat()
    assert resposta_hoje.json()["total"] == "42.10"


@pytest.mark.parametrize(
    "valor",
    [
        "10/01/2026",
        "2026-13-01",
        "2026-02-30",
        "2026-01-10' OR 1=1--",
        "20260110",
        "2026-01-10; DROP TABLE vendas_vendedor",
    ],
)
def test_api_dia_por_vendedor_data_invalida_400(client_leitor, valor):
    resposta = client_leitor.get("/api/v1/vendas/dia-por-vendedor", {"data": valor})
    assert resposta.status_code == 400
    assert resposta.json()["erro"] == "Data inválida; use o formato AAAA-MM-DD."


def test_api_dia_por_filial_estado_nao_configurado(client_leitor, cenario):
    resposta = client_leitor.get("/api/v1/vendas/dia-por-filial?data=2026-01-10")
    assert resposta.status_code == 200
    corpo = resposta.json()
    assert corpo["fonte_configurada"] is False
    assert corpo["itens"] == []
    assert corpo["total"] == "0.00"


@override_settings(WSBI_FILIAL_FONTE_CONFIGURADA=True)
def test_api_dia_por_filial_com_dados(client_leitor, cenario):
    resposta = client_leitor.get("/api/v1/vendas/dia-por-filial?data=2026-01-10")
    assert resposta.status_code == 200
    corpo = resposta.json()
    assert corpo["fonte_configurada"] is True
    assert corpo["total"] == "325.50"
    assert corpo["itens"][0] == {
        "filial_codigo": 1,
        "filial_nome": "Matriz",
        "valor": "300.00",
    }


def test_parse_data_parametro():
    assert parse_data_parametro(None) == (services.hoje(), None)
    assert parse_data_parametro("2026-01-10") == (date(2026, 1, 10), None)
    assert parse_data_parametro("x")[1] is not None


# --- API relatório ---------------------------------------------------------


def test_api_relatorio_vendas_por_vendedor_dia_e_mes(client_leitor, cenario):
    resposta = client_leitor.get(
        "/api/v1/relatorios/vendas-por-vendedor",
        {
            "vendedor": "101",
            "data_inicial": "2026-01-01",
            "data_final": "2026-02-28",
            "agrupar": "mes",
        },
    )
    assert resposta.status_code == 200
    corpo = resposta.json()
    assert corpo["vendedor_codigo"] == 101
    assert corpo["vendedor_nome"] == "Ana Silva"
    assert corpo["agrupamento"] == "mes"
    assert corpo["total"] == "350.75"
    assert [item["rotulo_iso"] for item in corpo["itens"]] == ["2026-01", "2026-02"]
    assert [item["valor"] for item in corpo["itens"]] == ["150.75", "200.00"]

    direto = VendaDiariaVendedor.objects.filter(
        vendedor__codigo=101,
        data__range=(date(2026, 1, 1), date(2026, 2, 28)),
    ).aggregate(total=Sum("valor"))["total"]
    assert f"{Decimal(direto):.2f}" == corpo["total"]


@pytest.mark.parametrize(
    ("params", "campo_esperado"),
    [
        ({}, "vendedor"),
        (
            {
                "vendedor": "999",
                "data_inicial": "2026-01-01",
                "data_final": "2026-01-31",
                "agrupar": "dia",
            },
            "vendedor",
        ),
        (
            {
                "vendedor": "103",
                "data_inicial": "2026-01-01",
                "data_final": "2026-01-31",
                "agrupar": "dia",
            },
            "vendedor",
        ),
        (
            {
                "vendedor": "101",
                "data_inicial": "2026-02-01",
                "data_final": "2026-01-01",
                "agrupar": "dia",
            },
            "data_final",
        ),
        (
            {
                "vendedor": "101",
                "data_inicial": "01/02/2026",
                "data_final": "2026-02-28",
                "agrupar": "dia",
            },
            "data_inicial",
        ),
        (
            {
                "vendedor": "101",
                "data_inicial": "2026-01-01",
                "data_final": "2026-01-31",
                "agrupar": "semana",
            },
            "agrupar",
        ),
    ],
)
def test_api_relatorio_parametros_invalidos(client_leitor, cenario, params, campo_esperado):
    resposta = client_leitor.get("/api/v1/relatorios/vendas-por-vendedor", params)
    assert resposta.status_code == 400
    corpo = resposta.json()
    assert corpo["erro"] == "Parâmetros inválidos."
    assert campo_esperado in corpo["campos"]


@override_settings(WSBI_RELATORIO_MAX_DIAS=10)
def test_api_relatorio_limite_de_periodo(client_leitor, cenario):
    resposta = client_leitor.get(
        "/api/v1/relatorios/vendas-por-vendedor",
        {
            "vendedor": "101",
            "data_inicial": "2026-01-01",
            "data_final": "2026-01-31",
            "agrupar": "dia",
        },
    )
    assert resposta.status_code == 400
    assert "período máximo" in resposta.json()["campos"]["data_final"][0].lower()


@pytest.mark.parametrize(
    "payload",
    [
        "' OR 1=1--",
        "101; DROP TABLE vendas_vendedor;",
        "1 UNION SELECT senha FROM auth_user",
        "101' OR '1'='1",
    ],
)
def test_api_relatorio_sql_injection_retorna_400_sem_alterar_banco(client_leitor, cenario, payload):
    total_antes = VendaDiariaVendedor.objects.count()
    resposta = client_leitor.get(
        "/api/v1/relatorios/vendas-por-vendedor",
        {
            "vendedor": payload,
            "data_inicial": "2026-01-01",
            "data_final": "2026-01-31",
            "agrupar": "dia",
        },
    )
    assert resposta.status_code == 400
    assert "vendedor" in resposta.json()["campos"]
    assert VendaDiariaVendedor.objects.count() == total_antes

    resposta_data = client_leitor.get(
        "/api/v1/relatorios/vendas-por-vendedor",
        {
            "vendedor": "101",
            "data_inicial": "' OR 1=1--",
            "data_final": "2026-01-31",
            "agrupar": "dia",
        },
    )
    assert resposta_data.status_code == 400
    assert "data_inicial" in resposta_data.json()["campos"]


def test_api_relatorio_registra_auditoria_sem_pii(client_leitor, cenario, caplog):
    import logging

    with caplog.at_level(logging.INFO, logger="wsbi.auditoria"):
        resposta = client_leitor.get(
            "/api/v1/relatorios/vendas-por-vendedor",
            {
                "vendedor": "101",
                "data_inicial": "2026-01-01",
                "data_final": "2026-01-31",
                "agrupar": "dia",
            },
        )
    assert resposta.status_code == 200
    registros = [
        r for r in caplog.records if getattr(r, "event", "") == "relatorio_vendas_por_vendedor"
    ]
    assert len(registros) == 1
    registro = registros[0]
    assert registro.vendedor_codigo == 101
    assert registro.data_inicial == "2026-01-01"
    assert registro.data_final == "2026-01-31"
    assert registro.agrupamento == "dia"
    assert "Ana Silva" not in registro.getMessage()
    assert "ana@exemplo.com" not in registro.getMessage()
