"""Serviços de agregação de vendas (ORM parametrizado, valores em Decimal)."""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings
from django.db.models import DateField, Sum
from django.db.models.functions import TruncDay, TruncMonth
from django.utils import timezone

from vendas.models import VendaDiariaFilial, VendaDiariaVendedor

CENTAVO = Decimal("0.01")
ZERO = Decimal("0.00")


def arredondar_moeda(valor: Decimal | int | float | str) -> Decimal:
    """Converte para Decimal com 2 casas usando arredondamento half-up."""
    return Decimal(str(valor)).quantize(CENTAVO, rounding=ROUND_HALF_UP)


def formatar_moeda(valor: Decimal) -> str:
    return str(arredondar_moeda(valor))


def hoje() -> date:
    """Data de negócio no fuso configurado (America/Sao_Paulo)."""
    return timezone.localdate()


def resumo_dia_por_vendedor(data: date | None = None) -> dict:
    """Retorna o contrato JSON de vendas do dia agregadas por vendedor."""
    data = data or hoje()
    linhas = (
        VendaDiariaVendedor.objects.filter(data=data)
        .values("vendedor__codigo", "vendedor__nome")
        .annotate(total=Sum("valor"))
        .order_by("-total", "vendedor__codigo")
    )
    itens = [
        {
            "vendedor_codigo": linha["vendedor__codigo"],
            "vendedor_nome": linha["vendedor__nome"],
            "valor": formatar_moeda(linha["total"] or ZERO),
        }
        for linha in linhas
    ]
    total = sum((Decimal(item["valor"]) for item in itens), ZERO)
    return {
        "data": data.isoformat(),
        "total": formatar_moeda(total),
        "itens": itens,
    }


def resumo_dia_por_filial(data: date | None = None) -> dict:
    """Retorna vendas do dia por filial; sem fonte configurada, degrada explicitamente."""
    data = data or hoje()
    if not settings.WSBI_FILIAL_FONTE_CONFIGURADA:
        return {
            "data": data.isoformat(),
            "total": "0.00",
            "itens": [],
            "fonte_configurada": False,
            "mensagem": "Fonte de vendas por filial não configurada.",
        }

    linhas = (
        VendaDiariaFilial.objects.filter(data=data)
        .values("filial__codigo", "filial__nome")
        .annotate(total=Sum("valor"))
        .order_by("-total", "filial__codigo")
    )
    itens = [
        {
            "filial_codigo": linha["filial__codigo"],
            "filial_nome": linha["filial__nome"],
            "valor": formatar_moeda(linha["total"] or ZERO),
        }
        for linha in linhas
    ]
    total = sum((Decimal(item["valor"]) for item in itens), ZERO)
    return {
        "data": data.isoformat(),
        "total": formatar_moeda(total),
        "itens": itens,
        "fonte_configurada": True,
        "mensagem": None,
    }


def _rotulo_iso(bucket: date, agrupamento: str) -> tuple[str, date]:
    if isinstance(bucket, str):  # pragma: no cover - drivers exóticos
        bucket = date.fromisoformat(bucket[:10])
    if agrupamento == "mes":
        return bucket.strftime("%Y-%m"), bucket.replace(day=1)
    return bucket.isoformat(), bucket


def _rotulo_br(bucket: date, agrupamento: str) -> str:
    if agrupamento == "mes":
        return bucket.strftime("%m/%Y")
    return bucket.strftime("%d/%m/%Y")


def vendas_por_vendedor(
    codigo_vendedor: int,
    data_inicial: date,
    data_final: date,
    agrupamento: str = "dia",
) -> dict:
    """Série agregada por dia ou mês para um vendedor (chave natural `codigo`).

    O agrupamento é feito no banco via TruncDay/TruncMonth sobre o índice
    composto (vendedor, data) da UniqueConstraint. Nenhuma entrada é interpolada
    em SQL.
    """
    if agrupamento not in {"dia", "mes"}:
        raise ValueError("Agrupamento inválido; use 'dia' ou 'mes'.")
    if data_inicial > data_final:
        raise ValueError("A data inicial deve ser menor ou igual à data final.")

    funcao = TruncMonth if agrupamento == "mes" else TruncDay
    linhas = (
        VendaDiariaVendedor.objects.filter(
            vendedor__codigo=codigo_vendedor,
            data__range=(data_inicial, data_final),
        )
        .annotate(bucket=funcao("data", output_field=DateField()))
        .values("bucket")
        .annotate(total=Sum("valor"))
        .order_by("bucket")
    )

    itens = []
    for linha in linhas:
        rotulo_iso, data_ref = _rotulo_iso(linha["bucket"], agrupamento)
        valor = arredondar_moeda(linha["total"] or ZERO)
        itens.append(
            {
                "rotulo_iso": rotulo_iso,
                "data": data_ref.isoformat(),
                "rotulo_br": _rotulo_br(data_ref, agrupamento),
                "valor": formatar_moeda(valor),
            }
        )

    total = sum((Decimal(item["valor"]) for item in itens), ZERO)
    return {
        "vendedor_codigo": int(codigo_vendedor),
        "data_inicial": data_inicial.isoformat(),
        "data_final": data_final.isoformat(),
        "agrupamento": agrupamento,
        "total": formatar_moeda(total),
        "itens": itens,
    }
