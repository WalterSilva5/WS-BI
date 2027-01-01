"""API JSON v1: vendas do dia e relatório por vendedor."""

from __future__ import annotations

import logging
import re
from datetime import date

from django.http import JsonResponse
from django.views.decorators.http import require_GET

from accounts.decorators import perfil_negocio
from relatorios.forms import FormularioRelatorio
from vendas import services

logger = logging.getLogger("wsbi.auditoria")

_RE_DATA_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def parse_data_parametro(valor: str | None) -> tuple[date | None, str | None]:
    """Valida `data=YYYY-MM-DD`; ausente usa a data de negócio de hoje."""
    if valor is None or valor == "":
        return services.hoje(), None
    if not _RE_DATA_ISO.match(valor):
        return None, "Data inválida; use o formato AAAA-MM-DD."
    try:
        return date.fromisoformat(valor), None
    except ValueError:
        return None, "Data inválida; use o formato AAAA-MM-DD."


def registrar_auditoria_relatorio(
    request, vendedor_codigo: int, data_inicial, data_final, agrupamento: str, resultado: dict
) -> None:
    """Registra quem consultou o relatório e os filtros, sem nomes/e-mails de vendedores."""
    logger.info(
        "relatório de vendas por vendedor consultado",
        extra={
            "event": "relatorio_vendas_por_vendedor",
            "usuario_id": request.user.pk,
            "vendedor_codigo": vendedor_codigo,
            "data_inicial": str(data_inicial),
            "data_final": str(data_final),
            "agrupamento": agrupamento,
            "registros": len(resultado["itens"]),
            "total": resultado["total"],
        },
    )


@perfil_negocio
@require_GET
def dia_por_vendedor(request):
    data, erro = parse_data_parametro(request.GET.get("data"))
    if erro:
        return JsonResponse({"erro": erro}, status=400)
    return JsonResponse(services.resumo_dia_por_vendedor(data))


@perfil_negocio
@require_GET
def dia_por_filial(request):
    data, erro = parse_data_parametro(request.GET.get("data"))
    if erro:
        return JsonResponse({"erro": erro}, status=400)
    return JsonResponse(services.resumo_dia_por_filial(data))


@perfil_negocio
@require_GET
def vendas_por_vendedor_api(request):
    form = FormularioRelatorio(data=request.GET)
    if not form.is_valid():
        erros = {campo: [str(e) for e in lista] for campo, lista in form.errors.items()}
        return JsonResponse({"erro": "Parâmetros inválidos.", "campos": erros}, status=400)

    vendedor = form.cleaned_data["vendedor"]
    data_inicial = form.cleaned_data["data_inicial"]
    data_final = form.cleaned_data["data_final"]
    agrupamento = form.cleaned_data["agrupar"]
    resultado = services.vendas_por_vendedor(vendedor.codigo, data_inicial, data_final, agrupamento)
    resultado["vendedor_nome"] = vendedor.nome
    registrar_auditoria_relatorio(
        request, vendedor.codigo, data_inicial, data_final, agrupamento, resultado
    )
    return JsonResponse(resultado)
