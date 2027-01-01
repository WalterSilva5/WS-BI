"""Login com rate limit e logout via POST."""

from __future__ import annotations

import logging

from django.conf import settings
from django.contrib.auth import login as auth_login
from django.contrib.auth import logout as auth_logout
from django.core.cache import cache
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from accounts.forms import FormularioLogin

logger = logging.getLogger("wsbi.auth")


def _chave_tentativas(request, usuario: str) -> str:
    ip = request.META.get("REMOTE_ADDR", "desconhecido")
    return f"wsbi:login:{ip}:{usuario.lower()[:150]}"


def _bloqueado(chave: str) -> bool:
    return bool(cache.get(f"{chave}:bloqueado"))


def _registrar_falha(chave: str) -> None:
    contador = cache.get(chave, 0) + 1
    cache.set(chave, contador, settings.WSBI_LOGIN_JANELA_SEGUNDOS)
    if contador >= settings.WSBI_LOGIN_MAX_TENTATIVAS:
        cache.set(f"{chave}:bloqueado", True, settings.WSBI_LOGIN_BLOQUEIO_SEGUNDOS)
        logger.warning(
            "login bloqueado por excesso de tentativas", extra={"event": "login_bloqueado"}
        )


@never_cache
def entrar(request):
    """Tela de login com bloqueio temporário após tentativas repetidas."""
    if request.user.is_authenticated:
        return redirect("dashboard")

    next_url = request.POST.get("next") or request.GET.get("next") or ""
    if not url_has_allowed_host_and_scheme(
        next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        next_url = ""

    contexto = {"form": FormularioLogin(request=request), "next": next_url, "bloqueado": False}
    status = 200

    if request.method == "POST":
        usuario_informado = request.POST.get("username", "").strip()
        chave = _chave_tentativas(request, usuario_informado)
        if _bloqueado(chave):
            contexto["bloqueado"] = True
            contexto["mensagem_bloqueio"] = (
                "Muitas tentativas de login. Aguarde alguns minutos e tente novamente."
            )
            status = 429
        else:
            form = FormularioLogin(request=request, data=request.POST)
            if form.is_valid():
                usuario = form.get_user()
                cache.delete(chave)
                auth_login(request, usuario)
                logger.info("login efetuado", extra={"event": "login_sucesso"})
                destino = next_url or reverse("dashboard")
                return redirect(destino)
            _registrar_falha(chave)
            logger.info("login recusado", extra={"event": "login_falha"})
            contexto["form"] = form

    return render(request, "registration/login.html", contexto, status=status)


@require_POST
def sair(request):
    """Logout exige POST para evitar encerramento por requisição GET/CSRF simples."""
    if request.user.is_authenticated:
        logger.info("logout efetuado", extra={"event": "logout"})
    auth_logout(request)
    return redirect("login")
