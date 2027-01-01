from django.urls import path

from relatorios import api, views

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    # Aceita /relatorios sem barra final sem depender do APPEND_SLASH (301).
    path("relatorios", views.relatorios_menu, name="relatorios_sem_barra"),
    path("api/v1/vendas/dia-por-vendedor", api.dia_por_vendedor, name="api_dia_por_vendedor"),
    path("api/v1/vendas/dia-por-filial", api.dia_por_filial, name="api_dia_por_filial"),
    path(
        "api/v1/relatorios/vendas-por-vendedor",
        api.vendas_por_vendedor_api,
        name="api_relatorio_vendas_por_vendedor",
    ),
]
