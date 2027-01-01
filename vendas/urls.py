"""Rotas de metas de vendas e alertas de vencimento."""

from django.urls import path

from vendas import views

urlpatterns = [
    path("metas", views.metas, name="metas"),
    path("metas/", views.metas),
    path("metas/nova", views.meta_criar, name="meta_criar"),
    path("metas/nova/", views.meta_criar),
    path("metas/<int:pk>/editar", views.meta_editar, name="meta_editar"),
    path("metas/<int:pk>/editar/", views.meta_editar),
    path("metas/<int:pk>/excluir", views.meta_excluir, name="meta_excluir"),
    path("metas/<int:pk>/excluir/", views.meta_excluir),
    path("alertas-vencimento", views.alertas_vencimento, name="alertas_vencimento"),
    path("alertas-vencimento/", views.alertas_vencimento),
    path("produtos-vencimento", views.produtos_vencimento, name="produtos_vencimento"),
    path("produtos-vencimento/", views.produtos_vencimento),
    path("produtos-vencimento/novo", views.produto_criar, name="produto_criar"),
    path("produtos-vencimento/novo/", views.produto_criar),
    path("produtos-vencimento/<int:pk>/editar", views.produto_editar, name="produto_editar"),
    path("produtos-vencimento/<int:pk>/editar/", views.produto_editar),
    path("produtos-vencimento/<int:pk>/excluir", views.produto_excluir, name="produto_excluir"),
    path("produtos-vencimento/<int:pk>/excluir/", views.produto_excluir),
]
