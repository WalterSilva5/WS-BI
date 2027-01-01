"""Cálculo de progresso das metas de vendas frente às vendas reais."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from django.db.models import DecimalField, OuterRef, Subquery, Sum, Value
from django.db.models.functions import Coalesce

from vendas.models import MetaVenda, VendaDiariaVendedor
from vendas.services import ZERO, arredondar_moeda

STATUS_ROTULOS = {
    "atingida": "Meta atingida",
    "parcial": "Em andamento",
    "nao_iniciada": "Sem vendas no período",
}

STATUS_BADGES = {
    "atingida": "success",
    "parcial": "warning",
    "nao_iniciada": "secondary",
}

_CAMPO_SOMA = DecimalField(max_digits=20, decimal_places=2)


def calcular_percentual(realizado: Decimal, valor_meta: Decimal) -> Decimal:
    """Percentual atingido (1 casa, half-up); meta zero/negativa não divide por zero."""
    if valor_meta <= 0:
        return Decimal("0.0")
    return (realizado * Decimal("100") / valor_meta).quantize(
        Decimal("0.1"), rounding=ROUND_HALF_UP
    )


def progresso_meta(meta: MetaVenda, realizado: Decimal | None = None) -> dict:
    """Retorna realizado, meta, percentual e situação de uma meta.

    `realizado` é a soma de `VendaDiariaVendedor` do vendedor no período inclusivo
    `[data_inicial, data_final]`, arredondada em `Decimal` com 2 casas.
    """
    if realizado is None:
        realizado = (
            VendaDiariaVendedor.objects.filter(
                vendedor=meta.vendedor,
                data__range=(meta.data_inicial, meta.data_final),
            ).aggregate(total=Sum("valor"))["total"]
            or ZERO
        )
    realizado = arredondar_moeda(realizado)
    valor_meta = arredondar_moeda(meta.valor_meta)
    percentual = calcular_percentual(realizado, valor_meta)

    if valor_meta > 0 and realizado >= valor_meta:
        status = "atingida"
    elif realizado > 0:
        status = "parcial"
    else:
        status = "nao_iniciada"

    restante = max(valor_meta - realizado, ZERO)
    return {
        "meta": meta,
        "meta_id": meta.pk,
        "vendedor_codigo": meta.vendedor.codigo,
        "vendedor_nome": meta.vendedor.nome,
        "data_inicial": meta.data_inicial,
        "data_final": meta.data_final,
        "valor_meta": valor_meta,
        "realizado": realizado,
        "restante": restante,
        "percentual": percentual,
        "status": status,
        "status_rotulo": STATUS_ROTULOS[status],
        "status_badge": STATUS_BADGES[status],
    }


def contar_metas() -> int:
    """Total de metas cadastradas (usado no atalho do dashboard)."""
    return MetaVenda.objects.count()


def listar_metas_com_progresso() -> list[dict]:
    """Lista todas as metas com o realizado calculado em uma única consulta."""
    vendas_do_periodo = (
        VendaDiariaVendedor.objects.filter(
            vendedor=OuterRef("vendedor"),
            data__gte=OuterRef("data_inicial"),
            data__lte=OuterRef("data_final"),
        )
        .values("vendedor")
        .annotate(total=Sum("valor"))
        .values("total")
    )
    metas = (
        MetaVenda.objects.select_related("vendedor")
        .annotate(
            realizado_anotado=Coalesce(
                Subquery(vendas_do_periodo, output_field=_CAMPO_SOMA),
                Value(ZERO, output_field=_CAMPO_SOMA),
            )
        )
        .order_by("-data_inicial", "vendedor__nome", "vendedor__codigo")
    )
    return [progresso_meta(meta, realizado=meta.realizado_anotado) for meta in metas]
