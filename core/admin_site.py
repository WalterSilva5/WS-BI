"""Admin restrito a superusuários e membros do grupo `admin` com is_staff."""

from __future__ import annotations

from functools import wraps

from django.contrib.admin import AdminSite
from django.core.exceptions import PermissionDenied


class WSBIAdminSite(AdminSite):
    site_header = "WS-BI — Administração"
    site_title = "WS-BI Admin"
    index_title = "Administração do WS-BI"

    def has_permission(self, request) -> bool:
        usuario = request.user
        if not usuario.is_active:
            return False
        if usuario.is_superuser:
            return True
        if not usuario.is_staff:
            return False
        return usuario.groups.filter(name="admin").exists()

    def admin_view(self, view, cacheable=False):
        view_original = super().admin_view(view, cacheable=cacheable)

        @wraps(view_original)
        def wrapper(request, *args, **kwargs):
            # Anônimo segue para o login do admin; autenticado sem permissão recebe 403.
            if request.user.is_authenticated and not self.has_permission(request):
                raise PermissionDenied
            return view_original(request, *args, **kwargs)

        return wrapper

    def login(self, request, extra_context=None):
        if request.user.is_authenticated and not self.has_permission(request):
            raise PermissionDenied
        return super().login(request, extra_context=extra_context)


admin_site = WSBIAdminSite(name="admin")
