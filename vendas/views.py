"""Telas de metas de vendas e de alertas de vencimento de produtos."""

from __future__ import annotations

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_http_methods

from accounts.decorators import perfil_gestao, perfil_negocio, pode_gerenciar
from vendas.alertas import listar_produtos_vencimento, resumo_alertas
from vendas.forms import FormularioMetaVenda, FormularioProdutoVencimento
from vendas.metas import listar_metas_com_progresso
from vendas.models import MetaVenda, ProdutoVencimento
from vendas.services import hoje


def _contexto_formulario_meta(form, titulo: str, meta=None) -> dict:
    contexto = {"titulo": titulo, "form": form}
    if meta is not None:
        contexto["meta"] = meta
    return contexto


def _contexto_formulario_produto(form, titulo: str, produto=None) -> dict:
    contexto = {"titulo": titulo, "form": form}
    if produto is not None:
        contexto["produto"] = produto
    return contexto


@perfil_negocio
@require_GET
def metas(request):
    return render(
        request,
        "vendas/metas.html",
        {
            "titulo": "Metas",
            "metas": listar_metas_com_progresso(),
            "pode_gerenciar": pode_gerenciar(request.user),
        },
    )


@perfil_gestao
@require_http_methods(["GET", "POST"])
def meta_criar(request):
    form = FormularioMetaVenda(request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Meta cadastrada com sucesso.")
        return redirect("metas")
    return render(
        request,
        "vendas/meta_form.html",
        _contexto_formulario_meta(form, "Nova meta"),
    )


@perfil_gestao
@require_http_methods(["GET", "POST"])
def meta_editar(request, pk: int):
    meta = get_object_or_404(MetaVenda.objects.select_related("vendedor"), pk=pk)
    form = FormularioMetaVenda(request.POST or None, instance=meta)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Meta atualizada com sucesso.")
        return redirect("metas")
    return render(
        request,
        "vendas/meta_form.html",
        _contexto_formulario_meta(form, "Editar meta", meta),
    )


@perfil_gestao
@require_http_methods(["GET", "POST"])
def meta_excluir(request, pk: int):
    meta = get_object_or_404(MetaVenda.objects.select_related("vendedor"), pk=pk)
    if request.method == "POST":
        meta.delete()
        messages.success(request, "Meta excluída com sucesso.")
        return redirect("metas")
    return render(
        request,
        "vendas/meta_confirmar_exclusao.html",
        {"titulo": "Excluir meta", "meta": meta},
    )


@perfil_negocio
@require_GET
def alertas_vencimento(request):
    referencia = hoje()
    return render(
        request,
        "vendas/alertas_vencimento.html",
        {
            "titulo": "Alertas de vencimento",
            "itens": listar_produtos_vencimento(referencia=referencia, apenas_alertas=True),
            "resumo": resumo_alertas(referencia),
            "pode_gerenciar": pode_gerenciar(request.user),
        },
    )


@perfil_negocio
@require_GET
def produtos_vencimento(request):
    referencia = hoje()
    return render(
        request,
        "vendas/produtos_vencimento.html",
        {
            "titulo": "Produtos e validades",
            "itens": listar_produtos_vencimento(referencia=referencia),
            "resumo": resumo_alertas(referencia),
            "pode_gerenciar": pode_gerenciar(request.user),
        },
    )


@perfil_gestao
@require_http_methods(["GET", "POST"])
def produto_criar(request):
    form = FormularioProdutoVencimento(request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Produto cadastrado com sucesso.")
        return redirect("produtos_vencimento")
    return render(
        request,
        "vendas/produto_form.html",
        _contexto_formulario_produto(form, "Novo produto"),
    )


@perfil_gestao
@require_http_methods(["GET", "POST"])
def produto_editar(request, pk: int):
    produto = get_object_or_404(ProdutoVencimento.objects.select_related("filial"), pk=pk)
    form = FormularioProdutoVencimento(request.POST or None, instance=produto)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Produto atualizado com sucesso.")
        return redirect("produtos_vencimento")
    return render(
        request,
        "vendas/produto_form.html",
        _contexto_formulario_produto(form, "Editar produto", produto),
    )


@perfil_gestao
@require_http_methods(["GET", "POST"])
def produto_excluir(request, pk: int):
    produto = get_object_or_404(ProdutoVencimento.objects.select_related("filial"), pk=pk)
    if request.method == "POST":
        produto.delete()
        messages.success(request, "Produto excluído com sucesso.")
        return redirect("produtos_vencimento")
    return render(
        request,
        "vendas/produto_confirmar_exclusao.html",
        {"titulo": "Excluir produto", "produto": produto},
    )
