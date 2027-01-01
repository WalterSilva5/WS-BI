"""Views operacionais: healthz, readyz e páginas de erro amigáveis."""

from __future__ import annotations

import logging

from django.db import DatabaseError, connection
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.cache import never_cache

logger = logging.getLogger("wsbi.health")


@never_cache
def healthz(request):
    """Liveness: processo web vivo, sem consultar dependências."""
    return JsonResponse({"status": "ok"})


@never_cache
def readyz(request):
    """Readiness: verifica conectividade com o banco de dados."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except DatabaseError:
        logger.exception("falha na verificação de prontidão do banco")
        return JsonResponse({"status": "indisponivel", "banco": "erro"}, status=503)
    return JsonResponse({"status": "ok", "banco": "ok"})


def erro_403(request, exception=None):
    return render(request, "errors/403.html", status=403)


def erro_404(request, exception=None):
    return render(request, "errors/404.html", status=404)


def erro_500(request):
    return render(request, "errors/500.html", status=500)
