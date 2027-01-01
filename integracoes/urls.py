from django.urls import path

from integracoes import views

urlpatterns = [
    path("atalhos", views.atalhos, name="atalhos"),
    path("atalhos/", views.atalhos),
    path("api/v1/ultimo-pedido", views.api_ultimo_pedido, name="api_ultimo_pedido"),
]
