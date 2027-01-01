from django.urls import path

from relatorios import views

urlpatterns = [
    path("", views.relatorios_menu, name="relatorios"),
    path(
        "vendas-por-vendedor",
        views.vendas_por_vendedor,
        name="relatorios_vendas_por_vendedor",
    ),
    path("vendas-por-vendedor/", views.vendas_por_vendedor),
    path("vendas_por_vendedor", views.redirecionar_rota_legada, name="relatorios_vendas_legado"),
]
