"""Modelo de dados do WS-BI: vendedores, filiais e vendas diárias.

Decisões de modelagem:
- Valores monetários usam Decimal(14, 2); nunca FloatField.
- Relacionamentos são ForeignKey reais com PROTECT (não apaga histórico).
- `data` é a data de negócio (DateField) no fuso America/Sao_Paulo.
- O grão adotado é 1 linha por vendedor/dia (ou filial/dia), garantido por
  UniqueConstraint; o ETL consolida duplicatas de origem antes de gravar.
"""

from __future__ import annotations

from django.db import models


class Vendedor(models.Model):
    codigo = models.IntegerField("código", unique=True)
    nome = models.CharField("nome", max_length=250)
    email = models.EmailField("e-mail", max_length=254, blank=True, null=True)
    ativo = models.BooleanField("ativo", default=True)
    legado_id = models.IntegerField(
        "ID no legado",
        unique=True,
        null=True,
        blank=True,
        help_text="idvendedor original da base Frinex, para rastreabilidade do ETL.",
    )
    criado_em = models.DateTimeField("criado em", auto_now_add=True)
    atualizado_em = models.DateTimeField("atualizado em", auto_now=True)

    class Meta:
        verbose_name = "vendedor"
        verbose_name_plural = "vendedores"
        ordering = ("nome", "codigo")

    def __str__(self) -> str:
        return f"{self.codigo} — {self.nome}"


class Filial(models.Model):
    codigo = models.IntegerField("código", unique=True)
    nome = models.CharField("nome", max_length=250)
    ativo = models.BooleanField("ativo", default=True)
    legado_id = models.IntegerField("ID no legado", unique=True, null=True, blank=True)
    criado_em = models.DateTimeField("criado em", auto_now_add=True)
    atualizado_em = models.DateTimeField("atualizado em", auto_now=True)

    class Meta:
        verbose_name = "filial"
        verbose_name_plural = "filiais"
        ordering = ("nome", "codigo")

    def __str__(self) -> str:
        return f"{self.codigo} — {self.nome}"


class VendaDiariaVendedor(models.Model):
    vendedor = models.ForeignKey(
        Vendedor,
        on_delete=models.PROTECT,
        related_name="vendas_diarias",
        verbose_name="vendedor",
    )
    data = models.DateField("data", db_index=True)
    valor = models.DecimalField("valor", max_digits=14, decimal_places=2)
    legado_id = models.BigIntegerField(
        "ID no legado",
        unique=True,
        null=True,
        blank=True,
        help_text="idvenda_por_dia_por_vendedor original da base Frinex.",
    )
    criado_em = models.DateTimeField("criado em", auto_now_add=True)
    atualizado_em = models.DateTimeField("atualizado em", auto_now=True)

    class Meta:
        verbose_name = "venda diária por vendedor"
        verbose_name_plural = "vendas diárias por vendedor"
        ordering = ("-data", "vendedor__codigo")
        constraints = [
            models.UniqueConstraint(
                fields=["vendedor", "data"],
                name="uniq_venda_diaria_vendedor_data",
            ),
            # Assume-se que devoluções, quando existirem, serão representadas por
            # ajuste próprio; a fonte legada com valor negativo é rejeitada no ETL.
            models.CheckConstraint(
                condition=models.Q(valor__gte=0),
                name="venda_diaria_vendedor_valor_nao_negativo",
            ),
        ]
        indexes = [
            models.Index(fields=["data"], name="idx_venda_vendedor_data"),
        ]

    def __str__(self) -> str:
        return f"{self.vendedor.codigo} {self.data.isoformat()} {self.valor}"


class VendaDiariaFilial(models.Model):
    filial = models.ForeignKey(
        Filial,
        on_delete=models.PROTECT,
        related_name="vendas_diarias",
        verbose_name="filial",
    )
    data = models.DateField("data", db_index=True)
    valor = models.DecimalField("valor", max_digits=14, decimal_places=2)
    legado_id = models.BigIntegerField("ID no legado", unique=True, null=True, blank=True)
    criado_em = models.DateTimeField("criado em", auto_now_add=True)
    atualizado_em = models.DateTimeField("atualizado em", auto_now=True)

    class Meta:
        verbose_name = "venda diária por filial"
        verbose_name_plural = "vendas diárias por filial"
        ordering = ("-data", "filial__codigo")
        constraints = [
            models.UniqueConstraint(
                fields=["filial", "data"],
                name="uniq_venda_diaria_filial_data",
            ),
            models.CheckConstraint(
                condition=models.Q(valor__gte=0),
                name="venda_diaria_filial_valor_nao_negativo",
            ),
        ]
        indexes = [
            models.Index(fields=["data"], name="idx_venda_filial_data"),
        ]

    def __str__(self) -> str:
        return f"{self.filial.codigo} {self.data.isoformat()} {self.valor}"
