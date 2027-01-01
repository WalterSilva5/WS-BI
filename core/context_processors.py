"""Context processor com configurações não sensíveis expostas ao template."""

from __future__ import annotations

from django.conf import settings


def configuracao(request) -> dict:
    return {
        "wsbi_versao": settings.WSBI_VERSAO,
        "dashboard_polling_seconds": settings.WSBI_DASHBOARD_POLLING_SECONDS,
    }
