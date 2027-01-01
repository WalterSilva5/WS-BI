"""Decorators de autenticação e RBAC para telas HTML e APIs JSON."""

from __future__ import annotations

from functools import wraps

from django.contrib.auth.views import redirect_to_login
from django.http import JsonResponse
from django.urls import reverse

PERFIS_NEGOCIO = ("leitor", "gestor", "admin")
PERFIS_GESTAO = ("gestor", "admin")


def _eh_api(request) -> bool:
    return request.path.startswith("/api/")


def _negado(request, status: int, mensagem: str, codigo: str):
    if _eh_api(request):
        return JsonResponse({"erro": mensagem, "codigo": codigo}, status=status)
    if status == 401:
        return redirect_to_login(request.get_full_path(), reverse("login"))
    from django.shortcuts import render

    return render(request, "errors/403.html", {"mensagem": mensagem}, status=403)


def login_obrigatorio(view_func):
    """Exige usuário autenticado; API responde 401 e tela redireciona para /login/."""

    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return _negado(request, 401, "Autenticação necessária.", "nao_autenticado")
        return view_func(request, *args, **kwargs)

    return wrapper


def perfil_negocio(view_func):
    """Exige autenticação e pertencimento a um dos perfis de negócio."""

    @wraps(view_func)
    @login_obrigatorio
    def wrapper(request, *args, **kwargs):
        usuario = request.user
        if usuario.is_superuser or usuario.groups.filter(name__in=PERFIS_NEGOCIO).exists():
            return view_func(request, *args, **kwargs)
        return _negado(
            request, 403, "Seu usuário não possui perfil de acesso ao WS-BI.", "sem_perfil"
        )

    return wrapper


def pode_gerenciar(usuario) -> bool:
    """Indica se o usuário pode cadastrar/editar/excluir metas e produtos."""
    if not usuario.is_authenticated:
        return False
    return usuario.is_superuser or usuario.groups.filter(name__in=PERFIS_GESTAO).exists()


def perfil_gestao(view_func):
    """Exige perfil de gestão (grupos gestor/admin ou superusuário)."""

    @wraps(view_func)
    @perfil_negocio
    def wrapper(request, *args, **kwargs):
        if pode_gerenciar(request.user):
            return view_func(request, *args, **kwargs)
        return _negado(
            request,
            403,
            "Seu usuário não possui permissão para gerenciar este recurso.",
            "sem_permissao",
        )

    return wrapper
