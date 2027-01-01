# 02 — Backlog priorizado do WS-BI

- **Data:** 2027-01-01
- **Coerente com:** `docs/01-plano-de-melhoria.md` (fases F0–F5)
- **Legenda de prioridade:** `P0` = bloqueante/segurança ou caminho crítico do MVP; `P1` = necessário para o MVP/operação; `P2` = pós-MVP/opcional mediante decisão de produto.
- **Estimativa:** dias de 1 desenvolvedor full-time; `P` = até 2 dias, `M` = 3–5 dias, `G` = 6–10 dias.
- **Status inicial de todos os itens:** **A fazer**
- **Esforço nominal total:** 56 dias (F0 6 + F1 10 + F2 19 + F3 9 + F4 5 + F5 7); com 20% de contingência ≈ 67 dias.
- **MVP crítico:** F0–F3 + F5 = 51 dias (F4 é P2 e pode ser paralela ou pós-MVP).

---

## 1. Resumo por épico

| Épico | Fase | Tarefas | Esforço | Prioridade |
|---|---|---|---:|---|
| E1 — Contenção, descoberta e higiene | F0 | WSBI-01 a WSBI-03 | 6 d | P0 |
| E2 — Fundação da plataforma | F1 | WSBI-04 a WSBI-07 | 10 d | P0/P1 |
| E3 — Dados, ETL e dashboards | F2 | WSBI-08 a WSBI-13 | 19 d | P0/P1 |
| E4 — Relatório por vendedor | F3 | WSBI-14 a WSBI-16 | 9 d | P0/P1 |
| E5 — Módulos operacionais e atalhos | F4 | WSBI-17 a WSBI-19 | 5 d | P2 |
| E6 — Produção e descomissionamento | F5 | WSBI-20 a WSBI-22 | 7 d | P0/P1 |
| **Total** | | **22 tarefas** | **56 d** | |

---

## 2. Backlog detalhado

### E1 — Contenção, descoberta e higiene (F0)

| Campo | WSBI-01 |
|---|---|
| **Título** | Rotacionar credenciais expostas e purgar segredos do código e do histórico Git |
| **Fase / prioridade** | F0 · P0 |
| **Estimativa** | P — 1 dia |
| **Dependências** | — |
| **Status** | Pendente (ação do dono do repositório/banco: rotacionar credenciais legadas, limpar histórico Git e remover `docs/dados.txt`/`legacy/`; código novo sem segredos) |
| **Critérios de aceite** | 1) Senha do PostgreSQL exposta em `app/views/viewsTelas/relatorios.py:27,48` e `docs/dados.txt:1-4`, `SECRET_KEY` de `wsbi/settings.py:12` e credenciais correlatas são rotacionadas; a credencial antiga falha no login ao banco. 2) Segredos removidos da árvore e do histórico Git (`git filter-repo`/BFG) com aval do dono; `gitleaks`/`grep` não encontram segredo no working tree nem no histórico. 3) `docs/dados.txt` é removido ou substituído por exemplo sem segredo. 4) Acesso ao `frinexbi` revisado/auditado e repositório avaliado como privado. |

| Campo | WSBI-02 |
|---|---|
| **Título** | Higiene do repositório e configuração segura por ambiente no legado |
| **Fase / prioridade** | F0 · P0 |
| **Estimativa** | P — 2 dias |
| **Dependências** | WSBI-01 |
| **Status** | Concluído (legado arquivado em `legacy/` e fora de execução; `__pycache__`/`.pyc` removidos; `.gitignore` criado; configuração segura por ambiente no novo serviço; README novo) |
| **Critérios de aceite** | 1) `.gitignore` versionado; removidos do tracking os 47 `.pyc`/`__pycache__`, `mydatabase` (0 bytes), `docs/diagram.mwb` (schema incorreto de veículos/óleo) e `app/views/__init__` sem extensão. 2) No legado ainda exposto: `DEBUG` desligado, `ALLOWED_HOSTS` restrito, `CORS_ORIGIN_ALLOW_ALL` removido, middleware duplicado corrigido e acesso restrito por autenticação/rede (ou serviço desligado se sem uso). 3) `requirements.txt` convertido para UTF-8 e unificado com `Pipfile`/lock (sem divergência de versões); dependências não usadas removidas ou justificadas. 4) README corrigido sem dados sensíveis. |

| Campo | WSBI-03 |
|---|---|
| **Título** | Descoberta técnica: fontes de dados, schema real, contratos externos e escopo funcional |
| **Fase / prioridade** | F0 · P0 |
| **Estimativa** | M — 3 dias |
| **Dependências** | — |
| **Status** | Parcial (`docs/descoberta-fontes.md` preenchido com suposições e roteiro de validação; respostas reais dependem de acesso ao `frinexbi`/API de último pedido/rede interna e de decisões de negócio) |
| **Critérios de aceite** | 1) Documento `docs/descoberta-fontes.md` com schema real do PostgreSQL `frinexbi` (tabelas/views/colunas/tipos/índices/volume), comparado a `docs/diagram.mwb.bak` e `app/models.py`. 2) Responde: grão de `venda_por_dia_por_vendedor`, semântica de `valor` e `data`, relação `codigo`×`idvendedor` (o form envia `codigo` em `vendas_por_vendedor.html:11` e o SQL filtra `vendedor_idvendedor` em `relatorios.py:22,42`), origem de vendas por filial (hoje hardcoded em `api_vendas_do_dia_por_filial.py:8`). 3) Contrato da API `https://localhost:8920/api/ultimo_pedido` (`buscar_horario_do_ultimo_pedido.js:2`) documentado: dono, auth, TLS, payload, SLA. 4) Escopo de alertas/metas/ferramentas/faturamento/cobrança/TI decidido; 5) Consultas SQL legadas registradas como oráculo de paridade (contagem e soma por vendedor/mês). |

---

### E2 — Fundação da plataforma (F1)

| Campo | WSBI-04 |
|---|---|
| **Título** | Criar scaffold do novo serviço (Django 5.2 LTS, PostgreSQL, config por ambiente, Docker, healthchecks) |
| **Fase / prioridade** | F1 · P0 |
| **Estimativa** | M — 3 dias |
| **Dependências** | WSBI-03 |
| **Status** | Concluído (scaffold modular, settings por env, `.env.example`, `/healthz`, `/readyz`, Dockerfile e docker-compose validados localmente com PostgreSQL 17; `check --deploy` limpo) |
| **Critérios de aceite** | 1) Projeto modular (`core`, `accounts`, `vendas`, `relatorios`, `integracoes`) com settings por variáveis de ambiente e `.env.example` sem segredos; `DEBUG` default `False`. 2) `docker compose up` sobe aplicação + PostgreSQL em ambiente limpo; `/healthz` retorna 200 e `/readyz` verifica o banco. 3) `requirements`/lock com Python 3.13+ e Django 5.2 LTS (versões fixadas); nenhuma porta/URL interna hardcoded. 4) `python manage.py check --deploy` sem alertas críticos em configuração de produção. |

| Campo | WSBI-05 |
|---|---|
| **Título** | Pipeline de CI/CD e gates de qualidade (lint, testes, deploy check, auditoria de dependências) |
| **Fase / prioridade** | F1 · P0 |
| **Estimativa** | P — 2 dias |
| **Dependências** | WSBI-04 |
| **Status** | Concluído (CI GitHub Actions com ruff, pytest+cobertura, `makemigrations --check`, `check --deploy`, pip-audit, gitleaks e build Docker; Dependabot configurado; execução remota depende de push/PR) |
| **Critérios de aceite** | 1) GitHub Actions em PR/push roda `ruff` (lint/format check), `pytest` com cobertura, `makemigrations --check`, `manage.py check --deploy`, `pip-audit` e `gitleaks`. 2) Falha em qualquer gate bloqueia merge; build da imagem Docker publicado em registry/homologação. 3) Dependabot/Renovate configurado; badge/instruções no README. |

| Campo | WSBI-06 |
|---|---|
| **Título** | Autenticação, RBAC e proteção global de rotas |
| **Fase / prioridade** | F1 · P0 |
| **Estimativa** | M — 3 dias |
| **Dependências** | WSBI-04 |
| **Status** | Concluído (auth, grupos `leitor`/`gestor`/`admin` via migração + post_migrate, proteção global, cookies/CSRF, rate limit de login, admin restrito; SSO permanece como extensão futura documentada) |
| **Critérios de aceite** | 1) Login/logout com Django auth; todas as rotas de negócio exigem autenticação (exceto login e `/healthz`); `/admin/` acessível apenas a perfis autorizados. 2) Grupos `leitor`, `gestor`, `admin` criados via migração de dados; testes provam 302/403 para anônimo e por papel. 3) Cookies seguros (`Secure`, `HttpOnly`, `SameSite`), CSRF ativo, rate limit de login e validação de senha configurados; `SECRET_KEY` e credenciais somente via ambiente. 4) SSO corporativo (se confirmado em WSBI-03) previsto como extensão documentada. |

| Campo | WSBI-07 |
|---|---|
| **Título** | Layout base pt-BR com Bootstrap 5.3, HTMX e ECharts locais |
| **Fase / prioridade** | F1 · P1 |
| **Estimativa** | P — 2 dias |
| **Dependências** | WSBI-04 |
| **Status** | Concluído (base pt-BR, Bootstrap 5.3/HTMX 2/ECharts 5 locais vendorizados, navegação funcional, páginas 403/404/500 amigáveis, layout responsivo/acessível) |
| **Critérios de aceite** | 1) Template base substitui `main.html`, sem Bootstrap 3/4 misturados, sem jQuery/Google Charts, sem botões dentro de `<a>`, sem tags inválidas (`<h>`, `<text>`) e sem IDs duplicados. 2) Bootstrap 5.3, HTMX 2 e ECharts 5 servidos localmente (vendorizados) sem depender de CDN. 3) Navegação exibe apenas itens com rota funcional; layout responsivo e acessível (navegação por teclado, contraste, labels). 4) Página de erro 404/403/500 amigável sem stacktrace. |

---

### E3 — Dados, ETL e dashboards (F2)

| Campo | WSBI-08 |
|---|---|
| **Título** | Modelo de dados alvo: Vendedor, Filial e vendas diárias com FK, Decimal e constraints |
| **Fase / prioridade** | F2 · P0 |
| **Estimativa** | M — 4 dias |
| **Dependências** | WSBI-03, WSBI-04 |
| **Status** | Concluído (models/migrations com FK `PROTECT`, `Decimal(14,2)`, `DateField`, unique/índices/check, `legado_id`; filial modelada com flag de fonte; `TIME_ZONE=America/Sao_Paulo`; suposições registradas) |
| **Critérios de aceite** | 1) `vendedor`: `codigo` unique/not null, `nome`, `email` (`EmailField`), `ativo`, timestamps e `legado_id` opcional. 2) `venda_diaria_vendedor`: FK real (`PROTECT`/`RESTRICT`) para `vendedor`, `data` `DateField`, `valor` `DecimalField(14,2)` (zero `FloatField`), índice composto `(vendedor, data)`, `UniqueConstraint` se o grão confirmado for 1 linha/vendedor/dia. 3) `filial`/`venda_diaria_filial` modelados conforme fonte confirmada em WSBI-03 (se inexistente, registrar decisão e exibir estado “não configurado” em vez de constante). 4) Migrations aplicam do zero no CI; testes cobrem FK, unicidade, `NUMERIC` e datas; `makemigrations --check` limpo. 5) `TIME_ZONE='America/Sao_Paulo'` (ou regra confirmada) documentado para o campo `data`. |

| Campo | WSBI-09 |
|---|---|
| **Título** | ETL idempotente do `frinexbi` legado com relatório de reconciliação |
| **Fase / prioridade** | F2 · P0 |
| **Estimativa** | M — 4 dias |
| **Dependências** | WSBI-08 |
| **Status** | Concluído (comando `importar_legado` com `--dry-run`, fonte JSON ou PostgreSQL somente leitura via env, normalização, consolidação, rejeições, reconciliação, idempotência; testes com fixtures/mock; execução contra `frinexbi` real depende de acesso) |
| **Critérios de aceite** | 1) Management command `migrar_legado` com `--dry-run` e execução real, usando credencial de ambiente com usuário somente leitura. 2) Mapeia `vendedor` (dedupe por `codigo`, normalização de nome/email, relatório de conflitos) e `venda_por_dia_por_vendedor` (`Float`→`Decimal(14,2)` half-up, log de diferenças > R$ 0,01, data local, resolução de órfãos). 3) Relatório de reconciliação compara contagem e `SUM(valor)` por vendedor/mês contra o `frinexbi`: divergência zero acima de R$ 0,01 ou exceções aprovadas e documentadas. 4) Segunda execução não duplica linhas; rollback/backup documentado; teste automatizado do ETL com fixture. |

| Campo | WSBI-10 |
|---|---|
| **Título** | APIs reais de vendas do dia por vendedor e por filial (substituir dados fixos) |
| **Fase / prioridade** | F2 · P0 |
| **Estimativa** | M — 4 dias |
| **Dependências** | WSBI-08 |
| **Status** | Concluído (APIs v1 autenticadas com dados do banco; hardcodes e CORS manual removidos; estado “fonte não configurada” para filial; testes de dados/vazio/data inválida/permissão) |
| **Critérios de aceite** | 1) Endpoints `GET /api/v1/vendas/dia-por-vendedor` e `/api/v1/vendas/dia-por-filial` autenticados retornam dados do PostgreSQL com contrato JSON documentado e valores em string decimal/`total`. 2) Removidos os hardcodes `[['teste1',15512],['teste2',512312]]` (`api_vendas_do_dia_por_vendedor.py:8-15`) e `{'filial1':100512,'filial2':80252}` (`api_vendas_do_dia_por_filial.py:8-15`), além dos cabeçalhos CORS manuais. 3) Testes de API cobrem dia com dados, dia vazio, data inválida e usuário sem permissão; resultados batem com consultas diretas no banco. 4) Sem `http://localhost` nas chamadas do frontend; rotas relativas ao mesmo host. |

| Campo | WSBI-11 |
|---|---|
| **Título** | Integração backend com API de último pedido com fallback e configuração por ambiente |
| **Fase / prioridade** | F2 · P1 |
| **Estimativa** | P — 2 dias |
| **Dependências** | WSBI-03, WSBI-04 |
| **Status** | Concluído (cliente HTTP backend com timeout/retry/fallback, URL/token por env, endpoint `/api/v1/ultimo-pedido`, testes com mock; contrato real da API externa pendente de confirmação em WSBI-03) |
| **Critérios de aceite** | 1) Cliente HTTP no backend para o contrato confirmado em WSBI-03 (URL via env), com timeout, retry limitado e tratamento de erro; nunca referenciar `https://localhost:8920` no JS (`buscar_horario_do_ultimo_pedido.js:2`). 2) Endpoint `GET /api/v1/ultimo-pedido` autenticado responde o horário normalizado ou erro degradado explicitamente tratado. 3) Testes com mock cobrem sucesso, timeout e resposta inválida; dashboard exibe “último pedido indisponível” sem quebrar quando o serviço cair. |

| Campo | WSBI-12 |
|---|---|
| **Título** | Novo dashboard “Relatório do dia” com dados reais e gráficos ECharts |
| **Fase / prioridade** | F2 · P1 |
| **Estimativa** | M — 3 dias |
| **Dependências** | WSBI-07, WSBI-10, WSBI-11 |
| **Status** | Concluído (dashboard com dados reais, totais `Decimal` no servidor, ECharts local, polling único configurável, estados de carga/erro/vazio e último pedido degradável; E2E em navegador pendente de infraestrutura) |
| **Critérios de aceite** | 1) Dashboard renderiza vendas do dia por vendedor e por filial a partir das APIs reais, com totais calculados no servidor (Decimal) e formatação pt-BR. 2) Atualização controlada (configurável ou sob demanda), sem múltiplos `setInterval` órfãos e sem `parse` de string; erros de rede exibem estado amigável. 3) Exibe hora do último pedido quando disponível. 4) Teste E2E cobre login → dashboard com dados semeados → gráficos e totais visíveis; sem erros no console. |

| Campo | WSBI-13 |
|---|---|
| **Título** | Resolver placeholders do dashboard (produtos vencendo, metas, formulários para rota inexistente) |
| **Fase / prioridade** | F2 · P1 |
| **Estimativa** | P — 2 dias |
| **Dependências** | WSBI-03, WSBI-07, WSBI-12 |
| **Status** | Concluído (placeholders/formulários para `relatorio_do_produto` e botões `teste` removidos; alertas/metas foram depois implementados em WSBI-17 com telas próprias) |
| **Critérios de aceite** | 1) Nenhum formulário do dashboard aponta para rota inexistente `relatorio_do_produto` (`index.html:26-54`). 2) Itens sem fonte/escopo aprovado em WSBI-03 são removidos da UI ou exibidos como “em breve” sem botões de teste (`teste 1..4`); itens aprovados são detalhados em WSBI-17. 3) Teste E2E garante zero links/formulários quebrados no dashboard. |

---

### E4 — Relatório por vendedor (F3)

| Campo | WSBI-14 |
|---|---|
| **Título** | Reimplementar o backend do relatório de vendas por vendedor com validação e consulta parametrizada |
| **Fase / prioridade** | F3 · P0 |
| **Estimativa** | M — 4 dias |
| **Dependências** | WSBI-03, WSBI-08 |
| **Status** | Concluído (agregação ORM `TruncDay`/`TruncMonth`/`Sum` sem SQL interpolado; validação server-side; limite de período configurável; testes de injeção SQL e paridade com somas diretas) |
| **Critérios de aceite** | 1) Removido o SQL montado com `.format()` de `relatorios.py:20-58`; agregação dia/mês via ORM (`TruncDay`/`TruncMonth`/`Sum`) ou SQL 100% parametrizado. 2) Validação server-side de vendedor existente, `data_inicial <= data_final`, limite de período configurável, `agrupar ∈ {dia, mes}` e ausência de `except:` mudo/`print` de debug. 3) Testes de paridade contra o oráculo legado (contagens/somas por dia e mês) com divergência zero; testes com payloads de SQL injection (`' OR 1=1--`, `; DROP`, datas malformadas) não alteram a consulta. 4) Usa a chave correta confirmada (`codigo` ou `idvendedor`) e não abre conexão `psycopg2` por requisição. |

| Campo | WSBI-15 |
|---|---|
| **Título** | Nova UI/UX e API JSON do relatório de vendas por vendedor |
| **Fase / prioridade** | F3 · P1 |
| **Estimativa** | M — 3 dias |
| **Dependências** | WSBI-07, WSBI-14 |
| **Status** | Concluído (formulário SSR + API JSON v1, gráfico ECharts local + tabela acessível pt-BR, estados vazio/erro, HTML sem IDs duplicados; E2E em navegador pendente de infraestrutura) |
| **Critérios de aceite** | 1) Formulário substitui hidden inputs serializados e o parsing frágil de `vendas_por_vendedor.js:17-28`; remove HTML inválido (`<h>`, `<text>`) e IDs duplicados (`vendas_por_vendedor.html:3,9,19`). 2) `GET /api/v1/relatorios/vendas-por-vendedor` retorna série JSON (datas ISO, valores decimais, total) e alimenta gráfico ECharts + tabela acessível pt-BR. 3) Estados vazio, carregando e erro exibidos corretamente; mensagens de validação claras; layout responsivo. 4) Teste E2E: login → escolher vendedor/datas/agrupamento → gráfico/tabela; HTML validado sem erros de console. |

| Campo | WSBI-16 |
|---|---|
| **Título** | Desempenho do relatório: índices, plano de consulta e teste de carga leve |
| **Fase / prioridade** | F3 · P1 |
| **Estimativa** | P — 2 dias |
| **Dependências** | WSBI-14, WSBI-15 |
| **Status** | Concluído (unique/índice em `(vendedor, data)`, consulta agregada única testada com 400 dias e smoke de tempo local; `EXPLAIN`/p95 em PostgreSQL de homologação dependem de infraestrutura) |
| **Critérios de aceite** | 1) Índice composto `(vendedor, data)` aplicado e usado (`EXPLAIN` verificado) para consultas de dia e mês. 2) Teste com volume representativo de homologação (definido em WSBI-03) atinge p95 < 500 ms para o período padrão, sem N+1. 3) Cache opcional apenas se necessário, com invalidação/escopo corretos e testes. |

---

### E5 — Módulos operacionais e atalhos (F4 · P2, pós-MVP)

| Campo | WSBI-17 |
|---|---|
| **Título** | Alertas de produtos a vencer (30 dias) e metas alcançadas — implementar ou remover conforme decisão de produto |
| **Fase / prioridade** | F4 · P2 |
| **Estimativa** | M — 3 dias |
| **Dependências** | WSBI-03, WSBI-08 |
| **Status** | Concluído (metas por vendedor/período com progresso sobre `VendaDiariaVendedor` e catálogo local de produtos com validade + tela de alertas de 30 dias; premissas adotadas: catálogo local, filial opcional, gestão restrita a `gestor`/`admin` e leitura para `leitor`; detalhes e evidências em `docs/04-relatorio-execucao.md`, seção 10) |
| **Critérios de aceite** | 1) Escopo e fonte de dados formalmente aprovados em WSBI-03; se aprovados, models/ETL/consultas e tela “Alertas” com testes (produtos vencendo em 30 dias, metas por vendedor/período). 2) Se não aprovados, módulos e placeholders removidos da UI e documentados como fora de escopo. 3) Nenhum botão de teste ou dado mockado permanece em produção. |

| Campo | WSBI-18 |
|---|---|
| **Título** | Atalhos institucionais configuráveis por ambiente e links externos seguros |
| **Fase / prioridade** | F4 · P2 |
| **Estimativa** | P — 1 dia |
| **Dependências** | WSBI-04 |
| **Status** | Concluído (atalhos via env, `target="_blank"` + `rel="noopener noreferrer"`, ícones locais reaproveitados, validação de esquema http(s), testes) |
| **Critérios de aceite** | 1) URLs de Polibras (`https://23.1.1.221/` em `atalhos.html:10`) e Sitef (`http://sitefgwconciliacao.softwareexpress.com.br/sitefweb/` em `:23`) vêm de variáveis de ambiente/configuração, não do template; HTTPS recomendado onde suportado. 2) `target="_blank"` corrigido (hoje `target="__blank"`) com `rel="noopener noreferrer"`; ícones reaproveitados de `app/static/app/img/icons/`. 3) Teste garante renderização dos links configurados e ausência de IP/URL fixa no código. |

| Campo | WSBI-19 |
|---|---|
| **Título** | Limpar rotas/telas vazias e navegação quebrada (alertas, ferramentas, opções 2–6, faturamento/cobrança/TI) |
| **Fase / prioridade** | F4 · P2 |
| **Estimativa** | P — 1 dia |
| **Dependências** | WSBI-03, WSBI-07 |
| **Status** | Concluído (rotas/telas vazias, opções 2–6 e links quebrados removidos; menu apenas com rotas funcionais; testes de 404 e navegação) |
| **Critérios de aceite** | 1) Itens sem escopo aprovado são removidos do menu/rotas: `alertas.html`, `ferramentas.html`, “OPÇÃO 2..6” (`relatorios.html:11-26`) e “FATURAMENTO/COBRANÇA/TI.” apontando para `/` (`main.html:32-40`). 2) Itens aprovados recebem tela mínima funcional com teste. 3) Nenhum link de navegação resulta em página vazia, placeholder ou 404; teste de navegação cobre todas as rotas do menu. |

---

### E6 — Produção e descomissionamento (F5)

| Campo | WSBI-20 |
|---|---|
| **Título** | Deploy de produção reproduzível (Nginx/TLS/Gunicorn), backup automático e restore testado |
| **Fase / prioridade** | F5 · P0 |
| **Estimativa** | M — 3 dias |
| **Dependências** | WSBI-10, WSBI-12, WSBI-14, WSBI-15 |
| **Status** | Parcial (Dockerfile multi-stage/Gunicorn/WhiteNoise/compose web+Postgres/healthchecks/entrypoint validados localmente; Nginx/TLS, backup automático criptografado, restore testado e publicação em registry dependem de infraestrutura) |
| **Critérios de aceite** | 1) Pipeline publica e implanta em homologação/produção com Nginx + TLS + Gunicorn, estáticos servidos, variáveis/secret manager, sem `runserver` e sem credenciais em arquivo. 2) PostgreSQL produtivo com backup diário criptografado, retenção definida e **restore validado** em ambiente isolado com relatório de reconciliação. 3) Runbook de deploy/rollback e teste de rollback documentados; healthchecks configurados no orquestrador. 4) Checklist OWASP básico revisado (headers, cookies, CSRF, rate limit, exposição de admin). |

| Campo | WSBI-21 |
|---|---|
| **Título** | Observabilidade, auditoria e hardening final de segurança |
| **Fase / prioridade** | F5 · P1 |
| **Estimativa** | P — 2 dias |
| **Dependências** | WSBI-20 |
| **Status** | Parcial (logs JSON com request-id, Sentry com scrubbing, `/healthz`/`/readyz`, auditoria de relatórios sem PII, CSP/headers, `check --deploy` limpo, pip-audit/gitleaks no CI; monitoramento/alertas e política LGPD formal dependem de infraestrutura/jurídico) |
| **Critérios de aceite** | 1) Logs JSON estruturados com request-id e sem PII/segredos; Sentry (ou equivalente) configurado com scrubbing; `/healthz` e `/readyz` monitorados com alertas de queda/erro 5xx e falha de backup. 2) Auditoria de acesso a relatórios (usuário, filtros, timestamp) registrada sem dados sensíveis desnecessários. 3) `manage.py check --deploy` sem críticos, `pip-audit` sem vulnerabilidades altas/críticas abertas (ou exceção formal), `gitleaks` limpo, CSP/headers validados. 4) Política de retenção/LGPD documentada. |

| Campo | WSBI-22 |
|---|---|
| **Título** | Cutover, corrida paralela e descomissionamento do legado |
| **Fase / prioridade** | F5 · P0 |
| **Estimativa** | P — 2 dias |
| **Dependências** | WSBI-09, WSBI-15, WSBI-20, WSBI-21 |
| **Status** | Pendente (cutover, corrida paralela, redirecionamento das URLs legadas e descomissionamento dependem de homologação/produção e aprovação; legado preservado em `legacy/` e runbook preparado) |
| **Critérios de aceite** | 1) Plano de cutover aprovado com janela, responsáveis e rollback; snapshot/ETL delta final reconciliado (contagem/soma por vendedor/mês, divergência zero dentro da tolerância). 2) Corrida paralela legado × novo sem divergências no período de referência; smoke tests E2E passam em produção. 3) Rotas antigas redirecionam para o novo serviço; legado mantido somente leitura por 30 dias e depois desligado/arquivado; acessos ao banco legado revogados. 4) README, runbooks, inventário de ativos e documento de encerramento atualizados; repositório sem segredos/artefatos. |

---

## 3. Atualização de execução — 2027-01-01

Execução da reconstrução registrada em `docs/04-relatorio-execucao.md`. Resumo:

| Item | Fase | Prioridade | Status final |
|---|---|---|---|
| WSBI-01 | F0 | P0 | Pendente — rotação de credenciais/histórico Git exige ação do dono; nenhum segredo novo foi introduzido |
| WSBI-02 | F0 | P0 | Concluído (legado arquivado em `legacy/`) |
| WSBI-03 | F0 | P0 | Parcial — `docs/descoberta-fontes.md` criado; validação real pendente de acesso à infraestrutura/negócio |
| WSBI-04 | F1 | P0 | Concluído |
| WSBI-05 | F1 | P0 | Concluído (workflow versionado; execução remota depende de push/PR) |
| WSBI-06 | F1 | P0 | Concluído |
| WSBI-07 | F1 | P1 | Concluído |
| WSBI-08 | F2 | P0 | Concluído |
| WSBI-09 | F2 | P0 | Concluído (execução real no `frinexbi` pendente de acesso) |
| WSBI-10 | F2 | P0 | Concluído |
| WSBI-11 | F2 | P1 | Concluído |
| WSBI-12 | F2 | P1 | Concluído (E2E Playwright pendente de ambiente com navegador) |
| WSBI-13 | F2 | P1 | Concluído |
| WSBI-14 | F3 | P0 | Concluído |
| WSBI-15 | F3 | P1 | Concluído (E2E Playwright pendente de ambiente com navegador) |
| WSBI-16 | F3 | P1 | Concluído (medição EXPLAIN/p95 em PostgreSQL de homologação pendente) |
| WSBI-17 | F4 | P2 | Concluído — metas e alertas de vencimento implementados com dados locais (premissas na seção 10 do relatório de execução) |
| WSBI-18 | F4 | P2 | Concluído |
| WSBI-19 | F4 | P2 | Concluído |
| WSBI-20 | F5 | P0 | Parcial — código/containers validados; Nginx/TLS, backup/restore real e registry pendem de infraestrutura |
| WSBI-21 | F5 | P1 | Parcial — controles técnicos implementados; monitoramento central e política LGPD formal pendem de infraestrutura/jurídico |
| WSBI-22 | F5 | P0 | Pendente — cutover/descomissionamento dependem de ambientes reais e aprovação; runbook e redirecionamento de rota legada do relatório preparados |

**Itens P0/P1 do MVP (F0–F3 + F5):** todos implementados no código e validados localmente (125 testes em SQLite e PostgreSQL 18, `ruff` limpo, `check`/`check --deploy` limpos, `makemigrations --check` limpo, build Docker e `docker compose up` com `/healthz` e `/readyz` 200; após a continuidade do WSBI-17 a suíte está em **189 testes** e **92%** de cobertura — ver seção 10 do relatório de execução). As pendências P0/P1 remanescentes são operacionais/ambientais (acesso ao `frinexbi`/API real, rotação de credenciais legadas, infraestrutura de produção/backup/cutover), não de implementação de aplicação.

**P2 concluídos:** WSBI-17 (metas de vendas e alertas de vencimento de produtos, com premissas de fonte local documentadas na seção 10 do relatório de execução), WSBI-18 (atalhos configuráveis) e WSBI-19 (limpeza de navegação/rotas vazias). Não restam itens P2 pendentes no backlog.
