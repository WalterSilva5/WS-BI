"""Filtros de formatação pt-BR para templates."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

from django import template

register = template.Library()


@register.filter
def moeda_br(valor) -> str:
    """Formata um valor monetário em pt-BR: 1234.5 -> R$ 1.234,50."""
    try:
        numero = Decimal(str(valor))
    except (InvalidOperation, ValueError, TypeError):
        return str(valor)
    formatado = f"{numero:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {formatado}"


@register.filter
def percentual_br(valor) -> str:
    """Formata um percentual com 1 casa em pt-BR: 75.5 -> 75,5%."""
    try:
        numero = Decimal(str(valor))
    except (InvalidOperation, ValueError, TypeError):
        return f"{valor}%"
    return f"{numero:.1f}".replace(".", ",") + "%"
