"""Testes do ETL idempotente e do comando importar_legado."""

from __future__ import annotations

import json
from decimal import Decimal
from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import override_settings

from vendas.etl import (
    FonteLegadoInvalida,
    FonteLegadoNaoConfigurada,
    carregar_dados_arquivo,
    carregar_dados_banco,
    carregar_dados_legado,
    importar_dados,
)
from vendas.models import Filial, VendaDiariaFilial, VendaDiariaVendedor, Vendedor

pytestmark = pytest.mark.django_db


def dados_validos() -> dict:
    return {
        "vendedores": [
            {"idvendedor": 1, "codigo": 101, "nome": "  Ana   Silva ", "email": "ANA@Exemplo.com"},
            {"idvendedor": 2, "codigo": 102, "nome": "Bruno", "email": "bruno@exemplo.com"},
        ],
        "vendas": [
            {
                "idvenda_por_dia_por_vendedor": 1,
                "vendedor_idvendedor": 1,
                "valor": 100.5,
                "data": "2026-01-05",
            },
            {
                "idvenda_por_dia_por_vendedor": 2,
                "vendedor_idvendedor": 1,
                "valor": "200.26",
                "data": "2026-01-05",
            },
            {
                "idvenda_por_dia_por_vendedor": 3,
                "vendedor_idvendedor": 2,
                "valor": 50.00,
                "data": "2026-02-01T02:00:00Z",
            },
            {
                "idvenda_por_dia_por_vendedor": 4,
                "vendedor_idvendedor": 2,
                "valor": 25.00,
                "data": "2026-02-10",
            },
        ],
    }


def test_importacao_cria_normaliza_e_reconcilia():
    resultado = importar_dados(dados_validos())

    assert resultado["ok"] is True
    assert resultado["vendedores"] == {
        "lidos": 2,
        "criados": 2,
        "atualizados": 0,
        "inalterados": 0,
        "rejeitados": 0,
        "rejeicoes": [],
    }
    ana = Vendedor.objects.get(codigo=101)
    assert ana.nome == "Ana Silva"
    assert ana.email == "ana@exemplo.com"
    assert ana.legado_id == 1

    assert VendaDiariaVendedor.objects.count() == 3
    venda_ana = VendaDiariaVendedor.objects.get(vendedor=ana, data="2026-01-05")
    assert venda_ana.valor == Decimal("300.76")
    assert venda_ana.legado_id == 1

    bruno = Vendedor.objects.get(codigo=102)
    # 2026-02-01T02:00:00Z -> 2026-01-31 23:00 em America/Sao_Paulo
    venda_bruno = VendaDiariaVendedor.objects.get(vendedor=bruno, data="2026-01-31")
    assert venda_bruno.valor == Decimal("50.00")

    assert resultado["vendas_vendedor"]["lidos"] == 4
    assert resultado["vendas_vendedor"]["criados"] == 3
    assert resultado["vendas_vendedor"]["consolidados"] == 1
    rec = resultado["reconciliacao"]["vendas_vendedor"]
    assert rec["ok"] is True
    assert rec["origem"] == {"registros": 3, "total": "375.76"}
    assert rec["alvo"] == {"registros": 3, "total": "375.76"}


def test_segunda_execucao_e_idempotente():
    importar_dados(dados_validos())
    resultado = importar_dados(dados_validos())

    assert Vendedor.objects.count() == 2
    assert VendaDiariaVendedor.objects.count() == 3
    assert resultado["vendedores"]["criados"] == 0
    assert resultado["vendedores"]["inalterados"] == 2
    assert resultado["vendas_vendedor"]["criados"] == 0
    assert resultado["vendas_vendedor"]["inalterados"] == 3
    assert resultado["reconciliacao"]["vendas_vendedor"]["ok"] is True


def test_reimportacao_atualiza_registros_alterados():
    importar_dados(dados_validos())
    dados = dados_validos()
    dados["vendedores"][0]["nome"] = "Ana Souza"
    dados["vendas"][3]["valor"] = 30.00
    resultado = importar_dados(dados)

    assert resultado["vendedores"]["atualizados"] == 1
    assert resultado["vendas_vendedor"]["atualizados"] == 1
    assert Vendedor.objects.get(codigo=101).nome == "Ana Souza"
    assert VendaDiariaVendedor.objects.get(
        vendedor__codigo=102, data="2026-02-10"
    ).valor == Decimal("30.00")
    assert resultado["reconciliacao"]["vendas_vendedor"]["ok"] is True


def test_dry_run_nao_persiste_dados():
    resultado = importar_dados(dados_validos(), dry_run=True)

    assert resultado["dry_run"] is True
    assert resultado["vendedores"]["criados"] == 2
    assert resultado["vendas_vendedor"]["criados"] == 3
    assert Vendedor.objects.count() == 0
    assert VendaDiariaVendedor.objects.count() == 0


def test_rejeita_orfaos_negativos_e_registra_motivos():
    dados = {
        "vendedores": [
            {"idvendedor": 1, "codigo": 101, "nome": "Ana", "email": "invalido-email"},
            {"idvendedor": 2, "codigo": "", "nome": "Sem Codigo"},
            {"idvendedor": 3, "codigo": 101, "nome": "Duplicado"},
        ],
        "vendas": [
            {
                "idvenda_por_dia_por_vendedor": 1,
                "vendedor_idvendedor": 1,
                "valor": 10,
                "data": "2026-01-01",
            },
            {
                "idvenda_por_dia_por_vendedor": 2,
                "vendedor_idvendedor": 99,
                "valor": 10,
                "data": "2026-01-01",
            },
            {
                "idvenda_por_dia_por_vendedor": 3,
                "vendedor_idvendedor": 1,
                "valor": -1,
                "data": "2026-01-01",
            },
            {
                "idvenda_por_dia_por_vendedor": 4,
                "vendedor_idvendedor": 1,
                "valor": 10,
                "data": "data-invalida",
            },
            {
                "idvenda_por_dia_por_vendedor": 5,
                "vendedor_idvendedor": 1,
                "valor": "abc",
                "data": "2026-01-02",
            },
        ],
    }
    resultado = importar_dados(dados)

    assert resultado["ok"] is False
    assert resultado["vendedores"]["criados"] == 1
    assert resultado["vendedores"]["rejeitados"] == 2
    motivos = {r["motivo"] for r in resultado["vendedores"]["rejeicoes"]}
    assert "codigo duplicado na origem" in motivos
    assert any("idvendedor ou codigo" in motivo for motivo in motivos)
    assert resultado["avisos"] == [{"motivo": "email_invalido_descartado", "idvendedor": 1}]

    assert resultado["vendas_vendedor"]["lidos"] == 5
    assert resultado["vendas_vendedor"]["criados"] == 1
    assert resultado["vendas_vendedor"]["rejeitados"] == 4
    motivos_venda = {r["motivo"] for r in resultado["vendas_vendedor"]["rejeicoes"]}
    assert motivos_venda == {
        "órfão: entidade de origem inexistente",
        "valor negativo não suportado",
        "data ausente ou inválida",
        "valor ausente ou inválido",
    }
    assert resultado["reconciliacao"]["vendas_vendedor"]["ok"] is True


def test_arredondamento_half_up_converte_valor():
    dados = {
        "vendedores": [{"idvendedor": 1, "codigo": 1, "nome": "Ana", "email": ""}],
        "vendas": [
            {
                "idvenda_por_dia_por_vendedor": 1,
                "vendedor_idvendedor": 1,
                "valor": 10.005,
                "data": "2026-01-01",
            },
            {
                "idvenda_por_dia_por_vendedor": 2,
                "vendedor_idvendedor": 1,
                "valor": 10.004,
                "data": "2026-01-02",
            },
        ],
    }
    importar_dados(dados)
    assert VendaDiariaVendedor.objects.get(data="2026-01-01").valor == Decimal("10.01")
    assert VendaDiariaVendedor.objects.get(data="2026-01-02").valor == Decimal("10.00")


def test_importa_filiais_e_vendas_por_filial():
    dados = {
        "vendedores": [],
        "vendas": [],
        "filiais": [
            {"idfilial": 1, "codigo": 10, "nome": "Matriz"},
            {"idfilial": 2, "codigo": 20, "nome": "Filial Sul"},
        ],
        "vendas_filial": [
            {
                "idvenda_por_dia_por_filial": 1,
                "filial_idfilial": 1,
                "valor": 100,
                "data": "2026-01-01",
            },
            {
                "idvenda_por_dia_por_filial": 2,
                "filial_idfilial": 2,
                "valor": 50,
                "data": "2026-01-01",
            },
            {
                "idvenda_por_dia_por_filial": 3,
                "filial_idfilial": 99,
                "valor": 10,
                "data": "2026-01-01",
            },
        ],
    }
    resultado = importar_dados(dados)
    assert Filial.objects.count() == 2
    assert VendaDiariaFilial.objects.count() == 2
    assert resultado["vendas_filial"]["rejeitados"] == 1
    assert resultado["reconciliacao"]["vendas_filial"]["ok"] is True
    assert resultado["reconciliacao"]["vendas_filial"]["alvo"]["total"] == "150.00"


def test_existente_por_codigo_sem_legado_id_e_vinculado():
    Vendedor.objects.create(codigo=101, nome="Antigo", legado_id=None)
    resultado = importar_dados(
        {
            "vendedores": [
                {"idvendedor": 7, "codigo": 101, "nome": "Novo", "email": "novo@exemplo.com"}
            ],
            "vendas": [],
        }
    )
    vendedor = Vendedor.objects.get(codigo=101)
    assert vendedor.legado_id == 7
    assert vendedor.nome == "Novo"
    assert resultado["vendedores"]["atualizados"] == 1


def test_carregar_dados_arquivo_invalido(tmp_path):
    with pytest.raises(FonteLegadoInvalida):
        carregar_dados_arquivo(tmp_path / "nao-existe.json")

    arquivo = tmp_path / "invalido.json"
    arquivo.write_text("{isso não é json", encoding="utf-8")
    with pytest.raises(FonteLegadoInvalida):
        carregar_dados_arquivo(arquivo)

    lista = tmp_path / "lista.json"
    lista.write_text("[]", encoding="utf-8")
    with pytest.raises(FonteLegadoInvalida):
        carregar_dados_arquivo(lista)


@override_settings(WSBI_LEGADO_DATABASE_URL="")
def test_carregar_dados_legado_sem_configuracao():
    with pytest.raises(FonteLegadoNaoConfigurada):
        carregar_dados_legado()


def test_carregar_dados_banco_le_somente_leitura(monkeypatch):
    executadas = []

    class CursorFake:
        def __init__(self):
            self.resultado = []

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def execute(self, sql, params=None):
            executadas.append(sql)
            if "information_schema.tables" in sql:
                self.resultado = [
                    {"table_name": "vendedor"},
                    {"table_name": "venda_por_dia_por_vendedor"},
                    {"table_name": "filial"},
                    {"table_name": "venda_por_dia_por_filial"},
                ]
            elif "FROM vendedor" in sql:
                self.resultado = [
                    {"idvendedor": 1, "codigo": 10, "nome": "Ana", "email": "ana@exemplo.com"}
                ]
            elif "FROM venda_por_dia_por_vendedor" in sql:
                self.resultado = [
                    {
                        "idvenda_por_dia_por_vendedor": 1,
                        "valor": 10.5,
                        "data": "2026-01-01",
                        "vendedor_idvendedor": 1,
                    }
                ]
            elif "FROM filial" in sql:
                self.resultado = [{"idfilial": 1, "codigo": 1, "nome": "Matriz"}]
            else:
                self.resultado = [
                    {
                        "idvenda_por_dia_por_filial": 1,
                        "valor": 5.0,
                        "data": "2026-01-01",
                        "filial_idfilial": 1,
                    }
                ]

        def fetchall(self):
            return self.resultado

    class ConexaoFake:
        def __init__(self):
            self.read_only = False
            self.cursor_obj = CursorFake()

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def cursor(self):
            return self.cursor_obj

    conexao = ConexaoFake()
    monkeypatch.setattr("psycopg.connect", lambda dsn, **kwargs: conexao)
    dados = carregar_dados_banco(dsn="postgres://ro:senha@legado/frinexbi", timeout=5)

    assert conexao.read_only is True
    assert dados["vendedores"][0]["codigo"] == 10
    assert len(dados["vendas"]) == 1
    assert len(dados["filiais"]) == 1
    assert len(dados["vendas_filial"]) == 1
    assert any("information_schema.tables" in sql for sql in executadas)


def test_comando_importa_arquivo_e_grava_relatorio(tmp_path):
    origem = tmp_path / "legado.json"
    origem.write_text(json.dumps(dados_validos()), encoding="utf-8")
    saida_relatorio = tmp_path / "relatorios" / "importacao.json"
    stdout = StringIO()

    call_command(
        "importar_legado",
        f"--fonte-arquivo={origem}",
        f"--saida-relatorio={saida_relatorio}",
        stdout=stdout,
    )

    assert Vendedor.objects.count() == 2
    assert VendaDiariaVendedor.objects.count() == 3
    relatorio = json.loads(saida_relatorio.read_text(encoding="utf-8"))
    assert relatorio["ok"] is True
    assert "reconciliação vendas por vendedor" in stdout.getvalue()


def test_comando_dry_run_json_nao_persiste(tmp_path):
    origem = tmp_path / "legado.json"
    origem.write_text(json.dumps(dados_validos()), encoding="utf-8")
    stdout = StringIO()

    call_command(
        "importar_legado", f"--fonte-arquivo={origem}", "--dry-run", "--json", stdout=stdout
    )

    resultado = json.loads(stdout.getvalue())
    assert resultado["dry_run"] is True
    assert Vendedor.objects.count() == 0


def test_comando_json_com_rejeicao_retorna_erro(tmp_path):
    origem = tmp_path / "legado.json"
    origem.write_text(
        json.dumps(
            {
                "vendedores": [{"idvendedor": 1, "codigo": 1, "nome": "Ana"}],
                "vendas": [
                    {
                        "idvenda_por_dia_por_vendedor": 1,
                        "vendedor_idvendedor": 99,
                        "valor": 10,
                        "data": "2026-01-01",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    stdout = StringIO()
    with pytest.raises(CommandError):
        call_command("importar_legado", f"--fonte-arquivo={origem}", "--json", stdout=stdout)
    resultado = json.loads(stdout.getvalue())
    assert resultado["ok"] is False


@override_settings(WSBI_LEGADO_DATABASE_URL="")
def test_comando_sem_fonte_retorna_erro():
    with pytest.raises(CommandError):
        call_command("importar_legado", stdout=StringIO())
