"""Comando de ETL idempotente do legado Frinex para o WS-BI."""

from __future__ import annotations

import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from vendas.etl import (
    FonteLegadoInvalida,
    FonteLegadoNaoConfigurada,
    carregar_dados_legado,
    importar_dados,
)


class Command(BaseCommand):
    help = (
        "Importa vendedores, filiais e vendas diárias do legado Frinex de forma "
        "idempotente, com validação, consolidação de duplicatas e reconciliação."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Valida e calcula a reconciliação sem persistir alterações.",
        )
        parser.add_argument(
            "--fonte-arquivo",
            type=str,
            default=None,
            help="Caminho de um JSON exportado do legado (dispensa conexão ao banco).",
        )
        parser.add_argument(
            "--saida-relatorio",
            type=str,
            default=None,
            help="Grava o relatório de execução em JSON no caminho informado.",
        )
        parser.add_argument(
            "--json",
            action="store_true",
            help="Imprime somente o relatório JSON no stdout.",
        )

    def handle(self, *args, **options):
        try:
            dados = carregar_dados_legado(options.get("fonte_arquivo"))
        except (FonteLegadoNaoConfigurada, FonteLegadoInvalida) as exc:
            raise CommandError(str(exc)) from exc

        dry_run = options["dry_run"]
        resultado = importar_dados(dados, dry_run=dry_run)

        if options.get("saida_relatorio"):
            caminho = Path(options["saida_relatorio"])
            caminho.parent.mkdir(parents=True, exist_ok=True)
            caminho.write_text(
                json.dumps(resultado, ensure_ascii=False, indent=2), encoding="utf-8"
            )

        if options.get("json"):
            self.stdout.write(json.dumps(resultado, ensure_ascii=False))
            if not resultado["ok"]:
                raise CommandError(
                    "Importação concluída com rejeições ou divergências de reconciliação."
                )
            return

        modo = "SIMULAÇÃO (dry-run)" if dry_run else "EXECUÇÃO"
        self.stdout.write(self.style.MIGRATE_HEADING(f"Importação do legado — {modo}"))
        for secao in ("vendedores", "filiais", "vendas_vendedor", "vendas_filial"):
            bloco = resultado[secao]
            self.stdout.write(
                f"{secao}: lidos={bloco['lidos']} criados={bloco['criados']} "
                f"atualizados={bloco['atualizados']} inalterados={bloco['inalterados']} "
                f"rejeitados={bloco['rejeitados']}"
            )
        rec_v = resultado["reconciliacao"]["vendas_vendedor"]
        self.stdout.write(
            f"reconciliação vendas por vendedor: ok={rec_v['ok']} "
            f"origem={rec_v['origem']} alvo={rec_v['alvo']}"
        )
        rec_f = resultado["reconciliacao"]["vendas_filial"]
        self.stdout.write(
            f"reconciliação vendas por filial: ok={rec_f['ok']} "
            f"origem={rec_f['origem']} alvo={rec_f['alvo']}"
        )
        if not resultado["ok"]:
            raise CommandError(
                "Importação concluída com rejeições ou divergências; consulte o relatório."
            )
