"""Cliente HTTP do serviço externo de último pedido (timeout, retry e fallback)."""

from __future__ import annotations

import json
import logging
import re
import time
from datetime import datetime
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from django.conf import settings

logger = logging.getLogger("wsbi.integracoes")

FUSO_NEGOCIO = ZoneInfo("America/Sao_Paulo")
_LIMITE_RESPOSTA_BYTES = 64 * 1024
_RE_HORA = re.compile(r"^\d{2}:\d{2}(?::\d{2})?$")
_CAMPOS_HORARIO = (
    "ultimo_pedido",
    "horario",
    "hora",
    "timestamp",
    "data_hora",
    "dataHora",
    "data",
)


class UltimoPedidoIndisponivel(RuntimeError):
    """Serviço externo indisponível, não configurado ou com resposta inválida."""


def _normalizar_datetime(valor: datetime) -> dict:
    if valor.tzinfo is None:
        valor = valor.replace(tzinfo=FUSO_NEGOCIO)
    local = valor.astimezone(FUSO_NEGOCIO)
    return {
        "disponivel": True,
        "ultimo_pedido": local.isoformat(),
        "data": local.date().isoformat(),
        "hora": local.strftime("%H:%M:%S"),
        "texto": local.strftime("%d/%m/%Y %H:%M:%S"),
    }


def _normalizar_valor(bruto) -> dict:
    if isinstance(bruto, dict):
        for campo in _CAMPOS_HORARIO:
            if bruto.get(campo):
                return _normalizar_valor(bruto[campo])
        raise ValueError("objeto sem campo de horário reconhecido")
    if isinstance(bruto, (int, float)) and not isinstance(bruto, bool):
        return _normalizar_datetime(datetime.fromtimestamp(bruto, tz=ZoneInfo("UTC")))
    if isinstance(bruto, str):
        texto = bruto.strip()
        if not texto:
            raise ValueError("horário vazio")
        if _RE_HORA.match(texto):
            hora = texto if len(texto) == 8 else f"{texto}:00"
            return {
                "disponivel": True,
                "ultimo_pedido": None,
                "data": None,
                "hora": hora,
                "texto": hora,
            }
        if texto.endswith("Z"):
            texto = f"{texto[:-1]}+00:00"
        try:
            return _normalizar_datetime(datetime.fromisoformat(texto))
        except ValueError:
            # Formatos brasileiros dd/mm/aaaa HH:MM:SS
            for formato in ("%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M"):
                try:
                    return _normalizar_datetime(datetime.strptime(texto, formato))
                except ValueError:
                    continue
            raise ValueError("formato de horário não reconhecido") from None
    raise ValueError("tipo de horário não suportado")


def _extrair_horario(payload) -> dict:
    if isinstance(payload, dict):
        for campo in _CAMPOS_HORARIO:
            if payload.get(campo) not in (None, ""):
                return _normalizar_valor(payload[campo])
        raise ValueError("resposta sem campo de último pedido")
    return _normalizar_valor(payload)


def _requisitar(url: str, timeout: float, token: str):
    headers = {"Accept": "application/json", "User-Agent": "WS-BI/1.0"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    # URL validada para http/https e definida apenas por configuração de ambiente.
    requisicao = Request(url, headers=headers, method="GET")  # noqa: S310
    with urlopen(requisicao, timeout=timeout) as resposta:  # noqa: S310
        status = getattr(resposta, "status", 200)
        if status != 200:
            raise UltimoPedidoIndisponivel(f"serviço respondeu HTTP {status}")
        conteudo = resposta.read(_LIMITE_RESPOSTA_BYTES + 1)
        if len(conteudo) > _LIMITE_RESPOSTA_BYTES:
            raise UltimoPedidoIndisponivel("resposta excedeu o limite permitido")
    return json.loads(conteudo.decode("utf-8"))


def consultar_ultimo_pedido(
    url: str | None = None,
    timeout: float | None = None,
    retries: int | None = None,
    backoff: float | None = None,
    token: str | None = None,
) -> dict:
    """Consulta o serviço externo com retry limitado; levanta erro tratável ao falhar."""
    url = url if url is not None else settings.WSBI_ULTIMO_PEDIDO_URL
    timeout = settings.WSBI_ULTIMO_PEDIDO_TIMEOUT if timeout is None else timeout
    retries = settings.WSBI_ULTIMO_PEDIDO_RETRIES if retries is None else retries
    backoff = settings.WSBI_ULTIMO_PEDIDO_BACKOFF if backoff is None else backoff
    token = settings.WSBI_ULTIMO_PEDIDO_TOKEN if token is None else token

    if not url:
        raise UltimoPedidoIndisponivel("Serviço de último pedido não configurado.")
    if not url.startswith(("http://", "https://")):
        raise UltimoPedidoIndisponivel("URL do serviço de último pedido inválida.")

    ultimo_erro = "Serviço de último pedido indisponível."
    for tentativa in range(retries + 1):
        try:
            payload = _requisitar(url, timeout, token)
            resultado = _extrair_horario(payload)
            resultado["disponivel"] = True
            return resultado
        except UltimoPedidoIndisponivel as exc:
            ultimo_erro = str(exc)
        except HTTPError as exc:
            ultimo_erro = f"serviço respondeu HTTP {exc.code}"
            if 400 <= exc.code < 500:
                break
        except (URLError, TimeoutError, OSError):
            ultimo_erro = "tempo esgotado ou falha de conexão com o serviço de último pedido."
        except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
            ultimo_erro = "resposta inválida do serviço de último pedido."
            break

        if tentativa < retries:
            logger.warning(
                "nova tentativa de consulta ao último pedido",
                extra={"event": "ultimo_pedido_retry", "tentativa": tentativa + 1},
            )
            if backoff > 0:
                time.sleep(backoff * (tentativa + 1))

    logger.warning(
        "último pedido indisponível",
        extra={"event": "ultimo_pedido_indisponivel"},
    )
    raise UltimoPedidoIndisponivel(ultimo_erro)
