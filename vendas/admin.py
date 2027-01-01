from django.contrib import admin

from core.admin_site import admin_site
from vendas.models import (
    Filial,
    MetaVenda,
    ProdutoVencimento,
    VendaDiariaFilial,
    VendaDiariaVendedor,
    Vendedor,
)


@admin.register(Vendedor, site=admin_site)
class VendedorAdmin(admin.ModelAdmin):
    list_display = ("codigo", "nome", "email", "ativo", "legado_id", "atualizado_em")
    list_filter = ("ativo",)
    search_fields = ("codigo", "nome", "email")
    ordering = ("codigo",)


@admin.register(Filial, site=admin_site)
class FilialAdmin(admin.ModelAdmin):
    list_display = ("codigo", "nome", "ativo", "legado_id", "atualizado_em")
    list_filter = ("ativo",)
    search_fields = ("codigo", "nome")
    ordering = ("codigo",)


@admin.register(VendaDiariaVendedor, site=admin_site)
class VendaDiariaVendedorAdmin(admin.ModelAdmin):
    list_display = ("vendedor", "data", "valor", "legado_id", "atualizado_em")
    list_filter = ("data", "vendedor__ativo")
    search_fields = ("vendedor__codigo", "vendedor__nome")
    date_hierarchy = "data"
    autocomplete_fields = ("vendedor",)
    ordering = ("-data", "vendedor__codigo")


@admin.register(VendaDiariaFilial, site=admin_site)
class VendaDiariaFilialAdmin(admin.ModelAdmin):
    list_display = ("filial", "data", "valor", "legado_id", "atualizado_em")
    list_filter = ("data",)
    search_fields = ("filial__codigo", "filial__nome")
    date_hierarchy = "data"
    autocomplete_fields = ("filial",)
    ordering = ("-data", "filial__codigo")


@admin.register(MetaVenda, site=admin_site)
class MetaVendaAdmin(admin.ModelAdmin):
    list_display = ("vendedor", "data_inicial", "data_final", "valor_meta", "atualizado_em")
    list_filter = ("data_inicial", "vendedor__ativo")
    search_fields = ("vendedor__codigo", "vendedor__nome")
    autocomplete_fields = ("vendedor",)
    ordering = ("-data_inicial", "vendedor__nome")


@admin.register(ProdutoVencimento, site=admin_site)
class ProdutoVencimentoAdmin(admin.ModelAdmin):
    list_display = ("nome", "lote", "filial", "quantidade", "data_validade", "atualizado_em")
    list_filter = ("filial", "data_validade")
    search_fields = ("nome", "lote", "filial__nome", "filial__codigo")
    date_hierarchy = "data_validade"
    autocomplete_fields = ("filial",)
    ordering = ("data_validade", "nome")
