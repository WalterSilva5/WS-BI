"""Formulários validados de metas de vendas e produtos com validade."""

from __future__ import annotations

from decimal import Decimal

from django import forms
from django.db.models import Q

from vendas.models import Filial, MetaVenda, ProdutoVencimento, Vendedor


class FormularioMetaVenda(forms.ModelForm):
    vendedor = forms.ModelChoiceField(
        label="Vendedor",
        queryset=Vendedor.objects.none(),
        to_field_name="codigo",
        empty_label="Selecione um vendedor",
        error_messages={
            "required": "Selecione um vendedor.",
            "invalid_choice": "Vendedor inexistente ou inativo.",
        },
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    data_inicial = forms.DateField(
        label="Data inicial",
        input_formats=["%Y-%m-%d"],
        error_messages={
            "required": "Informe a data inicial.",
            "invalid": "Informe uma data válida (AAAA-MM-DD).",
        },
        widget=forms.DateInput(attrs={"type": "date", "class": "form-control"}, format="%Y-%m-%d"),
    )
    data_final = forms.DateField(
        label="Data final",
        input_formats=["%Y-%m-%d"],
        error_messages={
            "required": "Informe a data final.",
            "invalid": "Informe uma data válida (AAAA-MM-DD).",
        },
        widget=forms.DateInput(attrs={"type": "date", "class": "form-control"}, format="%Y-%m-%d"),
    )
    valor_meta = forms.DecimalField(
        label="Meta (R$)",
        max_digits=14,
        decimal_places=2,
        min_value=Decimal("0.01"),
        error_messages={
            "required": "Informe o valor da meta.",
            "invalid": "Informe um valor numérico válido para a meta.",
            "min_value": "A meta deve ser maior que zero.",
            "max_digits": "A meta deve ter no máximo 14 dígitos.",
            "max_decimal_places": "A meta deve ter no máximo 2 casas decimais.",
        },
        widget=forms.NumberInput(attrs={"class": "form-control", "step": "0.01", "min": "0.01"}),
    )

    class Meta:
        model = MetaVenda
        fields = ("vendedor", "data_inicial", "data_final", "valor_meta")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        consulta = Vendedor.objects.filter(ativo=True)
        if self.instance and self.instance.pk and self.instance.vendedor_id:
            # Mantém o vendedor atual selecionável mesmo se tiver sido inativado.
            consulta = Vendedor.objects.filter(Q(ativo=True) | Q(pk=self.instance.vendedor_id))
        self.fields["vendedor"].queryset = consulta.order_by("nome", "codigo")

    def clean(self):
        cleaned = super().clean()
        vendedor = cleaned.get("vendedor")
        inicial = cleaned.get("data_inicial")
        final = cleaned.get("data_final")
        if inicial and final:
            if inicial > final:
                self.add_error("data_final", "A data final deve ser maior ou igual à data inicial.")
            elif vendedor:
                duplicadas = MetaVenda.objects.filter(
                    vendedor=vendedor, data_inicial=inicial, data_final=final
                )
                if self.instance.pk:
                    duplicadas = duplicadas.exclude(pk=self.instance.pk)
                if duplicadas.exists():
                    self.add_error(
                        "data_final", "Já existe uma meta para este vendedor neste período."
                    )
        return cleaned


class FormularioProdutoVencimento(forms.ModelForm):
    filial = forms.ModelChoiceField(
        label="Filial",
        queryset=Filial.objects.all(),
        required=False,
        empty_label="Sem filial (estoque geral)",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    quantidade = forms.IntegerField(
        label="Quantidade",
        min_value=1,
        initial=1,
        error_messages={
            "required": "Informe a quantidade.",
            "invalid": "Informe uma quantidade inteira válida.",
            "min_value": "A quantidade deve ser maior ou igual a 1.",
        },
        widget=forms.NumberInput(attrs={"class": "form-control", "min": "1", "step": "1"}),
    )
    data_validade = forms.DateField(
        label="Data de validade",
        input_formats=["%Y-%m-%d"],
        error_messages={
            "required": "Informe a data de validade.",
            "invalid": "Informe uma data válida (AAAA-MM-DD).",
        },
        widget=forms.DateInput(attrs={"type": "date", "class": "form-control"}, format="%Y-%m-%d"),
    )

    class Meta:
        model = ProdutoVencimento
        fields = ("nome", "lote", "filial", "quantidade", "data_validade")
        labels = {  # noqa: RUF012
            "nome": "Nome do produto",
            "lote": "Lote (opcional)",
        }
        error_messages = {  # noqa: RUF012
            "nome": {
                "required": "Informe o nome do produto.",
                "max_length": "O nome deve ter no máximo 250 caracteres.",
            },
            "lote": {"max_length": "O lote deve ter no máximo 100 caracteres."},
        }
        widgets = {  # noqa: RUF012
            "nome": forms.TextInput(attrs={"class": "form-control", "maxlength": "250"}),
            "lote": forms.TextInput(attrs={"class": "form-control", "maxlength": "100"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["filial"].queryset = Filial.objects.order_by("nome", "codigo")
