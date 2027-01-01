"""Testes de alertas de vencimento: classificação, modelo, formulário, telas e RBAC."""

from __future__ import annotations

import re
from datetime import date, timedelta
from html.parser import HTMLParser

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, models, transaction
from django.db.models import ProtectedError
from django.test import Client

from vendas import services
from vendas.alertas import (
    DIAS_ALERTA_VENCIMENTO,
    classificar_validade,
    listar_produtos_vencimento,
    resumo_alertas,
)
from vendas.forms import FormularioProdutoVencimento
from vendas.models import Filial, ProdutoVencimento

pytestmark = pytest.mark.django_db

REFERENCIA = date(2026, 6, 15)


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
def filial():
    return Filial.objects.create(codigo=1, nome="Matriz")


@pytest.fixture
def produtos(filial):
    hoje = services.hoje()
    return {
        "vencido": ProdutoVencimento.objects.create(
            nome="Leite integral",
            lote="L-01",
            filial=filial,
            quantidade=3,
            data_validade=hoje - timedelta(days=2),
        ),
        "hoje": ProdutoVencimento.objects.create(
            nome="Iogurte natural",
            quantidade=5,
            data_validade=hoje,
        ),
        "a_vencer": ProdutoVencimento.objects.create(
            nome="Queijo mussarela",
            lote="L-02",
            filial=filial,
            quantidade=1,
            data_validade=hoje + timedelta(days=30),
        ),
        "ok": ProdutoVencimento.objects.create(
            nome="Café torrado",
            quantidade=10,
            data_validade=hoje + timedelta(days=31),
        ),
    }


# --- Classificação --------------------------------------------------------


@pytest.mark.parametrize(
    ("dias", "status", "rotulo", "badge"),
    [
        (-10, "vencido", "Vencido há 10 dias", "danger"),
        (-1, "vencido", "Vencido há 1 dia", "danger"),
        (0, "vence_hoje", "Vence hoje", "warning"),
        (1, "a_vencer", "Vence em 1 dia", "warning"),
        (29, "a_vencer", "Vence em 29 dias", "warning"),
        (30, "a_vencer", "Vence em 30 dias", "warning"),
        (31, "ok", "OK", "success"),
        (365, "ok", "OK", "success"),
    ],
)
def test_classificar_validade_bordas(dias, status, rotulo, badge):
    data_validade = REFERENCIA + timedelta(days=dias)
    resultado = classificar_validade(data_validade, REFERENCIA)
    assert resultado == {
        "status": status,
        "dias": dias,
        "rotulo": rotulo,
        "badge": badge,
    }


def test_classificar_validade_usa_hoje_como_referencia_padrao():
    hoje = services.hoje()
    assert classificar_validade(hoje)["status"] == "vence_hoje"
    assert (
        classificar_validade(hoje + timedelta(days=DIAS_ALERTA_VENCIMENTO))["status"] == "a_vencer"
    )
    assert classificar_validade(hoje + timedelta(days=DIAS_ALERTA_VENCIMENTO + 1))["status"] == "ok"


# --- Modelo ---------------------------------------------------------------


def test_produto_campos_tipos_constraints_e_str(filial):
    campo_validade = ProdutoVencimento._meta.get_field("data_validade")
    campo_filial = ProdutoVencimento._meta.get_field("filial")
    campo_nome = ProdutoVencimento._meta.get_field("nome")
    assert campo_validade.db_index is True
    assert isinstance(campo_nome, models.CharField)
    assert campo_nome.max_length == 250
    assert campo_filial.remote_field.on_delete is models.PROTECT
    assert campo_filial.null is True
    assert campo_filial.blank is True
    nomes_constraints = {c.name for c in ProdutoVencimento._meta.constraints}
    assert "produto_vencimento_quantidade_positiva" in nomes_constraints

    produto = ProdutoVencimento.objects.create(
        nome="Leite", lote="L-1", filial=filial, quantidade=2, data_validade=REFERENCIA
    )
    assert str(produto) == "Leite — lote L-1 (validade 2026-06-15)"
    sem_lote = ProdutoVencimento.objects.create(nome="Água", data_validade=REFERENCIA, filial=None)
    assert str(sem_lote) == "Água (validade 2026-06-15)"


def test_produto_quantidade_invalida_rejeitada(filial):
    with pytest.raises(IntegrityError), transaction.atomic():
        ProdutoVencimento.objects.create(nome="Zero", quantidade=0, data_validade=REFERENCIA)
    produto = ProdutoVencimento(
        nome="Negativo", quantidade=0, data_validade=REFERENCIA, filial=filial
    )
    with pytest.raises(ValidationError) as exc:
        produto.full_clean()
    assert "quantidade" in exc.value.message_dict


def test_produto_filial_protect_impede_apagar_filial(filial):
    ProdutoVencimento.objects.create(nome="Leite", filial=filial, data_validade=REFERENCIA)
    with pytest.raises(ProtectedError):
        filial.delete()


# --- Serviços -------------------------------------------------------------


def test_listar_produtos_vencimento_apenas_alertas(produtos):
    itens = listar_produtos_vencimento(referencia=services.hoje(), apenas_alertas=True)
    ids = [item["id"] for item in itens]
    assert ids == [
        produtos["vencido"].pk,
        produtos["hoje"].pk,
        produtos["a_vencer"].pk,
    ]
    assert [item["status"] for item in itens] == ["vencido", "vence_hoje", "a_vencer"]
    assert [item["rotulo"] for item in itens] == [
        "Vencido há 2 dias",
        "Vence hoje",
        "Vence em 30 dias",
    ]
    assert itens[0]["filial"] == produtos["vencido"].filial
    assert itens[0]["lote"] == "L-01"
    assert itens[0]["quantidade"] == 3
    assert itens[1]["filial"] is None


def test_listar_produtos_vencimento_todos_inclui_ok(produtos):
    itens = listar_produtos_vencimento(referencia=services.hoje())
    assert len(itens) == 4
    assert itens[-1]["status"] == "ok"
    assert itens[-1]["id"] == produtos["ok"].pk
    assert itens[-1]["rotulo"] == "OK"


def test_resumo_alertas(produtos):
    hoje = services.hoje()
    resumo = resumo_alertas(referencia=hoje)
    assert resumo["vencidos"] == 1
    assert resumo["vencem_hoje"] == 1
    assert resumo["a_vencer"] == 1
    assert resumo["total_alertas"] == 3
    assert resumo["total"] == 4
    assert resumo["referencia"] == hoje
    assert resumo["limite"] == hoje + timedelta(days=30)


def test_resumo_alertas_vazio():
    resumo = resumo_alertas(referencia=REFERENCIA)
    assert resumo["vencidos"] == 0
    assert resumo["vencem_hoje"] == 0
    assert resumo["a_vencer"] == 0
    assert resumo["total_alertas"] == 0
    assert resumo["total"] == 0


# --- Formulário -----------------------------------------------------------


def test_formulario_produto_valido_com_e_sem_filial(filial):
    form = FormularioProdutoVencimento(
        data={
            "nome": "Presunto fatiado",
            "lote": "L-99",
            "filial": str(filial.pk),
            "quantidade": "4",
            "data_validade": "2026-07-01",
        }
    )
    assert form.is_valid(), form.errors
    produto = form.save()
    assert produto.nome == "Presunto fatiado"
    assert produto.lote == "L-99"
    assert produto.filial == filial
    assert produto.quantidade == 4
    assert produto.data_validade == date(2026, 7, 1)

    sem_filial = FormularioProdutoVencimento(
        data={
            "nome": "Arroz",
            "lote": "",
            "filial": "",
            "quantidade": "1",
            "data_validade": "2026-08-15",
        }
    )
    assert sem_filial.is_valid(), sem_filial.errors
    assert sem_filial.save().filial is None


def test_formulario_produto_invalido():
    vazio = FormularioProdutoVencimento(data={})
    assert not vazio.is_valid()
    assert "Informe o nome do produto" in vazio.errors["nome"][0]
    assert "Informe a quantidade" in vazio.errors["quantidade"][0]
    assert "Informe a data de validade" in vazio.errors["data_validade"][0]

    invalido = FormularioProdutoVencimento(
        data={
            "nome": "Leite",
            "lote": "",
            "filial": "",
            "quantidade": "0",
            "data_validade": "15/06/2026",
        }
    )
    assert not invalido.is_valid()
    assert "maior ou igual a 1" in invalido.errors["quantidade"][0]
    assert "data válida" in invalido.errors["data_validade"][0]

    nao_inteira = FormularioProdutoVencimento(
        data={
            "nome": "Leite",
            "lote": "",
            "filial": "",
            "quantidade": "abc",
            "data_validade": "2026-06-15",
        }
    )
    assert not nao_inteira.is_valid()
    assert "quantidade inteira" in nao_inteira.errors["quantidade"][0]


# --- Telas, rotas e RBAC --------------------------------------------------


def test_rotas_de_alertas_exigem_autenticacao(client, produtos):
    produto = produtos["vencido"]
    for rota in (
        "/alertas-vencimento",
        "/produtos-vencimento",
        "/produtos-vencimento/novo",
        f"/produtos-vencimento/{produto.pk}/editar",
        f"/produtos-vencimento/{produto.pk}/excluir",
    ):
        resposta = client.get(rota)
        assert resposta.status_code == 302, rota
        assert resposta["Location"].startswith("/login/")


def test_leitor_ve_tela_de_alertas_com_classificacao(client_leitor, produtos):
    resposta = client_leitor.get("/alertas-vencimento")
    assert resposta.status_code == 200
    html = resposta.content.decode()
    assert "Alertas de vencimento" in html
    assert "Leite integral" in html
    assert "Iogurte natural" in html
    assert "Queijo mussarela" in html
    assert "Café torrado" not in html
    assert "Vencido há 2 dias" in html
    assert "Vence hoje" in html
    assert "Vence em 30 dias" in html
    assert "Matriz" in html
    assert "Novo item" not in html
    assert "/produtos-vencimento/novo" not in html
    assert "/produtos-vencimento" in html
    ids = ids_do_html(html)
    assert len(ids) == len(set(ids))


def test_leitor_ve_lista_completa_de_produtos(client_leitor, produtos):
    resposta = client_leitor.get("/produtos-vencimento")
    assert resposta.status_code == 200
    html = resposta.content.decode()
    for nome in ("Leite integral", "Iogurte natural", "Queijo mussarela", "Café torrado"):
        assert nome in html
    assert ">OK<" in html
    assert "Novo item" not in html
    assert "/produtos-vencimento/novo" not in html


def test_estados_vazios_de_alertas_e_produtos(client_leitor):
    alertas = client_leitor.get("/alertas-vencimento")
    assert alertas.status_code == 200
    assert "Nenhum item vencido ou vencendo nos próximos 30 dias." in alertas.content.decode()

    produtos = client_leitor.get("/produtos-vencimento")
    assert produtos.status_code == 200
    assert "Nenhum produto cadastrado ainda." in produtos.content.decode()


def test_leitor_recebe_403_em_acoes_de_gestao_de_produto(client_leitor, produtos):
    produto = produtos["vencido"]
    assert client_leitor.get("/produtos-vencimento/novo").status_code == 403
    assert client_leitor.get(f"/produtos-vencimento/{produto.pk}/editar").status_code == 403
    assert client_leitor.get(f"/produtos-vencimento/{produto.pk}/excluir").status_code == 403
    resposta_post = client_leitor.post(
        "/produtos-vencimento/novo",
        {
            "nome": "Novo",
            "lote": "",
            "filial": "",
            "quantidade": "1",
            "data_validade": "2026-07-01",
        },
    )
    assert resposta_post.status_code == 403
    assert ProdutoVencimento.objects.count() == 4
    assert client_leitor.post(f"/produtos-vencimento/{produto.pk}/excluir").status_code == 403
    assert ProdutoVencimento.objects.filter(pk=produto.pk).exists()


@pytest.mark.parametrize("perfil", ["gestor", "admin"])
def test_perfis_de_gestao_acessam_formulario_de_produto(client, criar_usuario, filial, perfil):
    client.force_login(criar_usuario(f"gestor_produto_{perfil}", perfil))
    resposta = client.get("/produtos-vencimento/novo")
    assert resposta.status_code == 200
    html = resposta.content.decode()
    assert 'name="csrfmiddlewaretoken"' in html
    assert 'name="nome"' in html
    assert 'name="lote"' in html
    assert 'name="filial"' in html
    assert 'name="quantidade"' in html
    assert 'name="data_validade"' in html
    assert "Matriz" in html


def test_gestor_cria_produto_e_ve_mensagem(client_gestor, filial):
    resposta = client_gestor.post(
        "/produtos-vencimento/novo",
        {
            "nome": "Manteiga",
            "lote": "L-10",
            "filial": str(filial.pk),
            "quantidade": "2",
            "data_validade": "2026-06-20",
        },
        follow=True,
    )
    assert resposta.status_code == 200
    assert resposta.redirect_chain[-1][0] == "/produtos-vencimento"
    assert "Produto cadastrado com sucesso." in resposta.content.decode()
    produto = ProdutoVencimento.objects.get()
    assert produto.nome == "Manteiga"
    assert produto.filial == filial


def test_gestor_post_invalido_de_produto_mostra_erros(client_gestor):
    resposta = client_gestor.post(
        "/produtos-vencimento/novo",
        {"nome": "", "lote": "", "filial": "", "quantidade": "0", "data_validade": ""},
    )
    assert resposta.status_code == 200
    html = resposta.content.decode()
    assert "Informe o nome do produto" in html
    assert "maior ou igual a 1" in html
    assert "Informe a data de validade" in html
    assert ProdutoVencimento.objects.count() == 0


def test_gestor_edita_e_exclui_produto(client_gestor, produtos, filial):
    produto = produtos["vencido"]
    resposta_get = client_gestor.get(f"/produtos-vencimento/{produto.pk}/editar")
    assert resposta_get.status_code == 200
    assert "Editar produto" in resposta_get.content.decode()
    assert "Leite integral" in resposta_get.content.decode()

    resposta_post = client_gestor.post(
        f"/produtos-vencimento/{produto.pk}/editar",
        {
            "nome": "Leite desnatado",
            "lote": "L-77",
            "filial": str(filial.pk),
            "quantidade": "7",
            "data_validade": "2026-12-31",
        },
        follow=True,
    )
    assert resposta_post.status_code == 200
    assert "Produto atualizado com sucesso." in resposta_post.content.decode()
    produto.refresh_from_db()
    assert produto.nome == "Leite desnatado"
    assert produto.lote == "L-77"
    assert produto.quantidade == 7
    assert produto.data_validade == date(2026, 12, 31)

    confirmacao = client_gestor.get(f"/produtos-vencimento/{produto.pk}/excluir")
    assert confirmacao.status_code == 200
    assert "Excluir produto" in confirmacao.content.decode()
    assert "Leite desnatado" in confirmacao.content.decode()

    exclusao = client_gestor.post(f"/produtos-vencimento/{produto.pk}/excluir", follow=True)
    assert exclusao.status_code == 200
    assert "Produto excluído com sucesso." in exclusao.content.decode()
    assert not ProdutoVencimento.objects.filter(pk=produto.pk).exists()


def test_produto_inexistente_retorna_404(client_gestor):
    assert client_gestor.get("/produtos-vencimento/9999/editar").status_code == 404
    assert client_gestor.get("/produtos-vencimento/9999/excluir").status_code == 404


def test_produto_post_exige_csrf(usuario_gestor, filial):
    client_sem_csrf = Client(enforce_csrf_checks=True)
    client_sem_csrf.force_login(usuario_gestor)
    sem_token = client_sem_csrf.post(
        "/produtos-vencimento/novo",
        {
            "nome": "Manteiga",
            "lote": "",
            "filial": "",
            "quantidade": "1",
            "data_validade": "2026-06-20",
        },
    )
    assert sem_token.status_code == 403
    assert ProdutoVencimento.objects.count() == 0

    pagina = client_sem_csrf.get("/produtos-vencimento/novo")
    token = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', pagina.content.decode()).group(
        1
    )
    com_token = client_sem_csrf.post(
        "/produtos-vencimento/novo",
        {
            "csrfmiddlewaretoken": token,
            "nome": "Manteiga",
            "lote": "",
            "filial": str(filial.pk),
            "quantidade": "1",
            "data_validade": "2026-06-20",
        },
    )
    assert com_token.status_code == 302
    assert ProdutoVencimento.objects.count() == 1


# --- Dashboard, navegação e admin ----------------------------------------


def test_dashboard_e_navegacao_tem_links_funcionais_para_metas_e_alertas(client_leitor, produtos):
    resposta = client_leitor.get("/")
    assert resposta.status_code == 200
    html = resposta.content.decode()
    assert 'href="/metas"' in html
    assert 'href="/alertas-vencimento"' in html
    assert "Metas de vendas" in html
    assert "Alertas de vencimento" in html
    assert "Vencidos: 1" in html
    assert "Vencem hoje: 1" in html
    assert "A vencer em até 30 dias: 1" in html
    ids = ids_do_html(html)
    assert len(ids) == len(set(ids))

    for rota in ("/metas", "/alertas-vencimento"):
        assert client_leitor.get(rota).status_code == 200, rota


def test_admin_site_registra_novos_modelos(client_admin_site):
    assert client_admin_site.get("/admin/vendas/metavenda/").status_code == 200
    assert client_admin_site.get("/admin/vendas/produtovencimento/").status_code == 200
    assert client_admin_site.get("/admin/vendas/metavenda/add/").status_code == 200
    assert client_admin_site.get("/admin/vendas/produtovencimento/add/").status_code == 200
