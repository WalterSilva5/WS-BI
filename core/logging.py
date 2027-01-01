"""Logging estruturado em JSON, sem dados pessoais ou segredos."""

from __future__ import annotations

import contextvars
import json
import logging
from datetime import UTC, datetime
from typing import Any

request_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="-")

# Campos extras permitidos no log. Qualquer outro atributo é ignorado para evitar
# vazamento acidental de PII/segredos por `extra`.
_CAMPOS_PERMITIDOS = frozenset(
    {
        "event",
        "method",
        "path",
        "status",
        "duration_ms",
        "request_id",
        "user_agent",
        # Auditoria de relatórios/acesso (sem PII: apenas ids e filtros de negócio)
        "usuario_id",
        "vendedor_codigo",
        "data_inicial",
        "data_final",
        "agrupamento",
        "registros",
        "total",
        "tentativa",
        "dry_run",
        "reconciliacao_ok",
    }
)


class JsonFormatter(logging.Formatter):
    """Serializa cada registro de log em uma linha JSON."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": getattr(record, "request_id", request_id_var.get()),
        }
        for campo in _CAMPOS_PERMITIDOS:
            if hasattr(record, campo):
                payload[campo] = getattr(record, campo)

        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)

        return json.dumps(payload, ensure_ascii=False, default=str)
