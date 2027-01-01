"""Views SSR: dashboard, menu de relatórios e relatório por vendedor."""

from __future__ import annotations

from datetime import date

from django.conf import settings
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from accounts.decorators import perfil_negocio
from relatorios.api import parse_data_parametro, registrar_auditoria_relatorio
from relatorios.forms import FormularioRelatorio
from vendas import alertas as vendas_alertas
from vendas import metas as vendas_metas
from vendas import services


@perfil_negocio
@require_http_methods(["GET"])
def dashboard(request):
    data, erro_data = parse_data_parametro(request.GET.get("data"))
    if erro_data:
        data = services.hoje()
        erro_data = None
    resumo_vendedor = services.resumo_dia_por_vendedor(data)
    resumo_filial = services.resumo_dia_por_filial(data)
    contexto = {
        "titulo": "Relatório do dia",
        "data_selecionada": data.isoformat(),
        "data_br": data.strftime("%d/%m/%Y"),
        "resumo_vendedor": resumo_vendedor,
        "resumo_filial": resumo_filial,
        "alertas_resumo": vendas_alertas.resumo_alertas(),
        "total_metas": vendas_metas.contar_metas(),
        "dados_iniciais": {
            "data": data.isoformat(),
            "polling_segundos": settings.WSBI_DASHBOARD_POLLING_SECONDS,
            "vendedor": resumo_vendedor,
            "filial": resumo_filial,
        },
    }
    return render(request, "dashboard.html", contexto)


@perfil_negocio
def relatorios_menu(request):
    return render(
        request,
        "relatorios/index.html",
        {"titulo": "Relatórios"},
    )


def _contexto_formulario(form: FormularioRelatorio, resultado: dict | None = None) -> dict:
    contexto = {"titulo": "Vendas por vendedor", "form": form}
    if resultado is not None:
        contexto["resultado"] = resultado
    return contexto


@perfil_negocio
@require_http_methods(["GET", "POST"])
def vendas_por_vendedor(request):
    if request.method == "GET":
        hoje = services.hoje()
        form = FormularioRelatorio(
            initial={
                "data_inicial": date(hoje.year, hoje.month, 1).isoformat(),
                "data_final": hoje.isoformat(),
                "agrupar": "dia",
            }
        )
        return render(request, "relatorios/vendas_por_vendedor.html", _contexto_formulario(form))

    form = FormularioRelatorio(data=request.POST)
    if not form.is_valid():
        return render(
            request,
            "relatorios/vendas_por_vendedor.html",
            _contexto_formulario(form),
            status=400,
        )

    vendedor = form.cleaned_data["vendedor"]
    data_inicial = form.cleaned_data["data_inicial"]
    data_final = form.cleaned_data["data_final"]
    agrupamento = form.cleaned_data["agrupar"]
    resultado = services.vendas_por_vendedor(vendedor.codigo, data_inicial, data_final, agrupamento)
    resultado["vendedor_nome"] = vendedor.nome
    registrar_auditoria_relatorio(
        request, vendedor.codigo, data_inicial, data_final, agrupamento, resultado
    )
    return render(
        request,
        "relatorios/vendas_por_vendedor.html",
        _contexto_formulario(form, resultado),
    )


@perfil_negocio
def redirecionar_rota_legada(request):
    """Compatibilidade com o caminho antigo /relatorios/vendas_por_vendedor."""
    return redirect(reverse("relatorios_vendas_por_vendedor"), permanent=True)
