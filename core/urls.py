"""URLs raiz do WS-BI."""

from django.urls import include, path

from core import views as core_views
from core.admin_site import admin_site

urlpatterns = [
    path("admin/", admin_site.urls),
    path("healthz", core_views.healthz, name="healthz"),
    path("readyz", core_views.readyz, name="readyz"),
    path("", include("accounts.urls")),
    path("", include("integracoes.urls")),
    path("", include("vendas.urls")),
    path("relatorios/", include("relatorios.urls")),
    path("", include("relatorios.urls_dashboard")),
]

handler403 = "core.views.erro_403"
handler404 = "core.views.erro_404"
handler500 = "core.views.erro_500"
