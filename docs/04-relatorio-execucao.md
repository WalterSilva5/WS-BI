# 04 — Relatório de execução da reconstrução do WS-BI

- **Data:** 2027-01-01
- **Repositório:** `/home/wsi/repositorios/github/WS-BI`
- **Base:** `docs/00-diagnostico.md`, `docs/01-plano-de-melhoria.md`, `docs/02-backlog-priorizado.md`
- **Resultado:** reconstrução greenfield executada de ponta a ponta no working tree (sem `git commit`/`push`), com MVP (fases F0–F3 + itens de produção/entrega) implementado e validado localmente em SQLite e PostgreSQL. Pendências restantes são operacionais/ambientais e itens P2 com decisão de produto.

---

## 1. Resumo executivo

| Dimensão | Resultado |
|---|---|
| Stack | Python 3.14.10, Django 5.2.20 LTS, PostgreSQL (psycopg 3), Gunicorn, WhiteNoise, Bootstrap 5.3 + HTMX 2 + ECharts 5 locais, `uv` (`pyproject.toml` + `uv.lock`) |
| Testes | **125 testes** verdes em SQLite em memória e **125** verdes em PostgreSQL 18.7 local (migrações do zero); após a continuidade WSBI-17: **189 testes** verdes em SQLite (seção 10) |
| Cobertura | **91%** nos módulos novos (`accounts`, `vendas`, `relatorios`, `integracoes`, `core`); gate de 80% no CI; após a continuidade WSBI-17: **92%** |
| Qualidade | `ruff check .` limpo; `ruff format --check .` limpo (68 arquivos); `manage.py check` limpo; `manage.py check --deploy` limpo com `DJANGO_ENV=production`; `makemigrations --check --dry-run` sem alterações |
| Containers | `docker build` OK; `docker compose up` com PostgreSQL 17 OK: `/healthz` 200, `/readyz` 200 (banco ok), estáticos com manifest servidos (CSS 200), grupos criados |
| Segurança | Nenhum segredo novo no código; configuração por ambiente; auth/RBAC; CSRF; cookies; CSP/headers; rate limit login; logs JSON sem PII; Sentry com scrubbing; auditoria de relatório sem PII |
| Auditoria de dependências | `pip-audit` sem vulnerabilidades conhecidas no export de produção |
| Backlog | Todos os itens P0/P1 implementados e validados localmente; WSBI-01 (rotação/histórico Git), WSBI-03 (acesso real ao `frinexbi`/API) e itens infra WSBI-20/21/22 ficam pendentes por dependerem de ambiente/decisão; P2: WSBI-17/18/19 concluídos (WSBI-17 com premissas de fonte local documentadas na seção 10) |

---

## 2. O que foi implementado por fase/item

### F0 — Contenção, descoberta e higiene

- **Legado preservado:** `app/`, `wsbi/`, `manage.py`, `mydatabase`, `requirements.txt`, `Pipfile*`, `iniciarServidor.{sh,bat}`, `README.MD`, `sistema.jpg`, `WSBI.ico` foram movidos com `mv` para `legacy/` (sem reescrita de histórico Git). Todos os `__pycache__`/`*.pyc` foram removidos do working tree.
- **`docs/` preservado:** nenhum documento original apagado (inclui `docs/dados.txt` e artefatos legados de modelagem, conforme instrução). Criados `docs/descoberta-fontes.md`, `docs/runbook-operacao.md` e este relatório; `docs/02-backlog-priorizado.md` atualizado com status.
- **Higiene:** `.gitignore` criado (`.venv`, `__pycache__`, `*.pyc`, `db.sqlite3`, `.env`, `staticfiles/`, caches, cobertura etc.).
- **Descoberta (WSBI-03):** `docs/descoberta-fontes.md` documenta schema inferido, questões abertas, roteiro SQL de validação com usuário somente leitura, suposições adotadas e matriz de paridade. **Pendente:** executar contra o `frinexbi` real e a API de último pedido (sem acesso neste ambiente).
- **Credenciais legadas (WSBI-01):** não há segredo novo em código/documento novo. A rotação das credenciais expostas e a limpeza do histórico Git dependem do dono do repositório/banco e **não foram executadas**; `docs/dados.txt` foi mantido conforme instrução e `legacy/` contém o código antigo apenas como referência (não executar/deployar).

### F1 — Fundação da plataforma

- **`core/`:** settings 100% por variáveis de ambiente (`.env` opcional para dev, `.env.example` com placeholders), `DEBUG=False` por padrão, `DJANGO_ENV=production` exige `DJANGO_SECRET_KEY` e `DATABASE_URL` PostgreSQL, `ALLOWED_HOSTS` restrito, `TIME_ZONE=America/Sao_Paulo`, `LANGUAGE_CODE=pt-br`, cache locmem, logging JSON, Sentry opcional com scrubbing, `/healthz`, `/readyz`, páginas 403/404/500 amigáveis, middleware de request-id/log e CSP/headers.
- **`accounts/`:** login/logout (logout apenas POST), rate limit de login por IP+usuário em cache, validação de senha, grupos `leitor`, `gestor` e `admin` criados por migração de dados e permissões atribuídas via `post_migrate`, decorators de RBAC para telas (302/403) e APIs (401/403 JSON), admin Django restrito (`WSBIAdminSite`: superusuário ou `is_staff` + grupo `admin`; autenticado sem permissão recebe 403).
- **Layout e frontend:** templates pt-BR em `templates/` (base responsiva e acessível com skip link, labels, foco visível, tabelas com caption), Bootstrap 5.3.3, HTMX 2.0.4 e ECharts 5.5.1 **vendorizados em `static/vendor/`** (sem CDN em runtime), CSS/JS próprios, ícones Polibras/Sitef copiados do legado para `static/img/`.
- **Operação:** `Dockerfile` multi-stage (Python 3.14-slim, `uv`, usuário `app` sem privilégios), `entrypoint.sh` (migrate + collectstatic + exec Gunicorn), `docker-compose.yml` (web + PostgreSQL 17 com healthchecks), `.dockerignore`.

### F2 — Dados, ETL e dashboards

- **Modelo (`vendas/models.py` + migração `0001_initial`):**
  - `Vendedor`: `codigo` inteiro único/obrigatório, `nome`, `email` (`EmailField`, blank/null), `ativo`, `legado_id` único opcional, timestamps.
  - `Filial`: estrutura análoga.
  - `VendaDiariaVendedor`: FK real `PROTECT` para `Vendedor`, `data` `DateField` indexada, `valor` `Decimal(14,2)`, `legado_id`, `UniqueConstraint(vendedor, data)`, `CheckConstraint(valor >= 0)`, índice em `data`, timestamps.
  - `VendaDiariaFilial`: análoga com FK para `Filial`.
  - Admin registra os quatro modelos com busca/filtros.
- **ETL (`vendas/etl.py` + comando `importar_legado`):** lê arquivo JSON (`--fonte-arquivo`) ou PostgreSQL legado em modo somente leitura via `WSBI_LEGADO_DATABASE_URL` (psycopg, `read_only`, `connect_timeout`); normaliza nome/e-mail (descarta e-mail inválido com aviso); converte datas para data local `America/Sao_Paulo`; converte dinheiro para `Decimal(14,2)` half-up; mapeia `idvendedor`/`idfilial` → FK; rejeita órfãos, negativos, datas/valores inválidos, códigos duplicados/conflitos; consolida duplicatas por `(entidade, data)` somando valores; faz upsert idempotente; reconcilia contagem e soma total/por entidade/por mês contra o alvo com tolerância `R$ 0,01`; `--dry-run` executa em transação com rollback; `--saida-relatorio` grava JSON; `--json` imprime apenas JSON e retorna erro se houver rejeição/divergência.
- **Serviços e APIs (`vendas/services.py`, `relatorios/api.py`):**
  - `GET /api/v1/vendas/dia-por-vendedor?data=YYYY-MM-DD` → `{data,total,itens:[{vendedor_codigo,vendedor_nome,valor}]}`, total calculado em `Decimal` e formatado com 2 casas.
  - `GET /api/v1/vendas/dia-por-filial?data=YYYY-MM-DD` → análogo, com `fonte_configurada` e `mensagem`; sem fonte configurada (`WSBI_FILIAL_FONTE_CONFIGURADA=false`) retorna estado explícito “Fonte de vendas por filial não configurada” em vez de constante.
  - `GET /api/v1/ultimo-pedido` → proxy autenticado do cliente backend com timeout, retry limitado, backoff, limite de bytes de resposta, normalização de formatos (`ISO`, `Z`, epoch, `hh:mm`, `dd/mm/aaaa HH:MM:SS`, objeto aninhado) e `503` JSON degradado quando não configurado/indisponível/inválido.
  - `GET /api/v1/relatorios/vendas-por-vendedor` → série JSON validada (`vendedor` = `codigo`, `data_inicial`, `data_final`, `agrupar=dia|mes`), usada por gráfico e testes.
  - Removidos endpoints/constantes falsas (`api_vendas_do_dia_por_vendedor`, `api_vendas_do_dia_por_filial`, dados `teste1/teste2`, CORS manual, links `relatorio_do_produto`).
- **Dashboard (`/`):** dados reais renderizados no servidor com totais em `Decimal` formatados pt-BR; `json_script` alimenta ECharts local; `static/js/dashboard.js` busca as APIs em rotas relativas, mostra estados de carregando/erro/vazio, usa um único `setTimeout` (polling configurável; `0` desativa; pausa com aba oculta) e botão “Atualizar agora”; card de último pedido degrada para “Último pedido indisponível” sem quebrar a página; seletor de data (`?data=YYYY-MM-DD`).
- **Plugins removidos:** `/alertas`, `/ferramentas`, opções 2–6 de relatório, botões de teste e links quebrados saíram da UI; rota antiga do relatório (`/relatorios/vendas_por_vendedor`) redireciona 301 para a nova (`/relatorios/vendas-por-vendedor`).

### F3 — Relatório de vendas por vendedor

- **Backend (`relatorios/forms.py`, `vendas/services.py`):** agregação via ORM (`TruncDay`/`TruncMonth` + `Sum`), filtrando por `vendedor__codigo` e `data__range`; nenhum SQL interpolado (SQL raw removido; conexão `psycopg2` por requisição eliminada). Validação server-side: vendedor ativo existente, datas ISO, `data_inicial <= data_final`, período máximo `WSBI_RELATORIO_MAX_DIAS` (padrão 366), agrupamento restrito a `dia|mes`, mensagens pt-BR claras.
- **UI/UX (`/relatorios/vendas-por-vendedor`):** formulário SSR com CSRF, gráfico de linha ECharts local e tabela acessível pt-BR com total, estados vazios, HTML sem IDs duplicados; sem hidden inputs serializados nem parsing frágil.
- **Desempenho:** `UniqueConstraint(vendedor, data)` (índice composto) + índice em `data`; consulta agregada única (teste com `django_assert_num_queries(1)` e volume de 400 dias); meta p95/`EXPLAIN` em PostgreSQL de homologação documentada como pendente de ambiente.
- **Testes:** validação, injeção SQL em todos os parâmetros, permissões/autenticação, paridade com somas diretas, CSRF, XSS escapado, auditoria sem PII.

### F4 — Itens P2 avaliados

- **WSBI-18 (concluído):** `/atalhos` lê URLs de `WSBI_ATALHO_POLIBRAS_URL`/`WSBI_ATALHO_SITEF_URL` (e nomes por env), valida esquema `http(s)`, usa `target="_blank"` + `rel="noopener noreferrer"`, reaproveita ícones locais; estado vazio quando nada configurado.
- **WSBI-19 (concluído):** rotas/telas vazias e navegação quebrada removidas; menu só com rotas funcionais.
- **WSBI-17 (concluído na continuidade — ver seção 10):** metas de vendas por vendedor/período e alertas de vencimento de produtos com catálogo local, telas próprias e testes; integração automática com catálogo/ERP real fica fora de escopo até existir fonte confirmada.

### F5 — Produção e entrega (o que é possível preparar no repositório)

- **CI (`.github/workflows/ci.yml`):** jobs de lint/format (`ruff`), testes com cobertura mínima 80% (`pytest`), migrações do zero + `makemigrations --check` + `check --deploy` em PostgreSQL 17, testes também em PostgreSQL, `pip-audit`, `gitleaks` (com `.gitleaks.toml` e exclusões temporárias documentadas para artefatos legados até WSBI-01) e build da imagem Docker. `.github/dependabot.yml` para pip, GitHub Actions e Docker.
- **Observabilidade/segurança:** logs JSON com `request-id` correlacionado (header `X-Request-ID` propagado/gerado), sem query string/PII/segredos; Sentry opcional com `before_send` scrubbing; `/healthz`/`/readyz`; auditoria de acesso ao relatório (usuário, filtros, registros, total); CSP básica, `Permissions-Policy`, `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, HSTS/cookies seguros/SSL redirect em produção; `check --deploy` limpo.
- **Runbook (`docs/runbook-operacao.md`):** deploy, exemplo Nginx/TLS, Compose, rollback, backup/restore com validação, rotação de segredo, observabilidade, incidentes/LGPD e checklist de go-live.
- **Pendências de infraestrutura:** Nginx/TLS real, backup automático + restore testado, publicação em registry, monitoramento/alertas centralizados, cutover/corrida paralela/descomissionamento (WSBI-20/21/22) e E2E Playwright em navegador.

---

## 3. Estrutura de arquivos criada/alterada

**Criados (novo serviço):**

```
manage.py
pyproject.toml, uv.lock, .python-version
.env.example, .gitignore, .dockerignore
Dockerfile, docker-compose.yml, entrypoint.sh
README.md
conftest.py
core/            __init__.py, apps.py, settings.py, urls.py, views.py, wsgi.py, asgi.py,
                 middleware.py, logging.py, observability.py, admin_site.py, context_processors.py,
                 templatetags/formatacao.py, tests/test_operacional.py
accounts/        __init__.py, apps.py, models.py, admin.py, decorators.py, forms.py, services via signals.py,
                 urls.py, views.py, migrations/0001_grupos_iniciais.py, tests/test_auth.py
vendas/          __init__.py, apps.py, models.py, admin.py, services.py, etl.py,
                 migrations/0001_initial.py, management/commands/importar_legado.py,
                 tests/test_models.py, tests/test_etl.py
relatorios/      __init__.py, apps.py, models.py, admin.py, forms.py, api.py, views.py,
                 urls.py, urls_dashboard.py, tests/test_api.py, tests/test_views.py, tests/test_desempenho.py
integracoes/     __init__.py, apps.py, models.py, admin.py, ultimo_pedido.py, views.py, urls.py,
                 tests/test_integracoes.py
templates/       base.html, dashboard.html, atalhos.html, registration/login.html,
                 relatorios/index.html, relatorios/vendas_por_vendedor.html,
                 errors/403.html, errors/404.html, errors/500.html
static/          css/app.css, js/dashboard.js, js/relatorio.js,
                 vendor/{bootstrap.min.css,bootstrap.bundle.min.js,htmx.min.js,echarts.min.js},
                 img/{favicon.ico,polibras.png,sitef.png}
.github/         workflows/ci.yml, dependabot.yml
.gitleaks.toml
docs/04-relatorio-execucao.md, docs/descoberta-fontes.md, docs/runbook-operacao.md
```

**Movidos para `legacy/` (preservados sem edição de conteúdo; apenas remoção de `__pycache__`/`.pyc`):**

```
legacy/app/, legacy/wsbi/, legacy/manage.py, legacy/mydatabase,
legacy/requirements.txt, legacy/Pipfile, legacy/Pipfile.lock,
legacy/iniciarServidor.sh, legacy/iniciarServidor.bat, legacy/README.MD,
legacy/sistema.jpg, legacy/WSBI.ico
```

**Alterados:** `docs/02-backlog-priorizado.md` (status dos 22 itens + seção de atualização), `README.md` (novo README do projeto; o antigo `README.MD` foi para `legacy/`).
**Mantidos intactos:** todos os demais arquivos de `docs/` (inclusive `docs/dados.txt`, `docs/diagram.mwb*`, imagens) e `LICENSE`.

---

## 4. Como rodar e testar

```bash
uv sync --all-groups
cp .env.example .env            # ajuste DJANGO_SECRET_KEY etc. para dev local
uv run python manage.py migrate
uv run python manage.py createsuperuser
uv run python manage.py runserver

# Testes e verificações
uv run pytest -q
uv run pytest --cov --cov-report=term
uv run ruff check .
uv run ruff format --check .
uv run python manage.py check
uv run python manage.py makemigrations --check --dry-run

# Simulação de produção sem conectar ao banco
DJANGO_ENV=production \
DJANGO_SECRET_KEY='chave-forte-com-mais-de-50-caracteres-para-validacao-local-1234567890!@' \
DATABASE_URL='postgres://wsbi:senha@db:5432/wsbi' \
DJANGO_ALLOWED_HOSTS='wsbi.exemplo.com' \
uv run python manage.py check --deploy

# ETL
uv run python manage.py importar_legado --dry-run --fonte-arquivo exemplo.json
uv run python manage.py importar_legado --fonte-arquivo exemplo.json --saida-relatorio /tmp/relatorio.json

# Docker (web + PostgreSQL local)
cp .env.example .env  # defina DJANGO_SECRET_KEY e POSTGRES_PASSWORD
docker compose up --build -d
curl http://localhost:8000/healthz
curl http://localhost:8000/readyz
```

Detalhes de variáveis, usuários/grupos, ETL e Docker estão no `README.md`; procedimentos operacionais no `docs/runbook-operacao.md`.

---

## 5. Evidências de validação (2027-01-01)

### 5.1 Testes — SQLite (suíte padrão)

```text
$ .venv/bin/pytest -q --cov --cov-report=term
........................................................................ [ 57%]
.....................................................                    [100%]
125 passed in 9.23s
TOTAL                                           1254    116    91%
```

Cobertura por módulo (principais): `relatorios/api.py` 98%, `integracoes/ultimo_pedido.py` 92%, `vendas/etl.py` 82%, `vendas/models.py` 97%, `vendas/management/commands/importar_legado.py` 97%, `core/views.py` 96%, `core/admin_site.py` 90%, `core/observability.py` 84%.

### 5.2 Testes — PostgreSQL 18.7 local (além do SQLite)

Cluster temporário inicializado localmente (`initdb`, porta 55432), banco `wsbi`, com `DJANGO_ENV=production` nas migrações e depois suíte completa:

```text
$ DATABASE_URL='postgres://wsbi@127.0.0.1:55432/wsbi' .venv/bin/pytest -q
125 passed in 8.91s
```

Também executados com sucesso contra esse PostgreSQL:
- `manage.py migrate --noinput` do zero (todas as migrações aplicadas);
- `manage.py check --deploy` → `System check identified no issues (0 silenced).`;
- `manage.py makemigrations --check --dry-run` → `No changes detected`.

### 5.3 Lint, formatação e checks

```text
$ .venv/bin/ruff check .
All checks passed!
$ .venv/bin/ruff format --check .
68 files already formatted
$ .venv/bin/python manage.py check
System check identified no issues (0 silenced).
$ .venv/bin/python manage.py makemigrations --check --dry-run
No changes detected
```

### 5.4 Docker e Docker Compose (validação local)

- `docker build -t wsbi:local-test .` concluído com sucesso.
- `docker compose up -d --build` com `postgres:17-alpine`:
  - `GET /healthz` → `{"status": "ok"}` (200);
  - `GET /readyz` → `{"status": "ok", "banco": "ok"}` (200);
  - CSS com hash do manifest servido pelo WhiteNoise → HTTP 200;
  - grupos `admin`, `gestor`, `leitor` presentes após migração automática do entrypoint;
  - ajuste necessário encontrado e corrigido: removido `sourceMappingURL` dos assets vendorizados do Bootstrap que quebrava o `collectstatic` com `CompressedManifestStaticFilesStorage`.
- `docker compose down -v` executado e `.env` temporário removido.

### 5.5 Segurança/dependências e YAML

- `uv export --frozen --no-dev --no-emit-project` + `uvx pip-audit -r ...` → `No known vulnerabilities found`.
- Workflows, Compose e Dependabot validados como YAML.

---

## 6. Decisões tomadas

1. **Chave do vendedor:** `codigo` é a chave natural única exponível (formulário/API) e `legado_id` mantém o `idvendedor` para rastreabilidade; o ETL mapeia `idvendedor` → FK. Se a validação no `frinexbi` real mostrar que a chave de negócio deve ser `idvendedor`, basta ajustar o filtro/consulta (documentado em `docs/descoberta-fontes.md`).
2. **Filial:** modelos `Filial`/`VendaDiariaFilial` criados, mas a API só lê dados quando `WSBI_FILIAL_FONTE_CONFIGURADA=true`; por padrão exibe “Fonte de vendas por filial não configurada” em vez de inventar dados.
3. **Valor negativo:** constraint `valor >= 0` e rejeição no ETL, assumindo que devoluções (se existirem) terão tratamento próprio; premissa registrada para validação na F0.
4. **Grão diário:** unicidade `(vendedor, data)` e `(filial, data)`; duplicatas da origem são consolidadas por soma no ETL e reportadas (`consolidados`), preservando a reconcilição de soma.
5. **ETL com fonte plugável:** leitura direta do PostgreSQL legado via `WSBI_LEGADO_DATABASE_URL` (somente leitura) ou JSON (`--fonte-arquivo`), permitindo testes/mocks sem acesso ao `frinexbi` real; colunas assumidas a partir de `docs/diagram.mwb.bak` e do legado.
6. **Autenticação/RBAC:** Django auth + grupos `leitor`/`gestor`/`admin`; superusuário ignora grupos para acesso; `/admin/` exige superusuário ou `is_staff` + grupo `admin`; APIs retornam 401/403 JSON e telas redirecionam para `/login/` ou 403.
7. **Rate limit de login:** cache local (LocMem) com chave IP+usuário; para múltiplas réplicas, trocar `CACHES` por backend compartilhado (documentado).
8. **Usuário sem perfil:** autenticado sem grupo de negócio recebe 403 (fail-closed).
9. **Remoção de rotas:** `/alertas`, `/ferramentas`, opções 2–6, APIs antigas com dados fixos e formulários para `relatorio_do_produto` foram removidos; rota legada do relatório redireciona 301 para a nova.
10. **Testes:** suíte roda em SQLite em memória por padrão e foi validada também em PostgreSQL 18; CI valida migrações/check --deploy em PostgreSQL 17 e roda testes em ambos (job SQLite + step PostgreSQL).
11. **Legado:** preservado em `legacy/` por instrução do usuário (não apagado), com alerta explícito de que contém credenciais antigas e não deve ser executado; `docs/dados.txt` mantido intacto por instrução, com WSBI-01 registrado como pendente.
12. **Assets:** Bootstrap/HTMX/ECharts vendorizados localmente; removidos comentários `sourceMappingURL` do Bootstrap para compatibilidade com manifest do WhiteNoise (sem mapas necessários).
13. **Gitleaks:** `.gitleaks.toml` exclui temporariamente caminhos legados (`legacy/`, `docs/dados.txt` e localizações históricas das credenciais antigas) para permitir o gate no código novo; exclusões devem ser removidas após a rotação/limpeza do histórico (WSBI-01).
14. **Rota `/relatorios` sem barra:** adicionada rota explícita para evitar 301 do `APPEND_SLASH` e manter o contrato do plano (`GET /relatorios`).

---

## 7. Pendências e justificativas

| Item | Pendência | Justificativa / ação necessária |
|---|---|---|
| WSBI-01 | Rotação de credenciais legadas, limpeza do histórico Git, remoção de `docs/dados.txt`/`legacy/` | Exige ação do dono do repositório/banco e autorização para reescrever histórico; instrução explícita de não apagar documentos de `docs/` nem reescrever Git. Nenhum segredo novo foi introduzido. |
| WSBI-03 | Inspeção real do schema/volume do `frinexbi`, contrato real da API `:8920`, decisões de produto (alertas/metas/ferramentas), SSO e LGPD | Sem acesso à rede/banco legados ou decisão de negócio neste ambiente; suposições e roteiro em `docs/descoberta-fontes.md`. |
| WSBI-09 | Execução real do ETL contra `frinexbi` com reconciliação de produção | Depende de acesso ao banco legado e usuário somente leitura; comando validado com fixtures/mocks. |
| WSBI-17 | Alertas de produtos a vencer (30 dias) e metas | Concluído na continuidade (seção 10) com premissas de fonte local; integração com catálogo/ERP real permanece fora de escopo até confirmação de fonte. |
| WSBI-20 | Nginx/TLS real, backup automático criptografado, restore testado, publicação em registry | Infraestrutura não disponível; Dockerfile/Compose/healthchecks validados localmente e runbook documentado. |
| WSBI-21 | Monitoramento/alertas centralizados e política LGPD formal | Depende de infraestrutura de observabilidade e jurídico/DPO; controles técnicos (logs JSON, Sentry scrubbing, auditoria sem PII, headers/CSP, check --deploy) implementados. |
| WSBI-22 | Cutover, corrida paralela, redirecionamento de URLs legadas e descomissionamento | Depende de homologação/produção, aprovação e janela acordada; rota legada do relatório já redirecionada e runbook preparado. |
| E2E Playwright | Testes de navegador (login → dashboard/relatório) | Ambiente sem browser/Playwright; fluxos cobertos por testes de integração Django (templates, APIs, CSRF, JS estático). Recomendado adicionar no CI de homologação. |
| Exportação CSV/PDF | Exportação de relatório | Opcional na F3, sujeito a aprovação de negócio. |
| Teste EXPLAIN/p95 | Plano de consulta e p95 em PostgreSQL de homologação | Depende de ambiente/volume real; índice composto e consulta única já testados. |

---

## 8. Riscos e limitações

- **Segredos legados ainda presentes no repositório/histórico:** `docs/dados.txt` e `legacy/` contêm credenciais antigas por decisão de preservação; até a execução de WSBI-01, o repositório não deve ser tornado público e as credenciais legadas devem ser consideradas comprometidas. Rotacione-as imediatamente em ambiente real.
- **Suposições de schema/contrato:** nomes de tabelas/colunas legadas e chave `codigo`×`idvendedor` foram inferidos de `docs/diagram.mwb.bak` e do legado; valide no `frinexbi` real antes do cutover.
- **API de último pedido:** contrato real desconhecido; o cliente aceita vários formatos comuns e degrada com 503, mas pode precisar de adaptação quando o contrato for confirmado.
- **Rate limit/cache local:** em múltiplas instâncias o limite de login é por processo; use cache compartilhado em produção.
- **SQLite vs PostgreSQL:** a suíte padrão usa SQLite em memória; constraints/agregações também foram validadas em PostgreSQL 18 local, mas sem dados reais de volume/homologação.
- **Docker/Compose:** validado com PostgreSQL 17 local; em produção real ainda faltam Nginx/TLS, backup/restore, registry e monitoramento.
- **E2E/JS:** o comportamento dos scripts `dashboard.js`/`relatorio.js` foi revisado e os assets são servidos localmente, mas não houve execução em browser real (Playwright) neste ambiente.

---

## 9. Encerramento

A reconstrução do WS-BI conforme o plano foi concluída no working tree, sem commits. O MVP funcional (dashboard real, APIs autenticadas, relatório seguro com paridade, ETL idempotente, auth/RBAC, layout pt-BR local, Docker/CI/observabilidade) está implementado e validado por 125 testes em dois bancos, lint/format/checks limpos, build e compose funcionais. As pendências registradas no backlog e neste relatório são de natureza operacional/ambiental (acesso ao legado real, infraestrutura de produção, rotação de credenciais) ou decisão de produto (módulos P2).

---

## 10. Continuidade — WSBI-17 (metas de vendas e alertas de vencimento)

Implementação autocontida dos módulos P2 que estavam pendentes por decisão de produto/fonte de dados, adotando os defaults mais sensatos e registrando as premissas abaixo. Nada do legado (`legacy/`) foi alterado.

### 10.1 O que foi adicionado

- **Modelos (app `vendas`, migração `vendas/migrations/0002_metavenda_produtovencimento.py`):**
  - `MetaVenda`: FK `PROTECT` para `Vendedor` (`related_name="metas"`), `data_inicial`/`data_final` (`DateField`, período inclusivo), `valor_meta` (`Decimal(14,2)`), timestamps; `UniqueConstraint(vendedor, data_inicial, data_final)`; checks de banco para período válido (`data_final >= data_inicial`) e meta positiva (`valor_meta > 0`); validação equivalente em `clean()`.
  - `ProdutoVencimento`: catálogo local mínimo com `nome`, `lote` opcional, FK `PROTECT` opcional para `Filial` (`null=True, blank=True`), `quantidade` (`PositiveIntegerField >= 1`), `data_validade` indexada e timestamps.
- **Serviços:**
  - `vendas/metas.py`: `progresso_meta` (realizado = `Sum(valor)` de `VendaDiariaVendedor` do vendedor no período, em `Decimal`/half-up), `listar_metas_com_progresso` (uma única consulta com `Subquery`/`Coalesce`, sem N+1) e `contar_metas`.
  - `vendas/alertas.py`: `classificar_validade` (`vencido`, `vence_hoje`, `a_vencer` em 1–30 dias e `ok` acima de 30 dias), `listar_produtos_vencimento` e `resumo_alertas` (contagens para cards).
- **Formulários (`vendas/forms.py`):** `FormularioMetaVenda` (vendedor ativo, datas ISO, `data_inicial <= data_final`, meta > 0, bloqueio de meta duplicada no mesmo período e preservação do vendedor atual na edição mesmo se inativado) e `FormularioProdutoVencimento` (nome obrigatório, lote/filial opcionais, quantidade >= 1, data ISO). Mensagens em pt-BR.
- **Telas pt-BR (`templates/vendas/`):**
  - `metas.html`: tabela com vendedor, período, realizado, meta, `% atingido`, situação (meta atingida / em andamento / sem vendas no período), ações de gestão e estado vazio.
  - `meta_form.html` e `meta_confirmar_exclusao.html`.
  - `alertas_vencimento.html`: cards de vencidos/vencem hoje/a vencer em até 30 dias, tabela de itens em alerta com classificação e estado vazio.
  - `produtos_vencimento.html` (lista completa, inclusive itens `OK`, com classificação), `produto_form.html` e `produto_confirmar_exclusao.html`.
  - `templates/base.html`: itens de navegação **Metas** e **Alertas**; `templates/dashboard.html`: cards/links funcionais para `/metas` e `/alertas-vencimento` com contagens reais (metas cadastradas e resumo de alertas).
- **Views/rotas (`vendas/views.py`, `vendas/urls.py`):** CRUD de metas e de produtos/validades, telas de alertas e lista de produtos; confirmação de exclusão por GET + exclusão via POST com CSRF.
- **RBAC (`accounts/decorators.py`, `accounts/signals.py`):** novo decorator `perfil_gestao` (superusuário ou grupos `gestor`/`admin`) e helper `pode_gerenciar`; leitura de Metas/Alertas/Produtos liberada a `perfil_negocio` (`leitor`/`gestor`/`admin`); cadastro/edição/exclusão restrito a `gestor`/`admin`; `post_migrate` passa a atribuir permissões dos novos modelos (`leitor`/`gestor` apenas `view_*`; `admin` todas). O `/admin/` Django continua restrito a superusuário ou `is_staff` + grupo `admin`.
- **Admin (`vendas/admin.py`):** `MetaVenda` e `ProdutoVencimento` registrados no `WSBIAdminSite` com `list_display`, filtros, busca, `date_hierarchy` e autocomplete.
- **Dashboard (`relatorios/views.py`):** contexto inclui `alertas_resumo` e `total_metas` para os cards/links.

### 10.2 Rotas

| Método | Rota | Acesso | Função |
|---|---|---|---|
| GET | `/metas` | leitor/gestor/admin | Progresso das metas (realizado x meta x %) |
| GET/POST | `/metas/nova` | gestor/admin | Cadastrar meta |
| GET/POST | `/metas/<id>/editar` | gestor/admin | Editar meta |
| GET/POST | `/metas/<id>/excluir` | gestor/admin | Confirmar/excluir meta |
| GET | `/alertas-vencimento` | leitor/gestor/admin | Itens vencidos e vencendo em até 30 dias |
| GET | `/produtos-vencimento` | leitor/gestor/admin | Lista completa de itens cadastrados |
| GET/POST | `/produtos-vencimento/novo` | gestor/admin | Cadastrar item |
| GET/POST | `/produtos-vencimento/<id>/editar` | gestor/admin | Editar item |
| GET/POST | `/produtos-vencimento/<id>/excluir` | gestor/admin | Confirmar/excluir item |

As rotas também respondem com barra final. A rota legada `/alertas` continua retornando 404 (não reintroduz o placeholder removido em WSBI-19); a nova tela usa `/alertas-vencimento`.

### 10.3 Premissas adotadas (decisões de produto/fonte)

1. **Metas:** período fechado por `data_inicial`/`data_final` (datas inclusivas), permitindo meta mensal, semanal ou customizada; não há meta global por filial nesta entrega (metas são por vendedor, como no enunciado).
2. **Cálculo do progresso:** realizado = soma de `VendaDiariaVendedor.valor` do vendedor no período, com arredondamento half-up em 2 casas; percentual com 1 casa half-up (`realizado / meta * 100`), podendo ultrapassar 100%; situação `atingida` quando `realizado >= meta`, `parcial` quando `0 < realizado < meta` e `nao_iniciada` quando não há vendas no período.
3. **Alertas de vencimento:** como o legado/BI não possui catálogo de produtos com validade, foi criado um catálogo local mínimo (`ProdutoVencimento`) preenchido manualmente pelas telas/admin; não há integração automática com ERP/`frinexbi` nesta entrega.
4. **Janela de alerta:** 30 dias corridos contados a partir da data de negócio (`timezone.localdate()`, `America/Sao_Paulo`). Classificação: `vencido` (validade < hoje), `vence_hoje` (== hoje), `a_vencer` (1 a 30 dias, incluindo as bordas 29 e 30) e `ok` (> 30 dias). Itens `ok` aparecem apenas na lista completa de produtos, não na tela de Alertas.
5. **Filial no produto:** vínculo opcional (`PROTECT`) ao modelo `Filial` existente; itens sem filial representam estoque geral. Quantidade mínima 1.
6. **RBAC:** `leitor` visualiza, `gestor` e `admin` gerenciam cadastros; superusuário acessa tudo. Permissões de modelo continuam sincronizadas via migração/`post_migrate`.
7. **Dados reais:** nenhum valor mockado; metas usam as vendas reais de `VendaDiariaVendedor` e os alertas usam os itens cadastrados com `data_validade`.

### 10.4 Evidências de validação (continuidade)

```text
$ uv run pytest -q --cov --cov-report=term
189 passed in 12.55s
TOTAL                                           1544    118    92%

$ uv run ruff check .
All checks passed!
$ uv run ruff format --check .
76 files already formatted
$ uv run python manage.py check
System check identified no issues (0 silenced).
$ uv run python manage.py makemigrations --check --dry-run
No changes detected
```

Foram adicionados **64 testes** (`vendas/tests/test_metas.py` e `vendas/tests/test_alertas.py`) cobrindo cálculo de progresso (meta atingida, parcial, período sem vendas, excedida, arredondamento e consulta única sem N+1), classificação de validade (bordas 29/30/31, hoje e vencido), estados vazios, CRUD, validação de formulários, CSRF, RBAC por perfil (leitor/gestor/admin/superusuário), links de dashboard/navegação e registro no admin.

Arquivos novos/alterados nesta continuidade: `vendas/models.py`, `vendas/migrations/0002_metavenda_produtovencimento.py`, `vendas/metas.py`, `vendas/alertas.py`, `vendas/forms.py`, `vendas/views.py`, `vendas/urls.py`, `vendas/admin.py`, `vendas/tests/test_metas.py`, `vendas/tests/test_alertas.py`, `accounts/decorators.py`, `accounts/signals.py`, `core/urls.py`, `core/templatetags/formatacao.py`, `relatorios/views.py`, `templates/base.html`, `templates/dashboard.html`, `templates/vendas/*.html`, `docs/02-backlog-priorizado.md`, `docs/04-relatorio-execucao.md`, `README.md`.
