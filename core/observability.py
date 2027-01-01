"""Inicialização opcional do Sentry com scrubbing de dados sensíveis."""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)

_CHAVES_SENSIVEIS = {
    "password",
    "passwd",
    "senha",
    "secret",
    "secret_key",
    "token",
    "authorization",
    "cookie",
    "set-cookie",
    "sessionid",
    "csrfmiddlewaretoken",
}


def _limpar(valor: Any) -> Any:
    """Remove recursivamente chaves sensíveis de estruturas antes do envio ao Sentry."""
    if isinstance(valor, dict):
        return {
            chave: ("[REDACTED]" if str(chave).lower() in _CHAVES_SENSIVEIS else _limpar(conteudo))
            for chave, conteudo in valor.items()
        }
    if isinstance(valor, list):
        return [_limpar(item) for item in valor]
    if isinstance(valor, tuple):
        return tuple(_limpar(item) for item in valor)
    return valor


def scrub_event(event: dict[str, Any], hint: dict[str, Any] | None = None) -> dict[str, Any]:
    """Função `before_send` do Sentry: remove PII/segredos de headers e dados extras."""
    del hint
    evento = _limpar(event)
    request = evento.get("request")
    if isinstance(request, dict):
        if "headers" in request:
            request["headers"] = _limpar(request["headers"])
        if "cookies" in request:
            request["cookies"] = "[REDACTED]"
        if "data" in request:
            request["data"] = _limpar(request["data"])
    return evento


def init_sentry(dsn: str, environment: str, traces_sample_rate: float = 0.0) -> bool:
    """Inicializa o Sentry apenas quando há DSN configurado; nunca envia PII por padrão."""
    if not dsn:
        return False
    try:
        import sentry_sdk
    except ImportError:  # pragma: no cover - dependência opcional em runtime
        logger.warning("Sentry configurado, mas o pacote sentry-sdk não está instalado.")
        return False

    sentry_sdk.init(
        dsn=dsn,
        environment=environment,
        send_default_pii=False,
        traces_sample_rate=traces_sample_rate,
        before_send=scrub_event,
    )
    return True
