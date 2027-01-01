"""Middlewares de correlação de requisição, log e cabeçalhos de segurança."""

from __future__ import annotations

import logging
import re
import time
import uuid

from core.logging import request_id_var

logger = logging.getLogger("wsbi.http")

_REQUEST_ID_SEGURO = re.compile(r"^[A-Za-z0-9._-]{1,64}$")

_POLITICA_CSP = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; "
    "font-src 'self'; "
    "connect-src 'self'; "
    "form-action 'self'; "
    "frame-ancestors 'none'; "
    "base-uri 'self'; "
    "object-src 'none'"
)


class RequestContextMiddleware:
    """Propaga um request-id e registra cada requisição em JSON sem query string/PII."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        recebido = request.headers.get("X-Request-ID", "")
        request_id = recebido if _REQUEST_ID_SEGURO.match(recebido) else uuid.uuid4().hex
        request.request_id = request_id
        token = request_id_var.set(request_id)
        inicio = time.monotonic()
        status = 500
        try:
            response = self.get_response(request)
            status = response.status_code
            response["X-Request-ID"] = request_id
            return response
        finally:
            duracao_ms = round((time.monotonic() - inicio) * 1000, 2)
            # Não registra query string: filtros de relatório podem conter dados de negócio.
            logger.info(
                "requisição concluída",
                extra={
                    "event": "http_request",
                    "method": request.method,
                    "path": request.path,
                    "status": status,
                    "duration_ms": duracao_ms,
                    "request_id": request_id,
                },
            )
            request_id_var.reset(token)


class SecurityHeadersMiddleware:
    """Aplica CSP básica e Permissions-Policy além dos headers do SecurityMiddleware."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        response.setdefault("Content-Security-Policy", _POLITICA_CSP)
        response.setdefault(
            "Permissions-Policy",
            "camera=(), microphone=(), geolocation=(), payment=()",
        )
        return response
