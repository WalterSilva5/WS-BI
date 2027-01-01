"""Views de atalhos e do proxy de último pedido."""

from __future__ import annotations

from urllib.parse import urlparse

from django.conf import settings
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET

from accounts.decorators import perfil_negocio
from integracoes.ultimo_pedido import UltimoPedidoIndisponivel, consultar_ultimo_pedido


def atalhos_configurados() -> list[dict]:
    """Retorna apenas atalhos com URL http(s) válida configurada por ambiente."""
    itens = []
    for atalho in settings.WSBI_ATALHOS:
        url = (atalho.get("url") or "").strip()
        if not url:
            continue
        esquema = urlparse(url).scheme.lower()
        if esquema not in {"http", "https"}:
            continue
        itens.append({**atalho, "url": url})
    return itens


@perfil_negocio
@require_GET
def atalhos(request):
    return render(
        request,
        "atalhos.html",
        {"atalhos": atalhos_configurados(), "titulo": "Atalhos"},
    )


@perfil_negocio
@require_GET
def api_ultimo_pedido(request):
    try:
        resultado = consultar_ultimo_pedido()
    except UltimoPedidoIndisponivel as exc:
        return JsonResponse(
            {
                "disponivel": False,
                "ultimo_pedido": None,
                "data": None,
                "hora": None,
                "texto": None,
                "erro": str(exc),
            },
            status=503,
        )
    return JsonResponse(resultado)
