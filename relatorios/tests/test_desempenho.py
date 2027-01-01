"""Testes de desempenho leve e padrão de consulta do relatório."""

from __future__ import annotations

import time
from datetime import date, timedelta
from decimal import Decimal

import pytest

from vendas import services
from vendas.models import VendaDiariaVendedor, Vendedor

pytestmark = pytest.mark.django_db


def test_relatorio_usa_uma_unica_consulta_agregada(cenario_volume, django_assert_num_queries):
    with django_assert_num_queries(1):
        resultado = services.vendas_por_vendedor(999, date(2025, 1, 1), date(2026, 2, 28), "mes")
    assert resultado["itens"]
    assert resultado["total"] == "4000.00"


@pytest.fixture
def cenario_volume():
    vendedor = Vendedor.objects.create(codigo=999, nome="Vendedor Volume")
    inicio = date(2025, 1, 1)
    VendaDiariaVendedor.objects.bulk_create(
        [
            VendaDiariaVendedor(
                vendedor=vendedor,
                data=inicio + timedelta(days=indice),
                valor=Decimal("10.00"),
            )
            for indice in range(400)
        ]
    )
    return vendedor


@pytest.mark.parametrize("agrupamento", ["dia", "mes"])
def test_relatorio_volume_representativo_responde_rapido(cenario_volume, agrupamento):
    inicio = time.perf_counter()
    resultado = services.vendas_por_vendedor(999, date(2025, 1, 1), date(2026, 2, 28), agrupamento)
    duracao = time.perf_counter() - inicio
    assert resultado["total"] == "4000.00"
    assert len(resultado["itens"]) == (400 if agrupamento == "dia" else 14)
    # Alvo folgado para ambiente de teste; em PostgreSQL de homologação medir p95 < 500 ms.
    assert duracao < 2.0
