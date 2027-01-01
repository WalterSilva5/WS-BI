"""Classificação de validade e consultas dos alertas de vencimento (30 dias)."""

from __future__ import annotations

from datetime import date, timedelta

from django.db.models import Count, Q

from vendas.models import ProdutoVencimento
from vendas.services import hoje

DIAS_ALERTA_VENCIMENTO = 30


def classificar_validade(data_validade: date, referencia: date | None = None) -> dict:
    """Classifica a validade em vencido, vence hoje, a vencer (<=30 dias) ou ok."""
    referencia = referencia or hoje()
    dias = (data_validade - referencia).days

    if dias < 0:
        quantidade = abs(dias)
        rotulo = "Vencido há 1 dia" if quantidade == 1 else f"Vencido há {quantidade} dias"
        return {"status": "vencido", "dias": dias, "rotulo": rotulo, "badge": "danger"}
    if dias == 0:
        return {"status": "vence_hoje", "dias": 0, "rotulo": "Vence hoje", "badge": "warning"}
    if dias <= DIAS_ALERTA_VENCIMENTO:
        rotulo = "Vence em 1 dia" if dias == 1 else f"Vence em {dias} dias"
        return {"status": "a_vencer", "dias": dias, "rotulo": rotulo, "badge": "warning"}
    return {"status": "ok", "dias": dias, "rotulo": "OK", "badge": "success"}


def _item_classificado(produto: ProdutoVencimento, referencia: date) -> dict:
    classificacao = classificar_validade(produto.data_validade, referencia)
    return {
        "produto": produto,
        "id": produto.pk,
        "nome": produto.nome,
        "lote": produto.lote,
        "filial": produto.filial,
        "quantidade": produto.quantidade,
        "data_validade": produto.data_validade,
        **classificacao,
    }


def listar_produtos_vencimento(
    referencia: date | None = None, apenas_alertas: bool = False
) -> list[dict]:
    """Lista itens cadastrados com classificação; com `apenas_alertas`, filtra <=30 dias."""
    referencia = referencia or hoje()
    consulta = ProdutoVencimento.objects.select_related("filial").order_by(
        "data_validade", "nome", "id"
    )
    if apenas_alertas:
        limite = referencia + timedelta(days=DIAS_ALERTA_VENCIMENTO)
        consulta = consulta.filter(data_validade__lte=limite)
    return [_item_classificado(produto, referencia) for produto in consulta]


def resumo_alertas(referencia: date | None = None) -> dict:
    """Contagens para os cards de alerta (vencidos, hoje, a vencer em até 30 dias)."""
    referencia = referencia or hoje()
    limite = referencia + timedelta(days=DIAS_ALERTA_VENCIMENTO)
    agregado = ProdutoVencimento.objects.aggregate(
        total=Count("id"),
        vencidos=Count("id", filter=Q(data_validade__lt=referencia)),
        vencem_hoje=Count("id", filter=Q(data_validade=referencia)),
        a_vencer=Count("id", filter=Q(data_validade__gt=referencia, data_validade__lte=limite)),
    )
    agregado["total_alertas"] = (
        agregado["vencidos"] + agregado["vencem_hoje"] + agregado["a_vencer"]
    )
    agregado["referencia"] = referencia
    agregado["limite"] = limite
    return agregado
