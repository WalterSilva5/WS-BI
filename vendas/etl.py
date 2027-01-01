"""ETL idempotente do legado Frinex (`frinexbi`) para o modelo alvo do WS-BI.

A fonte pode ser:
- um arquivo JSON de exportação (útil para testes, homologação e cargas offline);
- um PostgreSQL legado configurado por `WSBI_LEGADO_DATABASE_URL`, lido em
  modo somente leitura.

O ETL nunca grava na origem. Ele valida, normaliza, consolida duplicatas pela
chave de grão (vendedor/filial + data), registra rejeições/divergências e
reconcilia contagem e soma contra o alvo. Rodar duas vezes com a mesma fonte
não duplica registros.
"""

from __future__ import annotations

import json
import logging
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.db.models import DateField, Sum
from django.db.models.functions import TruncMonth

from vendas.models import Filial, VendaDiariaFilial, VendaDiariaVendedor, Vendedor

logger = logging.getLogger("wsbi.etl")

FUSO_NEGOCIO = ZoneInfo("America/Sao_Paulo")
CENTAVO = Decimal("0.01")
TOLERANCIA_RECONCILIACAO = Decimal("0.01")


class FonteLegadoNaoConfigurada(RuntimeError):
    """Levantada quando nem arquivo nem URL de banco legado foram informados."""


class FonteLegadoInvalida(ValueError):
    """Levantada quando o arquivo/estrutura da fonte legada é inválido."""


def _para_int(valor: Any) -> int | None:
    if valor is None or isinstance(valor, bool):
        return None
    try:
        return int(str(valor).strip())
    except (TypeError, ValueError):
        return None


def _normalizar_nome(valor: Any) -> str:
    return " ".join(str(valor or "").split())


def _normalizar_email(valor: Any) -> tuple[str | None, bool]:
    """Retorna (email_normalizado, valido). Vazio é válido (None)."""
    if valor is None:
        return None, True
    texto = str(valor).strip().lower()
    if not texto:
        return None, True
    try:
        validate_email(texto)
    except ValidationError:
        return None, False
    return texto, True


def _normalizar_data(valor: Any) -> date | None:
    """Converte data/timestamp para data local de negócio (America/Sao_Paulo)."""
    if valor is None:
        return None
    if isinstance(valor, datetime):
        if valor.tzinfo is not None:
            return valor.astimezone(FUSO_NEGOCIO).date()
        return valor.date()
    if isinstance(valor, date):
        return valor
    texto = str(valor).strip()
    if not texto:
        return None
    if texto.endswith("Z"):
        texto = f"{texto[:-1]}+00:00"
    try:
        return _normalizar_data(datetime.fromisoformat(texto))
    except ValueError:
        try:
            return date.fromisoformat(texto[:10])
        except ValueError:
            return None


def _converter_valor(valor: Any, divergencias: list[dict]) -> Decimal | None:
    """Converte valor monetário para Decimal(14,2) half-up, registrando diferença > 0,01."""
    if valor is None or (isinstance(valor, str) and not valor.strip()):
        return None
    try:
        bruto = Decimal(str(valor).strip())
    except (InvalidOperation, ValueError):
        return None
    if not bruto.is_finite():
        return None
    arredondado = bruto.quantize(CENTAVO, rounding="ROUND_HALF_UP")
    if abs(bruto - arredondado) > TOLERANCIA_RECONCILIACAO:
        divergencias.append({"valor_origem": str(bruto), "valor_convertido": str(arredondado)})
    return arredondado


def carregar_dados_arquivo(caminho: str | Path) -> dict:
    caminho = Path(caminho)
    try:
        dados = json.loads(caminho.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise FonteLegadoInvalida(f"Arquivo de origem não encontrado: {caminho}") from exc
    except json.JSONDecodeError as exc:
        raise FonteLegadoInvalida(f"JSON inválido em {caminho}: {exc}") from exc
    if not isinstance(dados, dict):
        raise FonteLegadoInvalida("A raiz do JSON de origem deve ser um objeto.")
    return dados


def carregar_dados_banco(dsn: str | None = None, timeout: int | None = None) -> dict:
    """Lê tabelas do PostgreSQL legado com sessão somente leitura."""
    dsn = dsn or settings.WSBI_LEGADO_DATABASE_URL
    timeout = timeout or settings.WSBI_LEGADO_TIMEOUT
    if not dsn:
        raise FonteLegadoNaoConfigurada(
            "Configure WSBI_LEGADO_DATABASE_URL ou informe --fonte-arquivo."
        )

    import psycopg
    from psycopg.rows import dict_row

    with psycopg.connect(dsn, connect_timeout=timeout, row_factory=dict_row) as conexao:
        conexao.read_only = True
        with conexao.cursor() as cursor:
            cursor.execute(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = current_schema()"
            )
            tabelas = {linha["table_name"] for linha in cursor.fetchall()}

            if "vendedor" not in tabelas:
                raise FonteLegadoInvalida("Tabela 'vendedor' não encontrada na base legada.")
            cursor.execute(
                "SELECT idvendedor, codigo, nome, email FROM vendedor ORDER BY idvendedor"
            )
            vendedores = cursor.fetchall()

            vendas = []
            if "venda_por_dia_por_vendedor" in tabelas:
                cursor.execute(
                    "SELECT idvenda_por_dia_por_vendedor, valor, data, vendedor_idvendedor "
                    "FROM venda_por_dia_por_vendedor ORDER BY idvenda_por_dia_por_vendedor"
                )
                vendas = cursor.fetchall()

            filiais: list[dict] = []
            vendas_filial: list[dict] = []
            if "filial" in tabelas:
                cursor.execute("SELECT idfilial, codigo, nome FROM filial ORDER BY idfilial")
                filiais = cursor.fetchall()
            if "venda_por_dia_por_filial" in tabelas:
                cursor.execute(
                    "SELECT idvenda_por_dia_por_filial, valor, data, filial_idfilial "
                    "FROM venda_por_dia_por_filial ORDER BY idvenda_por_dia_por_filial"
                )
                vendas_filial = cursor.fetchall()

    return {
        "vendedores": vendedores,
        "vendas": vendas,
        "filiais": filiais,
        "vendas_filial": vendas_filial,
    }


def carregar_dados_legado(fonte_arquivo: str | Path | None = None) -> dict:
    if fonte_arquivo:
        return carregar_dados_arquivo(fonte_arquivo)
    return carregar_dados_banco()


def _novo_resultado_entidade() -> dict:
    return {
        "lidos": 0,
        "criados": 0,
        "atualizados": 0,
        "inalterados": 0,
        "rejeitados": 0,
        "rejeicoes": [],
        "avisos": [],
    }


def _novo_resultado_vendas() -> dict:
    resultado = _novo_resultado_entidade()
    resultado.update(
        {
            "consolidados": 0,
            "divergencias_valor": [],
        }
    )
    return resultado


def _rejeitar(resultado: dict, motivo: str, registro: dict) -> None:
    resultado["rejeitados"] += 1
    resultado["rejeicoes"].append({"motivo": motivo, "registro": registro})


def _importar_vendedores(itens: list[dict], resultado: dict) -> dict[int, Vendedor]:
    mapa: dict[int, Vendedor] = {
        v.legado_id: v for v in Vendedor.objects.exclude(legado_id__isnull=True)
    }
    vistos_codigo: set[int] = set()

    for item in itens:
        resultado["lidos"] += 1
        id_legado = _para_int(item.get("idvendedor"))
        codigo = _para_int(item.get("codigo"))
        nome = _normalizar_nome(item.get("nome"))
        email, email_valido = _normalizar_email(item.get("email"))

        if id_legado is None or codigo is None:
            _rejeitar(resultado, "idvendedor ou codigo ausente/inválido", item)
            continue
        if not nome:
            _rejeitar(resultado, "nome vazio", item)
            continue
        if not email_valido:
            # Mantém o cadastro e apenas descarta o e-mail inválido, registrando aviso.
            resultado["avisos"].append(
                {"motivo": "email_invalido_descartado", "idvendedor": id_legado}
            )
        if codigo in vistos_codigo:
            _rejeitar(resultado, "codigo duplicado na origem", item)
            continue
        vistos_codigo.add(codigo)

        existente = mapa.get(id_legado) or Vendedor.objects.filter(codigo=codigo).first()
        if existente is None:
            try:
                with transaction.atomic():
                    vendedor = Vendedor.objects.create(
                        codigo=codigo,
                        nome=nome,
                        email=email,
                        legado_id=id_legado,
                    )
            except IntegrityError:
                _rejeitar(resultado, "conflito de unicidade ao criar vendedor", item)
                continue
            resultado["criados"] += 1
            mapa[id_legado] = vendedor
            continue

        if existente.legado_id is not None and existente.legado_id != id_legado:
            _rejeitar(resultado, "codigo já vinculado a outro idvendedor", item)
            continue
        if existente.codigo != codigo and Vendedor.objects.filter(codigo=codigo).exists():
            _rejeitar(resultado, "codigo já pertence a outro vendedor", item)
            continue

        alterou = False
        for campo, novo in (("codigo", codigo), ("nome", nome), ("email", email)):
            if getattr(existente, campo) != novo:
                setattr(existente, campo, novo)
                alterou = True
        if existente.legado_id is None:
            existente.legado_id = id_legado
            alterou = True
        if alterou:
            try:
                with transaction.atomic():
                    existente.save()
            except IntegrityError:
                _rejeitar(resultado, "conflito de unicidade ao atualizar vendedor", item)
                continue
            resultado["atualizados"] += 1
        else:
            resultado["inalterados"] += 1
        mapa[id_legado] = existente

    return mapa


def _importar_filiais(itens: list[dict], resultado: dict) -> dict[int, Filial]:
    mapa: dict[int, Filial] = {
        f.legado_id: f for f in Filial.objects.exclude(legado_id__isnull=True)
    }
    vistos_codigo: set[int] = set()
    for item in itens:
        resultado["lidos"] += 1
        id_legado = _para_int(item.get("idfilial") or item.get("filial_id"))
        codigo = _para_int(item.get("codigo"))
        nome = _normalizar_nome(item.get("nome"))
        if id_legado is None or codigo is None or not nome:
            _rejeitar(resultado, "idfilial, codigo ou nome ausente/inválido", item)
            continue
        if codigo in vistos_codigo:
            _rejeitar(resultado, "codigo duplicado na origem", item)
            continue
        vistos_codigo.add(codigo)

        existente = mapa.get(id_legado) or Filial.objects.filter(codigo=codigo).first()
        if existente is None:
            try:
                with transaction.atomic():
                    filial = Filial.objects.create(codigo=codigo, nome=nome, legado_id=id_legado)
            except IntegrityError:
                _rejeitar(resultado, "conflito de unicidade ao criar filial", item)
                continue
            resultado["criados"] += 1
            mapa[id_legado] = filial
            continue

        if existente.legado_id is not None and existente.legado_id != id_legado:
            _rejeitar(resultado, "codigo já vinculado a outro idfilial", item)
            continue
        alterou = False
        if existente.codigo != codigo:
            existente.codigo = codigo
            alterou = True
        if existente.nome != nome:
            existente.nome = nome
            alterou = True
        if existente.legado_id is None:
            existente.legado_id = id_legado
            alterou = True
        if alterou:
            try:
                with transaction.atomic():
                    existente.save()
            except IntegrityError:
                _rejeitar(resultado, "conflito de unicidade ao atualizar filial", item)
                continue
            resultado["atualizados"] += 1
        else:
            resultado["inalterados"] += 1
        mapa[id_legado] = existente
    return mapa


def _importar_vendas(
    itens: list[dict],
    modelo,
    campo_fk: str,
    mapa_entidades: dict[int, Any],
    chaves_id_entidade: tuple[str, ...],
    chave_id_venda: str,
    resultado: dict,
) -> dict[tuple[int, date], Decimal]:
    """Importa vendas diárias consolidadas por (entidade, data). Retorna totais aceitos."""
    grupos: dict[tuple[int, date], dict[str, Any]] = {}
    ids_venda = {chave_id_venda, "id"}
    codigo_attr = "codigo"

    for item in itens:
        resultado["lidos"] += 1
        entidade_legado = None
        for chave in chaves_id_entidade:
            if chave in item:
                entidade_legado = _para_int(item.get(chave))
                break
        entidade = mapa_entidades.get(entidade_legado) if entidade_legado is not None else None
        if entidade is None:
            _rejeitar(resultado, "órfão: entidade de origem inexistente", item)
            continue

        data = _normalizar_data(item.get("data"))
        if data is None:
            _rejeitar(resultado, "data ausente ou inválida", item)
            continue

        divergencias: list[dict] = []
        valor = _converter_valor(item.get("valor"), divergencias)
        if valor is None:
            _rejeitar(resultado, "valor ausente ou inválido", item)
            continue
        if valor < 0:
            _rejeitar(resultado, "valor negativo não suportado", item)
            continue
        if divergencias:
            for divergencia in divergencias:
                divergencia.update(
                    {
                        "entidade": getattr(entidade, codigo_attr),
                        "data": data.isoformat(),
                    }
                )
                resultado["divergencias_valor"].append(divergencia)

        id_legado = None
        for chave in ids_venda:
            if chave in item:
                id_legado = _para_int(item.get(chave))
                if id_legado is not None:
                    break

        chave = (entidade.pk, data)
        if chave not in grupos:
            grupos[chave] = {
                "entidade": entidade,
                "data": data,
                "valor": valor,
                "ids_legado": [id_legado] if id_legado is not None else [],
                "registros": 1,
            }
        else:
            grupo = grupos[chave]
            grupo["valor"] = (grupo["valor"] + valor).quantize(CENTAVO)
            if id_legado is not None:
                grupo["ids_legado"].append(id_legado)
            grupo["registros"] += 1
            resultado["consolidados"] += 1

    totais: dict[tuple[int, date], Decimal] = {}
    for (_, data), grupo in grupos.items():
        entidade = grupo["entidade"]
        valor = grupo["valor"].quantize(CENTAVO)
        totais[(entidade.codigo, data)] = valor
        filtro = {campo_fk: entidade, "data": data}
        existente = modelo.objects.filter(**filtro).first()
        legado_id = grupo["ids_legado"][0] if grupo["ids_legado"] else None

        if existente is None:
            legado_livre = None
            if legado_id is not None:
                ocupado = modelo.objects.filter(legado_id=legado_id).exists()
                if not ocupado:
                    legado_livre = legado_id
            try:
                with transaction.atomic():
                    modelo.objects.create(**filtro, valor=valor, legado_id=legado_livre)
            except IntegrityError:
                _rejeitar(
                    resultado,
                    "conflito de unicidade ao criar venda",
                    {"entidade": entidade.codigo, "data": data.isoformat()},
                )
                totais.pop((entidade.codigo, data), None)
                continue
            resultado["criados"] += 1
            continue

        alterou = False
        if existente.valor != valor:
            existente.valor = valor
            alterou = True
        if existente.legado_id is None and legado_id is not None:
            ocupado = modelo.objects.filter(legado_id=legado_id).exclude(pk=existente.pk).exists()
            if not ocupado:
                existente.legado_id = legado_id
                alterou = True
        if alterou:
            try:
                with transaction.atomic():
                    existente.save()
            except IntegrityError:
                _rejeitar(
                    resultado,
                    "conflito de unicidade ao atualizar venda",
                    {"entidade": entidade.codigo, "data": data.isoformat()},
                )
                totais.pop((entidade.codigo, data), None)
                continue
            resultado["atualizados"] += 1
        else:
            resultado["inalterados"] += 1

    return totais


def _reconciliar(
    modelo,
    campo_codigo: str,
    totais_origem: dict[tuple[int, date], Decimal],
) -> dict:
    """Compara contagem e somas por entidade/mês entre origem aceita e alvo."""
    if not totais_origem:
        return {
            "ok": True,
            "divergencias": [],
            "origem": {"registros": 0, "total": "0.00"},
            "alvo": {"registros": 0, "total": "0.00"},
        }

    codigos = sorted({codigo for codigo, _ in totais_origem})
    datas = [data for _, data in totais_origem]
    data_min, data_max = min(datas), max(datas)

    origem_total = sum(totais_origem.values(), Decimal("0.00")).quantize(CENTAVO)
    origem_registros = len(totais_origem)

    filtros = {
        f"{campo_codigo}__in": codigos,
        "data__range": (data_min, data_max),
    }
    alvo_qs = modelo.objects.filter(**filtros)
    alvo_total = (alvo_qs.aggregate(total=Sum("valor"))["total"] or Decimal("0.00")).quantize(
        CENTAVO
    )
    alvo_registros = alvo_qs.count()

    divergencias: list[dict] = []
    if origem_registros != alvo_registros:
        divergencias.append(
            {
                "tipo": "contagem",
                "origem": origem_registros,
                "alvo": alvo_registros,
                "diferenca": alvo_registros - origem_registros,
            }
        )
    if abs(origem_total - alvo_total) > TOLERANCIA_RECONCILIACAO:
        divergencias.append(
            {
                "tipo": "total",
                "origem": str(origem_total),
                "alvo": str(alvo_total),
                "diferenca": str(alvo_total - origem_total),
            }
        )

    origem_por_codigo: dict[int, Decimal] = {}
    origem_por_mes: dict[tuple[int, str], Decimal] = {}
    for (codigo, data), valor in totais_origem.items():
        origem_por_codigo[codigo] = origem_por_codigo.get(codigo, Decimal("0.00")) + valor
        mes = data.strftime("%Y-%m")
        origem_por_mes[(codigo, mes)] = origem_por_mes.get((codigo, mes), Decimal("0.00")) + valor

    for codigo, valor_origem in sorted(origem_por_codigo.items()):
        valor_alvo = (
            alvo_qs.filter(**{campo_codigo: codigo}).aggregate(total=Sum("valor"))["total"]
            or Decimal("0.00")
        ).quantize(CENTAVO)
        if abs(valor_origem.quantize(CENTAVO) - valor_alvo) > TOLERANCIA_RECONCILIACAO:
            divergencias.append(
                {
                    "tipo": "total_por_entidade",
                    "codigo": codigo,
                    "origem": str(valor_origem.quantize(CENTAVO)),
                    "alvo": str(valor_alvo),
                }
            )

    linhas_mes = (
        alvo_qs.annotate(mes=TruncMonth("data", output_field=DateField()))
        .values(f"{campo_codigo}", "mes")
        .annotate(total=Sum("valor"))
    )
    alvo_por_mes: dict[tuple[int, str], Decimal] = {}
    for linha in linhas_mes:
        codigo = linha[campo_codigo]
        mes = linha["mes"]
        chave_mes = mes.strftime("%Y-%m") if hasattr(mes, "strftime") else str(mes)[:7]
        alvo_por_mes[(codigo, chave_mes)] = Decimal(linha["total"] or 0).quantize(CENTAVO)

    for (codigo, mes), valor_origem in sorted(origem_por_mes.items()):
        valor_alvo = alvo_por_mes.get((codigo, mes), Decimal("0.00"))
        if abs(valor_origem.quantize(CENTAVO) - valor_alvo) > TOLERANCIA_RECONCILIACAO:
            divergencias.append(
                {
                    "tipo": "total_por_mes",
                    "codigo": codigo,
                    "mes": mes,
                    "origem": str(valor_origem.quantize(CENTAVO)),
                    "alvo": str(valor_alvo),
                }
            )

    return {
        "ok": not divergencias,
        "divergencias": divergencias,
        "origem": {"registros": origem_registros, "total": str(origem_total)},
        "alvo": {"registros": alvo_registros, "total": str(alvo_total)},
    }


def importar_dados(dados: dict, dry_run: bool = False) -> dict:
    """Executa a importação (ou simulação) e devolve o relatório completo."""
    vendedores_origem = dados.get("vendedores") or []
    vendas_origem = dados.get("vendas") or dados.get("venda_por_dia_por_vendedor") or []
    filiais_origem = dados.get("filiais") or []
    vendas_filial_origem = dados.get("vendas_filial") or dados.get("venda_por_dia_por_filial") or []

    resultado = {
        "dry_run": dry_run,
        "vendedores": _novo_resultado_entidade(),
        "filiais": _novo_resultado_entidade(),
        "vendas_vendedor": _novo_resultado_vendas(),
        "vendas_filial": _novo_resultado_vendas(),
        "avisos": [],
        "reconciliacao": {},
    }

    with transaction.atomic():
        mapa_vendedores = _importar_vendedores(vendedores_origem, resultado["vendedores"])
        resultado["avisos"].extend(resultado["vendedores"].pop("avisos", []))

        mapa_filiais: dict[int, Filial] = {
            f.legado_id: f for f in Filial.objects.exclude(legado_id__isnull=True)
        }
        if filiais_origem:
            mapa_filiais = _importar_filiais(filiais_origem, resultado["filiais"])
        resultado["avisos"].extend(resultado["filiais"].pop("avisos", []))
        # Vendas por filial precisam do mapa completo (inclui filiais pré-existentes).
        if not filiais_origem:
            mapa_filiais = {f.legado_id: f for f in Filial.objects.exclude(legado_id__isnull=True)}

        totais_vendas = _importar_vendas(
            vendas_origem,
            VendaDiariaVendedor,
            "vendedor",
            mapa_vendedores,
            ("vendedor_idvendedor", "vendedor_id"),
            "idvenda_por_dia_por_vendedor",
            resultado["vendas_vendedor"],
        )
        resultado["avisos"].extend(resultado["vendas_vendedor"].pop("avisos", []))

        totais_filial = _importar_vendas(
            vendas_filial_origem,
            VendaDiariaFilial,
            "filial",
            mapa_filiais,
            ("filial_idfilial", "filial_id"),
            "idvenda_por_dia_por_filial",
            resultado["vendas_filial"],
        )
        resultado["avisos"].extend(resultado["vendas_filial"].pop("avisos", []))

        resultado["reconciliacao"] = {
            "vendas_vendedor": _reconciliar(VendaDiariaVendedor, "vendedor__codigo", totais_vendas),
            "vendas_filial": _reconciliar(VendaDiariaFilial, "filial__codigo", totais_filial),
        }
        resultado["ok"] = all(bloco["ok"] for bloco in resultado["reconciliacao"].values()) and all(
            resultado[chave]["rejeitados"] == 0
            for chave in ("vendedores", "filiais", "vendas_vendedor", "vendas_filial")
        )

        if dry_run:
            transaction.set_rollback(True)

    logger.info(
        "importação do legado concluída",
        extra={
            "event": "etl_legado",
            "dry_run": dry_run,
            "reconciliacao_ok": resultado["reconciliacao"]["vendas_vendedor"]["ok"],
        },
    )
    return resultado
