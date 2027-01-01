"""Modelo de dados do WS-BI: vendedores, filiais e vendas diárias.

Decisões de modelagem:
- Valores monetários usam Decimal(14, 2); nunca FloatField.
- Relacionamentos são ForeignKey reais com PROTECT (não apaga histórico).
- `data` é a data de negócio (DateField) no fuso America/Sao_Paulo.
- O grão adotado é 1 linha por vendedor/dia (ou filial/dia), garantido por
  UniqueConstraint; o ETL consolida duplicatas de origem antes de gravar.
"""

from __future__ import annotations

from django.core.exceptions import ValidationError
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


class MetaVenda(models.Model):
    """Meta de vendas de um vendedor para um período fechado (datas inclusivas)."""

    vendedor = models.ForeignKey(
        Vendedor,
        on_delete=models.PROTECT,
        related_name="metas",
        verbose_name="vendedor",
    )
    data_inicial = models.DateField("data inicial")
    data_final = models.DateField("data final")
    valor_meta = models.DecimalField("meta", max_digits=14, decimal_places=2)
    criado_em = models.DateTimeField("criado em", auto_now_add=True)
    atualizado_em = models.DateTimeField("atualizado em", auto_now=True)

    class Meta:
        verbose_name = "meta de vendas"
        verbose_name_plural = "metas de vendas"
        ordering = ("-data_inicial", "vendedor__nome", "vendedor__codigo")
        constraints = [
            models.UniqueConstraint(
                fields=["vendedor", "data_inicial", "data_final"],
                name="uniq_meta_venda_vendedor_periodo",
            ),
            models.CheckConstraint(
                condition=models.Q(data_final__gte=models.F("data_inicial")),
                name="meta_venda_periodo_valido",
            ),
            models.CheckConstraint(
                condition=models.Q(valor_meta__gt=0),
                name="meta_venda_valor_positivo",
            ),
        ]

    def __str__(self) -> str:
        return (
            f"{self.vendedor.codigo} {self.data_inicial.isoformat()} a "
            f"{self.data_final.isoformat()} {self.valor_meta}"
        )

    def clean(self) -> None:
        super().clean()
        erros = {}
        if self.data_inicial and self.data_final and self.data_final < self.data_inicial:
            erros["data_final"] = "A data final deve ser maior ou igual à data inicial."
        if self.valor_meta is not None and self.valor_meta <= 0:
            erros["valor_meta"] = "A meta deve ser maior que zero."
        if erros:
            raise ValidationError(erros)


class ProdutoVencimento(models.Model):
    """Item/produto mínimo com data de validade para o controle de vencimentos.

    O vínculo com filial é opcional porque o cadastro pode representar tanto itens
    de uma filial específica quanto itens de estoque geral sem filial informada.
    """

    nome = models.CharField("nome", max_length=250)
    lote = models.CharField("lote", max_length=100, blank=True, default="")
    filial = models.ForeignKey(
        Filial,
        on_delete=models.PROTECT,
        related_name="produtos_vencimento",
        verbose_name="filial",
        null=True,
        blank=True,
    )
    quantidade = models.PositiveIntegerField("quantidade", default=1)
    data_validade = models.DateField("data de validade", db_index=True)
    criado_em = models.DateTimeField("criado em", auto_now_add=True)
    atualizado_em = models.DateTimeField("atualizado em", auto_now=True)

    class Meta:
        verbose_name = "produto com validade"
        verbose_name_plural = "produtos com validade"
        ordering = ("data_validade", "nome", "id")
        constraints = [
            models.CheckConstraint(
                condition=models.Q(quantidade__gte=1),
                name="produto_vencimento_quantidade_positiva",
            ),
        ]

    def __str__(self) -> str:
        referencia = f" — lote {self.lote}" if self.lote else ""
        return f"{self.nome}{referencia} (validade {self.data_validade.isoformat()})"

    def clean(self) -> None:
        super().clean()
        if self.quantidade is not None and self.quantidade < 1:
            raise ValidationError({"quantidade": "A quantidade deve ser maior ou igual a 1."})
