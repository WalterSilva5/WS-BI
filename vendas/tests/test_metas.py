"""Testes de metas de vendas: modelo, progresso, formulário, telas e RBAC."""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal
from html.parser import HTMLParser

import pytest
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.db import IntegrityError, models, transaction
from django.db.models import ProtectedError
from django.test import Client

from vendas.forms import FormularioMetaVenda
from vendas.metas import (
    calcular_percentual,
    contar_metas,
    listar_metas_com_progresso,
    progresso_meta,
)
from vendas.models import MetaVenda, VendaDiariaVendedor, Vendedor
from vendas.services import ZERO

pytestmark = pytest.mark.django_db


class ColetorDeIds(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = []

    def handle_starttag(self, tag, attrs):
        for nome, valor in attrs:
            if nome == "id" and valor:
                self.ids.append(valor)


def ids_do_html(html: str) -> list[str]:
    coletor = ColetorDeIds()
    coletor.feed(html)
    return coletor.ids


@pytest.fixture
def vendedores():
    ana = Vendedor.objects.create(codigo=101, nome="Ana Silva", email="ana@exemplo.com")
    bruno = Vendedor.objects.create(codigo=102, nome="Bruno Costa")
    return {"ana": ana, "bruno": bruno}


@pytest.fixture
def meta_ana(vendedores):
    return MetaVenda.objects.create(
        vendedor=vendedores["ana"],
        data_inicial=date(2026, 1, 1),
        data_final=date(2026, 1, 31),
        valor_meta=Decimal("1000.00"),
    )


# --- Modelo ---------------------------------------------------------------


def test_meta_campos_tipos_constraints_e_str(vendedores):
    campo_valor = MetaVenda._meta.get_field("valor_meta")
    campo_vendedor = MetaVenda._meta.get_field("vendedor")
    assert campo_valor.max_digits == 14
    assert campo_valor.decimal_places == 2
    assert campo_vendedor.remote_field.on_delete is models.PROTECT

    nomes_constraints = {c.name for c in MetaVenda._meta.constraints}
    assert "uniq_meta_venda_vendedor_periodo" in nomes_constraints
    assert "meta_venda_periodo_valido" in nomes_constraints
    assert "meta_venda_valor_positivo" in nomes_constraints

    meta = MetaVenda.objects.create(
        vendedor=vendedores["ana"],
        data_inicial=date(2026, 1, 1),
        data_final=date(2026, 1, 31),
        valor_meta=Decimal("1000.00"),
    )
    assert str(meta) == "101 2026-01-01 a 2026-01-31 1000.00"


def test_meta_duplicada_vendedor_periodo_rejeitada(vendedores, meta_ana):
    with pytest.raises(IntegrityError), transaction.atomic():
        MetaVenda.objects.create(
            vendedor=vendedores["ana"],
            data_inicial=date(2026, 1, 1),
            data_final=date(2026, 1, 31),
            valor_meta=Decimal("2000.00"),
        )


def test_meta_valor_nao_positivo_rejeitado_pelo_banco(vendedores):
    for valor in (Decimal("0.00"), Decimal("-10.00")):
        with pytest.raises(IntegrityError), transaction.atomic():
            MetaVenda.objects.create(
                vendedor=vendedores["ana"],
                data_inicial=date(2026, 1, 1),
                data_final=date(2026, 1, 31),
                valor_meta=valor,
            )


def test_meta_periodo_invertido_rejeitado_pelo_banco(vendedores):
    with pytest.raises(IntegrityError), transaction.atomic():
        MetaVenda.objects.create(
            vendedor=vendedores["ana"],
            data_inicial=date(2026, 2, 1),
            data_final=date(2026, 1, 1),
            valor_meta=Decimal("100.00"),
        )


def test_meta_validacao_do_modelo(vendedores):
    invertida = MetaVenda(
        vendedor=vendedores["ana"],
        data_inicial=date(2026, 2, 1),
        data_final=date(2026, 1, 1),
        valor_meta=Decimal("100.00"),
    )
    with pytest.raises(ValidationError) as exc:
        invertida.full_clean()
    assert "data_final" in exc.value.message_dict

    sem_valor = MetaVenda(
        vendedor=vendedores["ana"],
        data_inicial=date(2026, 1, 1),
        data_final=date(2026, 1, 31),
        valor_meta=Decimal("-1.00"),
    )
    with pytest.raises(ValidationError) as exc2:
        sem_valor.full_clean()
    assert "valor_meta" in exc2.value.message_dict


def test_meta_fk_protect_impede_apagar_vendedor(meta_ana, vendedores):
    with pytest.raises(ProtectedError):
        vendedores["ana"].delete()


# --- Progresso ------------------------------------------------------------


def test_progresso_meta_atingida_exatamente(meta_ana, vendedores):
    ana = vendedores["ana"]
    VendaDiariaVendedor.objects.create(vendedor=ana, data=date(2026, 1, 5), valor=Decimal("600"))
    VendaDiariaVendedor.objects.create(vendedor=ana, data=date(2026, 1, 31), valor=Decimal("400"))
    # Vendas fora do período e de outro vendedor não entram no cálculo.
    VendaDiariaVendedor.objects.create(vendedor=ana, data=date(2026, 2, 1), valor=Decimal("999"))
    VendaDiariaVendedor.objects.create(
        vendedor=vendedores["bruno"], data=date(2026, 1, 10), valor=Decimal("500")
    )

    resultado = progresso_meta(meta_ana)
    assert resultado["vendedor_codigo"] == 101
    assert resultado["vendedor_nome"] == "Ana Silva"
    assert resultado["data_inicial"] == date(2026, 1, 1)
    assert resultado["data_final"] == date(2026, 1, 31)
    assert resultado["realizado"] == Decimal("1000.00")
    assert resultado["valor_meta"] == Decimal("1000.00")
    assert resultado["restante"] == Decimal("0.00")
    assert resultado["percentual"] == Decimal("100.0")
    assert resultado["status"] == "atingida"
    assert resultado["status_rotulo"] == "Meta atingida"
    assert resultado["status_badge"] == "success"
    assert resultado["meta_id"] == meta_ana.pk


def test_progresso_meta_parcial_com_arredondamento(meta_ana, vendedores):
    VendaDiariaVendedor.objects.create(
        vendedor=vendedores["ana"], data=date(2026, 1, 10), valor=Decimal("250.50")
    )
    resultado = progresso_meta(meta_ana)
    assert resultado["realizado"] == Decimal("250.50")
    assert resultado["percentual"] == Decimal("25.1")
    assert resultado["restante"] == Decimal("749.50")
    assert resultado["status"] == "parcial"
    assert resultado["status_rotulo"] == "Em andamento"
    assert resultado["status_badge"] == "warning"


def test_progresso_meta_periodo_vazio(meta_ana):
    resultado = progresso_meta(meta_ana)
    assert resultado["realizado"] == Decimal("0.00")
    assert resultado["percentual"] == Decimal("0.0")
    assert resultado["restante"] == Decimal("1000.00")
    assert resultado["status"] == "nao_iniciada"
    assert resultado["status_rotulo"] == "Sem vendas no período"
    assert resultado["status_badge"] == "secondary"


def test_progresso_meta_excedida(meta_ana, vendedores):
    VendaDiariaVendedor.objects.create(
        vendedor=vendedores["ana"], data=date(2026, 1, 15), valor=Decimal("1500.00")
    )
    resultado = progresso_meta(meta_ana)
    assert resultado["percentual"] == Decimal("150.0")
    assert resultado["restante"] == Decimal("0.00")
    assert resultado["status"] == "atingida"


def test_calcular_percentual_meta_nao_positiva():
    assert calcular_percentual(Decimal("10.00"), Decimal("0.00")) == Decimal("0.0")
    assert calcular_percentual(ZERO, Decimal("100.00")) == Decimal("0.0")


def test_listar_metas_com_progresso_em_uma_consulta(
    vendedores, meta_ana, django_assert_num_queries
):
    outra = MetaVenda.objects.create(
        vendedor=vendedores["bruno"],
        data_inicial=date(2026, 2, 1),
        data_final=date(2026, 2, 28),
        valor_meta=Decimal("500.00"),
    )
    VendaDiariaVendedor.objects.create(
        vendedor=vendedores["bruno"], data=date(2026, 2, 10), valor=Decimal("200.00")
    )
    VendaDiariaVendedor.objects.create(
        vendedor=vendedores["ana"], data=date(2026, 1, 10), valor=Decimal("100.00")
    )

    with django_assert_num_queries(1):
        resultados = listar_metas_com_progresso()

    assert contar_metas() == 2
    assert [item["meta_id"] for item in resultados] == [outra.pk, meta_ana.pk]
    assert resultados[0]["realizado"] == Decimal("200.00")
    assert resultados[1]["realizado"] == Decimal("100.00")


# --- Formulário -----------------------------------------------------------


def test_formulario_meta_valido_salva(vendedores):
    form = FormularioMetaVenda(
        data={
            "vendedor": "101",
            "data_inicial": "2026-01-01",
            "data_final": "2026-01-31",
            "valor_meta": "1500.50",
        }
    )
    assert form.is_valid(), form.errors
    meta = form.save()
    assert meta.vendedor == vendedores["ana"]
    assert meta.data_inicial == date(2026, 1, 1)
    assert meta.data_final == date(2026, 1, 31)
    assert meta.valor_meta == Decimal("1500.50")


def test_formulario_meta_periodo_invertido(vendedores):
    form = FormularioMetaVenda(
        data={
            "vendedor": "101",
            "data_inicial": "2026-02-01",
            "data_final": "2026-01-01",
            "valor_meta": "100.00",
        }
    )
    assert not form.is_valid()
    assert "data_final" in form.errors
    assert "maior ou igual" in form.errors["data_final"][0]


def test_formulario_meta_valor_invalido(vendedores):
    for valor, mensagem in (
        ("0", "maior que zero"),
        ("-5", "maior que zero"),
        ("abc", "valor numérico válido"),
    ):
        form = FormularioMetaVenda(
            data={
                "vendedor": "101",
                "data_inicial": "2026-01-01",
                "data_final": "2026-01-31",
                "valor_meta": valor,
            }
        )
        assert not form.is_valid()
        assert mensagem in form.errors["valor_meta"][0]


def test_formulario_meta_datas_invalidas_e_obrigatorios(vendedores):
    form = FormularioMetaVenda(
        data={
            "vendedor": "101",
            "data_inicial": "01/01/2026",
            "data_final": "31/01/2026",
            "valor_meta": "",
        }
    )
    assert not form.is_valid()
    assert "data válida" in form.errors["data_inicial"][0]
    assert "data válida" in form.errors["data_final"][0]
    assert "Informe o valor da meta" in form.errors["valor_meta"][0]

    vazio = FormularioMetaVenda(data={})
    assert not vazio.is_valid()
    assert "Selecione um vendedor" in vazio.errors["vendedor"][0]
    assert "Informe a data inicial" in vazio.errors["data_inicial"][0]
    assert "Informe a data final" in vazio.errors["data_final"][0]


def test_formulario_meta_rejeita_vendedor_inativo():
    Vendedor.objects.create(codigo=999, nome="Inativo", ativo=False)
    form = FormularioMetaVenda(
        data={
            "vendedor": "999",
            "data_inicial": "2026-01-01",
            "data_final": "2026-01-31",
            "valor_meta": "100.00",
        }
    )
    assert not form.is_valid()
    assert "inexistente ou inativo" in form.errors["vendedor"][0]


def test_formulario_meta_duplicada_e_edicao(vendedores, meta_ana):
    duplicada = FormularioMetaVenda(
        data={
            "vendedor": "101",
            "data_inicial": "2026-01-01",
            "data_final": "2026-01-31",
            "valor_meta": "2000.00",
        }
    )
    assert not duplicada.is_valid()
    assert "Já existe uma meta" in duplicada.errors["data_final"][0]

    edicao = FormularioMetaVenda(
        data={
            "vendedor": "101",
            "data_inicial": "2026-01-01",
            "data_final": "2026-01-31",
            "valor_meta": "2000.00",
        },
        instance=meta_ana,
    )
    assert edicao.is_valid(), edicao.errors
    assert edicao.save().valor_meta == Decimal("2000.00")


def test_formulario_meta_mantem_vendedor_inativo_na_edicao(vendedores):
    vendedor = vendedores["ana"]
    meta = MetaVenda.objects.create(
        vendedor=vendedor,
        data_inicial=date(2026, 1, 1),
        data_final=date(2026, 1, 31),
        valor_meta=Decimal("100.00"),
    )
    vendedor.ativo = False
    vendedor.save(update_fields=["ativo"])
    form = FormularioMetaVenda(
        data={
            "vendedor": "101",
            "data_inicial": "2026-01-01",
            "data_final": "2026-01-31",
            "valor_meta": "300.00",
        },
        instance=meta,
    )
    assert form.is_valid(), form.errors
    assert form.save().valor_meta == Decimal("300.00")


# --- Telas, rotas e RBAC --------------------------------------------------


def test_rotas_de_metas_exigem_autenticacao(client, meta_ana):
    for rota in (
        "/metas",
        "/metas/nova",
        f"/metas/{meta_ana.pk}/editar",
        f"/metas/{meta_ana.pk}/excluir",
    ):
        resposta = client.get(rota)
        assert resposta.status_code == 302, rota
        assert resposta["Location"].startswith("/login/")


def test_leitor_ve_progresso_das_metas_sem_acoes_de_gestao(client_leitor, meta_ana, vendedores):
    VendaDiariaVendedor.objects.create(
        vendedor=vendedores["ana"], data=date(2026, 1, 10), valor=Decimal("250.00")
    )
    resposta = client_leitor.get("/metas")
    assert resposta.status_code == 200
    html = resposta.content.decode()
    assert "Metas de vendas" in html
    assert "Ana Silva" in html
    assert "01/01/2026 a 31/01/2026" in html
    assert "R$ 250,00" in html
    assert "R$ 1.000,00" in html
    assert "25,0%" in html
    assert "Em andamento" in html
    assert "Nova meta" not in html
    assert "/metas/nova" not in html
    assert "Editar" not in html
    # Navegação com links funcionais para Metas e Alertas.
    assert 'href="/metas"' in html
    assert 'href="/alertas-vencimento"' in html
    assert ">Alertas</a>" in html
    ids = ids_do_html(html)
    assert len(ids) == len(set(ids))


def test_metas_estado_vazio(client_leitor):
    resposta = client_leitor.get("/metas")
    assert resposta.status_code == 200
    html = resposta.content.decode()
    assert "Nenhuma meta cadastrada ainda." in html
    assert "Nova meta" not in html


def test_leitor_recebe_403_em_acoes_de_gestao_de_meta(client_leitor, meta_ana, vendedores):
    assert client_leitor.get("/metas/nova").status_code == 403
    assert client_leitor.get(f"/metas/{meta_ana.pk}/editar").status_code == 403
    assert client_leitor.get(f"/metas/{meta_ana.pk}/excluir").status_code == 403
    resposta_post = client_leitor.post(
        "/metas/nova",
        {
            "vendedor": "101",
            "data_inicial": "2026-03-01",
            "data_final": "2026-03-31",
            "valor_meta": "500.00",
        },
    )
    assert resposta_post.status_code == 403
    assert MetaVenda.objects.count() == 1

    resposta_excluir = client_leitor.post(f"/metas/{meta_ana.pk}/excluir")
    assert resposta_excluir.status_code == 403
    assert MetaVenda.objects.filter(pk=meta_ana.pk).exists()


@pytest.mark.parametrize("perfil", ["gestor", "admin"])
def test_perfis_de_gestao_acessam_formulario_de_meta(client, criar_usuario, vendedores, perfil):
    client.force_login(criar_usuario(f"gestor_meta_{perfil}", perfil))
    resposta = client.get("/metas/nova")
    assert resposta.status_code == 200
    html = resposta.content.decode()
    assert 'name="csrfmiddlewaretoken"' in html
    assert 'name="vendedor"' in html
    assert 'name="data_inicial"' in html
    assert 'name="data_final"' in html
    assert 'name="valor_meta"' in html


def test_superuser_acessa_metas(client, usuario_superuser):
    client.force_login(usuario_superuser)
    assert client.get("/metas").status_code == 200
    assert client.get("/metas/nova").status_code == 200


def test_gestor_cria_meta_e_ve_mensagem(client_gestor, vendedores):
    resposta = client_gestor.post(
        "/metas/nova",
        {
            "vendedor": "101",
            "data_inicial": "2026-01-01",
            "data_final": "2026-01-31",
            "valor_meta": "1000.00",
        },
        follow=True,
    )
    assert resposta.status_code == 200
    assert resposta.redirect_chain[-1][0] == "/metas"
    assert "Meta cadastrada com sucesso." in resposta.content.decode()
    meta = MetaVenda.objects.get()
    assert meta.vendedor == vendedores["ana"]
    assert meta.valor_meta == Decimal("1000.00")


def test_gestor_post_invalido_mostra_erros_sem_salvar(client_gestor, vendedores):
    resposta = client_gestor.post(
        "/metas/nova",
        {
            "vendedor": "101",
            "data_inicial": "2026-02-01",
            "data_final": "2026-01-01",
            "valor_meta": "1000.00",
        },
    )
    assert resposta.status_code == 200
    assert "maior ou igual" in resposta.content.decode()
    assert MetaVenda.objects.count() == 0


def test_gestor_edita_e_exclui_meta(client_gestor, meta_ana, vendedores):
    resposta_get = client_gestor.get(f"/metas/{meta_ana.pk}/editar")
    assert resposta_get.status_code == 200
    assert "Editar meta" in resposta_get.content.decode()
    assert "2026-01-01" in resposta_get.content.decode()

    resposta_post = client_gestor.post(
        f"/metas/{meta_ana.pk}/editar",
        {
            "vendedor": "101",
            "data_inicial": "2026-01-01",
            "data_final": "2026-01-31",
            "valor_meta": "2500.00",
        },
        follow=True,
    )
    assert resposta_post.status_code == 200
    assert "Meta atualizada com sucesso." in resposta_post.content.decode()
    meta_ana.refresh_from_db()
    assert meta_ana.valor_meta == Decimal("2500.00")

    confirmacao = client_gestor.get(f"/metas/{meta_ana.pk}/excluir")
    assert confirmacao.status_code == 200
    assert "Excluir meta" in confirmacao.content.decode()
    assert "Ana Silva" in confirmacao.content.decode()

    exclusao = client_gestor.post(f"/metas/{meta_ana.pk}/excluir", follow=True)
    assert exclusao.status_code == 200
    assert "Meta excluída com sucesso." in exclusao.content.decode()
    assert not MetaVenda.objects.filter(pk=meta_ana.pk).exists()


def test_meta_inexistente_retorna_404(client_gestor):
    assert client_gestor.get("/metas/9999/editar").status_code == 404
    assert client_gestor.get("/metas/9999/excluir").status_code == 404


def test_meta_post_exige_csrf(usuario_gestor, vendedores):
    client_sem_csrf = Client(enforce_csrf_checks=True)
    client_sem_csrf.force_login(usuario_gestor)
    sem_token = client_sem_csrf.post(
        "/metas/nova",
        {
            "vendedor": "101",
            "data_inicial": "2026-01-01",
            "data_final": "2026-01-31",
            "valor_meta": "1000.00",
        },
    )
    assert sem_token.status_code == 403
    assert MetaVenda.objects.count() == 0

    pagina = client_sem_csrf.get("/metas/nova")
    token = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', pagina.content.decode()).group(
        1
    )
    com_token = client_sem_csrf.post(
        "/metas/nova",
        {
            "csrfmiddlewaretoken": token,
            "vendedor": "101",
            "data_inicial": "2026-01-01",
            "data_final": "2026-01-31",
            "valor_meta": "1000.00",
        },
    )
    assert com_token.status_code == 302
    assert MetaVenda.objects.count() == 1


def test_permissoes_dos_grupos_para_novos_modelos():
    leitor = Group.objects.get(name="leitor")
    admin = Group.objects.get(name="admin")
    codigos_leitor = set(leitor.permissions.values_list("codename", flat=True))
    codigos_admin = set(admin.permissions.values_list("codename", flat=True))
    assert {"view_metavenda", "view_produtovencimento"} <= codigos_leitor
    assert "add_metavenda" not in codigos_leitor
    assert {"add_metavenda", "change_metavenda", "delete_metavenda"} <= codigos_admin
    assert {
        "add_produtovencimento",
        "change_produtovencimento",
        "delete_produtovencimento",
    } <= codigos_admin
