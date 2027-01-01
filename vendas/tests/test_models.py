"""Testes de integridade do modelo de dados alvo."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, models, transaction
from django.db.models import ProtectedError

from vendas.models import Filial, VendaDiariaFilial, VendaDiariaVendedor, Vendedor

pytestmark = pytest.mark.django_db


@pytest.fixture
def vendedor():
    return Vendedor.objects.create(codigo=101, nome="Ana Silva", email="ana@exemplo.com")


def test_vendedor_campos_e_tipos():
    campo_codigo = Vendedor._meta.get_field("codigo")
    campo_email = Vendedor._meta.get_field("email")
    campo_legado = Vendedor._meta.get_field("legado_id")

    assert campo_codigo.unique is True
    assert campo_codigo.null is False
    assert isinstance(campo_email, models.EmailField)
    assert campo_email.blank is True
    assert campo_email.null is True
    assert campo_legado.unique is True
    assert campo_legado.null is True


def test_vendedor_codigo_unico(vendedor):
    with pytest.raises(IntegrityError), transaction.atomic():
        Vendedor.objects.create(codigo=101, nome="Outra")


def test_vendedor_email_invalido_falha_validacao():
    vendedor = Vendedor(codigo=999, nome="Sem Email", email="nao-e-email")
    with pytest.raises(ValidationError):
        vendedor.full_clean()


def test_vendedor_legado_id_unico_mas_nulos_permitidos():
    Vendedor.objects.create(codigo=1, nome="A", legado_id=None)
    Vendedor.objects.create(codigo=2, nome="B", legado_id=None)
    Vendedor.objects.create(codigo=3, nome="C", legado_id=10)
    with pytest.raises(IntegrityError), transaction.atomic():
        Vendedor.objects.create(codigo=4, nome="D", legado_id=10)


def test_venda_campos_tipos_e_constraints():
    campo_valor = VendaDiariaVendedor._meta.get_field("valor")
    campo_data = VendaDiariaVendedor._meta.get_field("data")
    campo_vendedor = VendaDiariaVendedor._meta.get_field("vendedor")

    assert isinstance(campo_valor, models.DecimalField)
    assert campo_valor.max_digits == 14
    assert campo_valor.decimal_places == 2
    assert isinstance(campo_data, models.DateField)
    assert campo_data.db_index is True
    assert isinstance(campo_vendedor, models.ForeignKey)
    assert campo_vendedor.remote_field.model is Vendedor
    assert campo_vendedor.remote_field.on_delete is models.PROTECT

    nomes_constraints = {c.name for c in VendaDiariaVendedor._meta.constraints}
    assert "uniq_venda_diaria_vendedor_data" in nomes_constraints
    assert "venda_diaria_vendedor_valor_nao_negativo" in nomes_constraints
    nomes_indices = {i.name for i in VendaDiariaVendedor._meta.indexes}
    assert "idx_venda_vendedor_data" in nomes_indices


def test_venda_armazena_decimal_e_data(vendedor):
    venda = VendaDiariaVendedor.objects.create(
        vendedor=vendedor, data=date(2026, 1, 15), valor=Decimal("1234.56")
    )
    venda.refresh_from_db()
    assert venda.valor == Decimal("1234.56")
    assert venda.data == date(2026, 1, 15)
    assert str(venda) == "101 2026-01-15 1234.56"


def test_venda_unicidade_vendedor_data(vendedor):
    VendaDiariaVendedor.objects.create(
        vendedor=vendedor, data=date(2026, 1, 15), valor=Decimal("10.00")
    )
    with pytest.raises(IntegrityError), transaction.atomic():
        VendaDiariaVendedor.objects.create(
            vendedor=vendedor, data=date(2026, 1, 15), valor=Decimal("20.00")
        )


def test_venda_valor_negativo_rejeitado_pelo_banco(vendedor):
    with pytest.raises(IntegrityError), transaction.atomic():
        VendaDiariaVendedor.objects.create(
            vendedor=vendedor, data=date(2026, 1, 15), valor=Decimal("-0.01")
        )


def test_fk_protect_impede_apagar_vendedor_com_venda(vendedor):
    VendaDiariaVendedor.objects.create(
        vendedor=vendedor, data=date(2026, 1, 15), valor=Decimal("10.00")
    )
    with pytest.raises(ProtectedError):
        vendedor.delete()


def test_filial_e_venda_por_filial():
    filial = Filial.objects.create(codigo=1, nome="Matriz")
    VendaDiariaFilial.objects.create(filial=filial, data=date(2026, 1, 15), valor=Decimal("50.00"))
    with pytest.raises(IntegrityError), transaction.atomic():
        VendaDiariaFilial.objects.create(
            filial=filial, data=date(2026, 1, 15), valor=Decimal("60.00")
        )
    with pytest.raises(IntegrityError), transaction.atomic():
        VendaDiariaFilial.objects.create(
            filial=filial, data=date(2026, 1, 16), valor=Decimal("-1.00")
        )
    with pytest.raises(IntegrityError), transaction.atomic():
        Filial.objects.create(codigo=1, nome="Duplicada")
    with pytest.raises(ProtectedError):
        filial.delete()
