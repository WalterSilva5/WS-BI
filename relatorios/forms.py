"""Validação server-side do relatório de vendas por vendedor."""

from __future__ import annotations

from django import forms
from django.conf import settings

from vendas.models import Vendedor


class FormularioRelatorio(forms.Form):
    vendedor = forms.ModelChoiceField(
        label="Vendedor",
        queryset=Vendedor.objects.none(),
        to_field_name="codigo",
        empty_label="Selecione um vendedor",
        error_messages={
            "required": "Selecione um vendedor.",
            "invalid_choice": "Vendedor inexistente ou inativo.",
        },
        widget=forms.Select(attrs={"class": "form-select", "id": "id_vendedor"}),
    )
    data_inicial = forms.DateField(
        label="Data inicial",
        input_formats=["%Y-%m-%d"],
        error_messages={
            "required": "Informe a data inicial.",
            "invalid": "Informe uma data válida (AAAA-MM-DD).",
        },
        widget=forms.DateInput(attrs={"type": "date", "class": "form-control"}),
    )
    data_final = forms.DateField(
        label="Data final",
        input_formats=["%Y-%m-%d"],
        error_messages={
            "required": "Informe a data final.",
            "invalid": "Informe uma data válida (AAAA-MM-DD).",
        },
        widget=forms.DateInput(attrs={"type": "date", "class": "form-control"}),
    )
    agrupar = forms.ChoiceField(
        label="Agrupamento",
        choices=[("dia", "Por dia"), ("mes", "Por mês")],
        initial="dia",
        error_messages={
            "required": "Escolha o agrupamento.",
            "invalid_choice": "Agrupamento inválido; use 'dia' ou 'mes'.",
        },
        widget=forms.Select(attrs={"class": "form-select"}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["vendedor"].queryset = Vendedor.objects.filter(ativo=True).order_by(
            "nome", "codigo"
        )

    def clean(self):
        cleaned = super().clean()
        inicial = cleaned.get("data_inicial")
        final = cleaned.get("data_final")
        if inicial and final:
            if inicial > final:
                self.add_error("data_final", "A data final deve ser maior ou igual à data inicial.")
            else:
                dias = (final - inicial).days + 1
                if dias > settings.WSBI_RELATORIO_MAX_DIAS:
                    self.add_error(
                        "data_final",
                        f"O período máximo permitido é de {settings.WSBI_RELATORIO_MAX_DIAS} dias.",
                    )
        return cleaned
