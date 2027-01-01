# WS-BI

Painel de Business Intelligence de vendas do ecossistema **Frinex**: dashboard do dia (vendas por vendedor e por filial), relatório de vendas por vendedor por período (dia/mês), metas de vendas por vendedor/período, alertas de vencimento de produtos (30 dias), atalhos institucionais configuráveis e ETL idempotente do legado `frinexbi`.

Esta é a reconstrução greenfield do projeto (Django 5.2 LTS + PostgreSQL), executada a partir dos documentos em [`docs/`](docs/):

- [`docs/00-diagnostico.md`](docs/00-diagnostico.md) — diagnóstico do legado
- [`docs/01-plano-de-melhoria.md`](docs/01-plano-de-melhoria.md) — arquitetura, modelo, fases e critérios
- [`docs/02-backlog-priorizado.md`](docs/02-backlog-priorizado.md) — backlog com status atualizado
- [`docs/03-arquitetura-alvo.svg`](docs/03-arquitetura-alvo.svg) — diagrama da arquitetura alvo
- [`docs/04-relatorio-execucao.md`](docs/04-relatorio-execucao.md) — relatório de execução da reconstrução
- [`docs/runbook-operacao.md`](docs/runbook-operacao.md) — deploy, rollback, backup/restore e rotação de segredo
- [`docs/descoberta-fontes.md`](docs/descoberta-fontes.md) — pontos que dependem de acesso à infraestrutura real

> **Importante:** o código legado foi preservado em [`legacy/`](legacy/) apenas como referência histórica/paridade e **não deve ser executado nem implantado** (contém configuração e credenciais antigas comprometidas). Os arquivos originais de `docs/` foram mantidos; em especial `docs/dados.txt` ainda contém uma credencial legada e deve ser tratado na pendência de rotação/limpeza do histórico (ver relatório de execução). Nunca copie valores de `legacy/` ou `docs/dados.txt` para o serviço novo.

## Stack

| Camada | Tecnologia |
|---|---|
| Linguagem | Python 3.13/3.14 (`.python-version` = 3.14) |
| Framework | Django 5.2 LTS |
| Banco | PostgreSQL 16/17/18 em produção via `DATABASE_URL` (psycopg 3); SQLite para desenvolvimento/testes locais |
| Servidor WSGI | Gunicorn + WhiteNoise |
| Frontend | Templates Django + Bootstrap 5.3 + HTMX 2 + Apache ECharts 5 **vendorizados localmente** (sem CDN obrigatório) |
| Configuração | 12-factor por variáveis de ambiente (`.env.example` com placeholders) |
| Qualidade | `ruff` (lint + format), `pytest`, `pytest-django`, `pytest-cov` |
| Observabilidade | Logs JSON em stdout com `request-id`, Sentry opcional com scrubbing, `/healthz` e `/readyz` |
| Entrega | Dockerfile multi-stage, docker-compose (web + PostgreSQL), GitHub Actions e Dependabot |

## Estrutura

```
WS-BI/
├── core/                 settings por ambiente, urls, healthz/readyz, logging JSON, middleware, admin restrito
├── accounts/             login/logout com rate limit, decorators de RBAC, migração de grupos e permissões
├── vendas/               models (Vendedor, Filial, VendaDiariaVendedor, VendaDiariaFilial, MetaVenda, ProdutoVencimento),
│   │                     serviços de agregação/metas/alertas, forms, views, urls e ETL
│   └── management/commands/importar_legado.py
├── relatorios/           dashboard SSR, relatório por vendedor, API JSON v1 e validação de formulário
├── integracoes/          cliente HTTP de último pedido (timeout/retry/fallback) e atalhos configuráveis
├── templates/            templates pt-BR (base, login, dashboard, relatórios, vendas/metas e alertas, atalhos, erros)
├── static/               CSS/JS próprios + assets vendorizados (Bootstrap, HTMX, ECharts) + ícones
├── legacy/               código original preservado apenas como referência (não executar)
├── docs/                 diagnóstico, plano, backlog, arquitetura, relatórios e runbook
├── .github/              workflow de CI e Dependabot
├── Dockerfile / docker-compose.yml / entrypoint.sh
├── pyproject.toml / uv.lock
└── .env.example / .gitignore
```

## Requisitos

- Python 3.13 ou 3.14
- [`uv`](https://docs.astral.sh/uv/)
- Opcional: Docker + Docker Compose para o ambiente com PostgreSQL
- Opcional: PostgreSQL 16/17/18 para produção/homologação

## Configuração local

```bash
uv sync --all-groups
cp .env.example .env
# Gere uma chave secreta para o seu .env local:
python -c "from django.core.management.utils import get_random_secret_key as k; print(k())"
# Edite .env e ajuste DJANGO_SECRET_KEY (e demais variáveis necessárias)
uv run python manage.py migrate
uv run python manage.py createsuperuser
uv run python manage.py runserver
```

Acesse `http://localhost:8000/`. Todos os comandos também podem ser executados com `.venv/bin/python` / `.venv/bin/pytest` após `uv sync`.

### Usuários, grupos e RBAC

- A migração `accounts.0001_grupos_iniciais` cria os grupos `leitor`, `gestor` e `admin`; o sinal `post_migrate` atribui as permissões de leitura (leitor/gestor) e todas as permissões de `vendas` (admin), incluindo os modelos de metas e produtos com validade.
- O `/admin/` é restrito a superusuários ou usuários com `is_staff=True` **e** membros do grupo `admin`. Um usuário autenticado sem esse perfil recebe `403`.
- Para criar um usuário de negócio: crie o usuário no Django Admin (`/admin/`) e adicione-o ao grupo `leitor` ou `gestor`. Usuários sem nenhum desses grupos recebem `403` nas rotas de negócio e nas APIs.
- **Metas e alertas:** `leitor` visualiza progresso de metas, alertas e lista de produtos; `gestor` e `admin` podem cadastrar/editar/excluir metas e produtos (telas próprias ou `/admin/` para superusuário/staff do grupo `admin`); superusuário acessa tudo.
- Login em `/login/`, logout via POST em `/logout/`. Há rate limit de login por IP+usuário (configurável; cache local por processo — em múltiplas réplicas use cache compartilhado como Redis).
- Rotas públicas: `/login/`, `/healthz` e `/readyz` (operacionais). Todo o restante exige autenticação; as APIs respondem `401`/`403` em JSON.

## Variáveis de ambiente

Todas as configurações vêm do ambiente (ou de um `.env` local não versionado). Consulte [`.env.example`](.env.example). Principais:

| Variável | Padrão | Descrição |
|---|---|---|
| `DJANGO_ENV` | `development` | `production` ativa defaults seguros de produção e exige `DJANGO_SECRET_KEY` e `DATABASE_URL` PostgreSQL |
| `DJANGO_DEBUG` | `false` | Nunca use `true` em produção |
| `DJANGO_SECRET_KEY` | — (obrigatória em produção) | Em desenvolvimento/teste sem valor é gerada chave efêmera |
| `DJANGO_ALLOWED_HOSTS` | `localhost,127.0.0.1,[::1]` | Lista separada por vírgula |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | vazio | Origens confiáveis adicionais (ex.: `https://wsbi.exemplo.com`) |
| `DATABASE_URL` | `sqlite:///db.sqlite3` | Em produção obrigatória e deve ser PostgreSQL (`postgres://...`) |
| `DJANGO_LOG_LEVEL` | `INFO` | Nível dos logs JSON |
| `SENTRY_DSN` | vazio | Sentry opcional (com scrubbing e sem PII) |
| `WSBI_ULTIMO_PEDIDO_URL` | vazio | URL do serviço externo de último pedido; vazio deixa o card “indisponível” |
| `WSBI_ULTIMO_PEDIDO_TIMEOUT` / `_RETRIES` / `_BACKOFF` | `2.0` / `1` / `0.2` | Controle do cliente HTTP |
| `WSBI_ULTIMO_PEDIDO_TOKEN` | vazio | Bearer token opcional enviado ao serviço externo |
| `WSBI_ATALHO_POLIBRAS_URL` / `WSBI_ATALHO_SITEF_URL` | vazio | URLs dos atalhos institucionais; vazio oculta o link |
| `WSBI_DASHBOARD_POLLING_SECONDS` | `300` | Intervalo de atualização do dashboard; `0` desativa o polling |
| `WSBI_RELATORIO_MAX_DIAS` | `366` | Período máximo permitido no relatório |
| `WSBI_FILIAL_FONTE_CONFIGURADA` | `false` | Só ative quando houver fonte real de vendas por filial carregada |
| `WSBI_LEGADO_DATABASE_URL` | vazio | DSN **somente leitura** do PostgreSQL legado `frinexbi` para o ETL |
| `WSBI_LEGADO_TIMEOUT` | `10` | Timeout de conexão com o legado |
| `WSBI_LOGIN_MAX_TENTATIVAS` / `_JANELA_SEGUNDOS` / `_BLOQUEIO_SEGUNDOS` | `5` / `300` / `300` | Rate limit do login |

Em produção (`DJANGO_ENV=production`) os defaults de segurança são ativados: `SECURE_SSL_REDIRECT`, cookies `Secure`, HSTS com subdomínios/preload, `SECURE_PROXY_SSL_HEADER` (confiando em `X-Forwarded-Proto` do proxy) e storage de estáticos com manifest/compressão do WhiteNoise.

## Banco de dados e ETL do legado

O modelo alvo vive no app `vendas`:

- `Vendedor`: `codigo` único, `nome`, `email` (`EmailField`), `ativo`, `legado_id` único opcional e timestamps.
- `Filial`: mesma estrutura análoga.
- `VendaDiariaVendedor`: FK real (`PROTECT`) para `Vendedor`, `data` (`DateField`, fuso `America/Sao_Paulo`), `valor` `Decimal(14,2)`, `legado_id`, unicidade `(vendedor, data)`, índice em `data` e check `valor >= 0`.
- `VendaDiariaFilial`: análoga com FK para `Filial`.

### Comando `importar_legado`

```bash
# Simulação sem gravar (recomendado antes da primeira carga)
uv run python manage.py importar_legado --dry-run --fonte-arquivo /caminho/export.json

# Carga real a partir de arquivo JSON de exportação
uv run python manage.py importar_legado --fonte-arquivo /caminho/export.json --saida-relatorio /tmp/importacao.json

# Carga real direto do PostgreSQL legado (configure WSBI_LEGADO_DATABASE_URL com usuário SELECT-only)
uv run python manage.py importar_legado --dry-run

# Saída somente JSON (para automação); retorna código de saída != 0 se houver rejeição/divergência
uv run python manage.py importar_legado --fonte-arquivo export.json --json
```

Formato esperado do JSON (também serve de fixture sintética para testes):

```json
{
  "vendedores": [{"idvendedor": 1, "codigo": 101, "nome": "Ana", "email": "ana@exemplo.com"}],
  "vendas": [
    {"idvenda_por_dia_por_vendedor": 1, "vendedor_idvendedor": 1, "valor": 100.5, "data": "2026-01-05"}
  ],
  "filiais": [{"idfilial": 1, "codigo": 10, "nome": "Matriz"}],
  "vendas_filial": [
    {"idvenda_por_dia_por_filial": 1, "filial_idfilial": 1, "valor": 50.0, "data": "2026-01-05"}
  ]
}
```

O ETL:
- lê a origem em modo somente leitura (PostgreSQL legado com `WSBI_LEGADO_DATABASE_URL` ou arquivo JSON via `--fonte-arquivo`);
- normaliza nomes/e-mails (e-mail inválido é descartado com aviso), converte valores para `Decimal(14,2)` com `ROUND_HALF_UP` e datas para o fuso local `America/Sao_Paulo`;
- resolve a FK pelo `idvendedor`/`idfilial`, rejeita órfãos, negativos, datas/valores inválidos e códigos duplicados, registrando o motivo;
- consolida duplicatas de origem pela chave de grão `(vendedor|filial, data)` somando os valores e informando quantas foram consolidadas;
- é idempotente: reexecuções atualizam registros alterados e não duplicam linhas;
- reconcilia contagem e soma por entidade, total e por mês contra o alvo, com tolerância de `R$ 0,01`, e grava o relatório em JSON com `--saida-relatorio`;
- `--dry-run` executa tudo dentro de transação e faz rollback ao final.

> O ETL real contra o `frinexbi` e a validação do grão/chave (`codigo` × `idvendedor`) ainda dependem de acesso ao banco legado com usuário somente leitura (ver `docs/descoberta-fontes.md`). O comando foi validado com fixtures sintéticas e mock da conexão.

## Metas de vendas e alertas de vencimento

- **Metas (`/metas`):** cadastro por vendedor e período fechado (`data_inicial`/`data_final`, inclusivas) com `valor_meta` em `Decimal(14,2)` > 0. O progresso calcula, no servidor, o realizado somando `VendaDiariaVendedor` do vendedor no período, exibindo realizado, meta, `% atingido` e situação (`Meta atingida`, `Em andamento` ou `Sem vendas no período`). CRUD em `/metas/nova`, `/metas/<id>/editar` e `/metas/<id>/excluir` (restrito a `gestor`/`admin`).
- **Alertas (`/alertas-vencimento`):** lista itens já vencidos, que vencem hoje e os que vencem em até 30 dias, com classificação (`Vencido há X dias`, `Vence hoje`, `Vence em X dias`); itens com mais de 30 dias aparecem como `OK` na lista completa `/produtos-vencimento`. CRUD em `/produtos-vencimento/novo`, `/produtos-vencimento/<id>/editar` e `/produtos-vencimento/<id>/excluir` (restrito a `gestor`/`admin`).
- **Premissas (WSBI-17):** como não há catálogo de produtos com validade nem metas no legado/`frinexbi`, o catálogo é local e preenchido manualmente (modelo `ProdutoVencimento`: nome, lote opcional, filial opcional, quantidade >= 1, data de validade), sem importação automática de ERP. A janela de alerta usa 30 dias a partir da data de negócio (`America/Sao_Paulo`). As metas são por vendedor e período; o percentual arredonda em 1 casa half-up e pode passar de 100%.
- O dashboard (`/`) e o menu principal têm links funcionais para Metas e Alertas, com contagens reais; a rota antiga `/alertas` permanece removida (404).

## Rodando os testes e verificações

```bash
uv run pytest --cov --cov-report=term          # suíte completa (SQLite em memória)
uv run ruff check .
uv run ruff format --check .
uv run python manage.py check
uv run python manage.py makemigrations --check --dry-run

# Simulação de produção (sem conectar ao banco):
DJANGO_ENV=production \
DJANGO_SECRET_KEY='chave-forte-com-mais-de-50-caracteres-para-validacao-local-1234567890!@' \
DATABASE_URL='postgres://wsbi:senha@db:5432/wsbi' \
DJANGO_ALLOWED_HOSTS='wsbi.exemplo.com' \
uv run python manage.py check --deploy
```

Cobertura atual: **92%** (189 testes) — inclui modelos/constraints, auth/RBAC/rate limit, API v1, dashboard/relatório SSR, metas de vendas (progresso/CRUD/RBAC), alertas de vencimento (classificação 30 dias/CRUD/RBAC), ETL/idempotência/reconciliação, cliente de último pedido com mock, atalhos, headers/logs e higiene de URLs.

## Docker e Docker Compose

```bash
cp .env.example .env
# Edite .env: defina DJANGO_SECRET_KEY forte, POSTGRES_PASSWORD forte e,
# se quiser usar o compose com banco local, mantenha DATABASE_URL (o compose
# sobrescreve com o serviço `db`).
docker compose up --build -d
docker compose ps
curl -fsS http://localhost:8000/healthz
docker compose exec web python manage.py createsuperuser
```

O `docker-compose.yml` sobe `web` (Gunicorn + entrypoint que executa `migrate` e `collectstatic`) e `db` (PostgreSQL 17) com healthchecks. O Compose define `DJANGO_ENV=production` e `DATABASE_URL` apontando para `db`; requer `DJANGO_SECRET_KEY` e `POSTGRES_PASSWORD` no `.env` (sem segredos no repositório).

Notas de produção (ver [`docs/runbook-operacao.md`](docs/runbook-operacao.md)):
- Em produção real, coloque Nginx/TLS à frente do Gunicorn, use secret manager para `DJANGO_SECRET_KEY`/`DATABASE_URL`, configure backup automático do PostgreSQL com teste de restore e monitore `/healthz`/`/readyz`.
- O rate limit de login usa cache local; para múltiplas réplicas aponte `CACHES` para Redis/Memcached.
- O `Dockerfile` foi construído para executar sem privilégios (`USER app`) e com dependências travadas via `uv.lock`.

## O que ficou fora desta entrega / depende de infraestrutura

- **Rotação das credenciais legadas e limpeza do histórico Git** (item WSBI-01): exige ação do dono do repositório/banco; `docs/dados.txt` e `legacy/` foram preservados conforme instrução e contêm evidências antigas. Não há segredo novo no código.
- **Descoberta no `frinexbi` real e contrato real da API de último pedido** (WSBI-03): sem acesso à rede/banco legados neste ambiente; decisões e suposições estão em `docs/descoberta-fontes.md`.
- **Integração automática de catálogo de produtos/validade e metas com ERP/legado** (WSBI-17/P2): os módulos de metas e alertas foram implementados com catálogo local e premissas documentadas; importação automática e validação de escopo com o negócio ficam para quando houver fonte oficial. Ferramentas e opções 2–6 de relatório permanecem removidas da UI.
- **Backup automático, restore testado, Nginx/TLS, pipeline de publicação em registry e cutover/descomissionamento** (WSBI-20/22): procedimentos documentados no runbook; execução depende da infraestrutura de homologação/produção.
- **Testes E2E em navegador (Playwright)**: não executados neste ambiente sem browser; os fluxos de login, dashboard, relatório e atalhos estão cobertos por testes de integração Django (cliente HTTP + templates + JS estático verificado). Recomenda-se adicionar Playwright no CI de homologação.

## Legado

O código original está em `legacy/` (movido sem alteração de histórico Git, apenas organização do working tree; artefatos `__pycache__`/`.pyc` foram removidos). `docs/` mantém os documentos originais de diagnóstico, plano e backlog (com status atualizado) e os artefatos legados de modelagem. Consulte `docs/04-relatorio-execucao.md` para o mapa completo do que foi entregue.

## Licença

MIT — ver [`LICENSE`](LICENSE).
