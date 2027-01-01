# 01 — Plano de melhoria / reconstrução do WS-BI

- **Data:** 2027-01-01
- **Base:** diagnóstico em `docs/00-diagnostico.md`
- **Objetivo:** modernizar o WS-BI com segurança, dados confiáveis e operação sustentável, preservando o domínio e a experiência útil do painel.

---

## 1. Decisão recomendada: reconstruir (evoluir o domínio, não o código)

**Recomendação: reescrever o serviço (“reconstrução greenfield com paridade funcional”), reaproveitando domínio, regras de agregação, identidade visual e licença.**

### 1.1 Justificativa

| Critério | Evoluir o legado (Django 3.1 + patches) | Reescrever (Django 5.2 LTS + PostgreSQL) |
|---|---|---|
| Volume de código útil | ~130 linhas de lógica Python real, parte insegura/quebrada; 47 `.pyc` versionados | Superfície pequena: 2 telas reais + 1 relatório = reimplementação rápida |
| Segurança | Exigiria trocar SQL raw formatado, credenciais, settings, auth, CORS, frontend e modelo — quase tudo | Nasce com auth obrigatória, ORM parametrizado, segredos fora do código e dependências suportadas |
| Modelo de dados | Corrigir SQLite×PostgreSQL, FK, Float→Decimal, datas, grão exige migração de qualquer forma | Define schema correto desde o início + ETL reconciliado |
| Frontend | Bootstrap CSS 4.1.3 com JS 3.3.5, jQuery/Google Charts, HTML inválido, parser frágil (`vendas_por_vendedor.js:17-28`) | Templates limpos + HTMX + ECharts local, sem libs obsoletas |
| Testes | Zero testes; teria que criar toda a base antes de refatorar | Testes escritos junto com os módulos, com oráculo do SQL legado para paridade |
| Prazo e custo | Alto retrabalho para manter compatibilidade com código descartável | Menor custo total; ROI maior em 3–4 meses |
| Dependências | Django 3.1 e Python 3.6/3.9 sem patches; upgrade forçado de qualquer modo | Django 5.2 LTS, Python 3.13/3.14, PostgreSQL atual — suporte até 2028+ |

**Critério de exceção:** se a descoberta (F0) revelar regras de negócio relevantes escondidas em código não lido ou integração crítica sem documentação, o plano pode absorver essas regras pontualmente no novo serviço; não é motivo para manter o código legado em produção.

O que será preservado: rotas principais e fluxo de navegação (com redirecionamentos), nomes de domínio (`Vendedor`, vendas por dia/vendedor/filial), semântica de agregação dia/mês (`DATE_TRUNC`), atalhos operacionais, paleta/ícones e a licença MIT.

---

## 2. Arquitetura alvo

### 2.1 Visão geral

Monólito modular Django (sem SPA e sem microserviços, adequado ao porte), com renderização no servidor, API JSON versionada para os gráficos e integrações, e PostgreSQL como fonte única de verdade.

```
Navegador (Bootstrap 5.3 + HTMX 2 + ECharts 5 local)
        │ HTTPS
        ▼
Nginx (TLS, estáticos, headers de segurança, reverse proxy)
        │ HTTP interno
        ▼
Django 5.2 LTS + Gunicorn (Python 3.13/3.14)
├── core/            settings por ambiente, healthz/readyz, logging
├── accounts/        autenticação, grupos/RBAC, admin restrito
├── vendas/          models, services de agregação, management commands (ETL)
├── relatorios/      views SSR + API JSON v1 (dia-por-vendedor, dia-por-filial, vendas-por-vendedor)
├── integracoes/     cliente HTTP último pedido (timeout/retry/fallback), URLs de atalhos via env
└── observabilidade  logs JSON, Sentry, métricas Prometheus (opcional), auditoria
        │ psycopg 3 (pooling)
        ▼
PostgreSQL alvo (16/17/18 suportado)  ── backup automático + teste de restore
        ▲
        │ ETL idempotente (somente leitura no legado)
Legado `frinexbi` (somente leitura durante migração)
```

Componentes externos: API de último pedido (hoje `https://localhost:8920/api/ultimo_pedido`, a confirmar em F0) acessada **pelo backend** via cliente configurável; portais Polibras/Sitef tratados como links configuráveis por ambiente (não hardcoded).

### 2.2 Stack sugerida (versões estáveis vigentes em 2027-01-01; fixar no lockfile na F1)

| Camada | Escolha | Observação |
|---|---|---|
| Linguagem | Python 3.13 ou 3.14 | Não usar 3.6/3.9 do legado; validar wheels de todas as libs no primeiro dia da F1 |
| Framework | Django 5.2 LTS | Suporte estendido até 2028; `django.contrib.auth`, admin, ORM |
| Banco | PostgreSQL 16/17/18 (preferir 17) | Transações, `NUMERIC`, `DATE`, constraints, índices; réplica somente leitura opcional |
| Driver | `psycopg` 3.x | Conexão via `DATABASE_URL`/variáveis de ambiente |
| Servidor WSGI | Gunicorn (versão estável vigente) atrás de Nginx | Sem `runserver` em produção |
| Frontend | Django Templates + HTMX 2.x + Apache ECharts 5.x (vendorizado localmente) + Bootstrap 5.3 | Elimina jQuery/Google Charts/Bootstrap 3–4 misturados; sem CDN obrigatório |
| Configuração | variáveis de ambiente (`django-environ` ou leitura explícita de `os.environ`) | `.env.example` sem valores reais; nenhuma credencial no git |
| Qualidade | `ruff` (lint+format), `pytest` + `pytest-django`, `coverage`, `pip-audit`, `bandit` (ou equivalente), `gitleaks` | Gates no GitHub Actions |
| Observabilidade | Logging JSON para stdout, Sentry (erros), `/healthz` e `/readyz`; `django-prometheus` opcional | Request-id correlacionando Nginx→Django |
| Deploy | Docker multi-stage + docker-compose (dev) / Nginx + Gunicorn (prod) | CI/CD em GitHub Actions; backup e restore testados |
| E2E | Playwright (smoke de login, dashboard e relatório) | Poucos testes, alto valor |

### 2.3 Modelo de dados alvo

Ajustes em relação ao legado (`app/models.py:4-12`), sujeitos à confirmação da F0:

- **`vendedor`**
  - `id` (BigAutoField, PK)
  - `codigo` (IntegerField, **unique**, not null) — chave natural vinda do legado (`Vendedor.codigo`)
  - `nome` (CharField 250, not null)
  - `email` (EmailField, blank=True, null=True) — normalizado/trim; era `CharField` com `blank="true"`
  - `ativo` (BooleanField, default=True)
  - `legado_id` (IntegerField, unique, null=True) — rastreabilidade opcional do `idvendedor`
  - `criado_em` / `atualizado_em` (DateTimeField auto)
- **`filial`** (se confirmada a persistência de vendas por filial)
  - `id`, `codigo` (unique), `nome`, `ativo`, timestamps
- **`venda_diaria_vendedor`** (ou nome legado `venda_por_dia_por_vendedor`)
  - `id` (BigAutoField)
  - `vendedor` (**ForeignKey** `PROTECT`/`RESTRICT`, not null) — substitui `vendedor_idvendedor IntegerField`
  - `data` (**DateField**, not null, índice) — data de negócio (fuso `America/Sao_Paulo`; confirmar)
  - `valor` (**DecimalField max_digits=14, decimal_places=2**, not null) — substitui `FloatField`
  - `criado_em` / `atualizado_em`
  - `UniqueConstraint(vendedor, data)` **se o grão confirmado for 1 linha/vendedor/dia**; caso contrário, manter id de origem e documentar a regra de deduplicação
  - `Index(vendedor, data)` e constraint de sanidade (`valor` numérico; permitir negativo apenas se devoluções fizerem parte da regra — a confirmar)
- **`venda_diaria_filial`** (se confirmado que vendas por filial têm fonte persistida): mesma estrutura com FK para `filial`.
- **`alerta_produto` / `meta`**: não modelar agora; escopo e fonte na F4 após decisão de produto (WSBI-03/WSBI-17).
- Consultas de agregação via ORM (`TruncDay`, `TruncMonth`, `Sum`) ou SQL parametrizado quando necessário; **proibido interpolar entrada em SQL**. Valores monetários sempre em `Decimal`, arredondamento `ROUND_HALF_UP` na apresentação/ETL.
- Migrações Django versionadas; `migrate` validado em banco vazio no CI; `makemigrations --check` como gate.
- Banco de aplicação separado do `frinexbi` legado; ETL lê o legado com usuário **somente leitura**.

### 2.4 Contratos de API e telas

- `GET /` — dashboard autenticado (vendas do dia por vendedor e filial; último pedido; atalhos).
- `GET /relatorios` — menu apenas com relatórios existentes.
- `GET /relatorios/vendas-por-vendedor` — formulário validado (vendedor, período, agrupamento `dia|mes`).
- `GET /api/v1/vendas/dia-por-vendedor?data=YYYY-MM-DD` → `{ "data": "...", "total": "1234.56", "itens": [{"vendedor_codigo": 1, "vendedor_nome": "...", "valor": "..."}] }`.
- `GET /api/v1/vendas/dia-por-filial?data=YYYY-MM-DD` → estrutura análoga com `filial_codigo`/`filial_nome`.
- `GET /api/v1/ultimo-pedido` → proxy do serviço externo com timeout/retry e resposta degradada (`503`/`null` + aviso na UI) quando indisponível.
- `GET /api/v1/relatorios/vendas-por-vendedor?vendedor=<codigo>&data_inicial=YYYY-MM-DD&data_final=YYYY-MM-DD&agrupar=dia|mes` → série `{rotulo_iso/data, valor, total}`; usado pelo gráfico e por testes de paridade.
- `POST /relatorios/vendas-por-vendedor` (formulário HTMX/SSR) com validação server-side (datas válidas, `data_inicial <= data_final`, período máximo configurável, vendedor existente, agrupamento permitido, mensagens de erro claras).
- `GET /atalhos` — links e URLs de ambiente vindos de configuração; `target="_blank"` + `rel="noopener noreferrer"`.
- Todas as rotas, exceto `/login` e `/healthz`, exigem autenticação; `/admin/` restrito a superusuário; respostas de erro sem stacktrace.
- Datas sempre em ISO-8601 na API; formatação pt-BR na camada de apresentação.

### 2.5 Autenticação, autorização e privacidade

- Django auth com sessão segura: cookies `Secure`/`HttpOnly`/`SameSite=Lax`, CSRF ativo em todo POST, `SECURE_HSTS_*`, `SECURE_SSL_REDIRECT`, `X-Content-Type-Options`, `Referrer-Policy`, CSP básica.
- Grupos iniciais: `leitor` (dashboard/relatórios), `gestor` (mesmas telas + futuras exportações/configurações), `admin` (admin Django e configuração). **A confirmar** na F0 se há SSO corporativo (AD/OIDC); se houver, integrar via `django-allauth`/middleware OIDC na F1–F2.
- `SECRET_KEY`, credenciais e URLs sensíveis via variáveis de ambiente/secret manager; nada em repositório ou imagens.
- Rate limit no login (ex.: `django-axes` ou equivalente no Nginx) e registro de auditoria de acessos/consultas sensíveis (quem acessou relatório, quando, filtros).
- Dados pessoais (nome/e-mail de vendedores) tratados conforme LGPD: minimização, acesso autenticado, política de retenção e logs sem PII desnecessária.

### 2.6 Observabilidade e operação

- Logs JSON no stdout com timestamp, nível, request-id, rota, status e duração; sem senha/token/PII em log.
- Sentry para exceções não tratadas (com scrubbing); métricas Prometheus opcionais (latência, erros 5xx, consultas).
- `/healthz` (processo vivo) e `/readyz` (conectividade com PostgreSQL).
- Backup diário do PostgreSQL com retenção acordada, criptografia e **teste de restore documentado**; monitoramento de falha de backup.
- Runbooks: deploy, rollback, rotação de segredo, restauração, descomissionamento.

---

## 3. Fases de execução

Legenda de esforço: dias de 1 desenvolvedor full-time; P ≤ 2 dias, M = 3–5 dias, G > 5 dias. Total nominal: **56 dias** (~11–12 semanas); com contingência de 20%: **~67 dias**. MVP crítico (F0–F3 + F5) = **51 dias**; F4 pode ocorrer em paralelo ou após o MVP conforme decisão de produto.

### F0 — Contenção, descoberta e higiene (6 dias / ~1,5 semana)

**Escopo:** eliminar exposição ativa de credenciais/dados, congelar entendimento do legado e confirmar fontes de dados.

- Rotacionar **imediatamente** senha do PostgreSQL exposta em `relatorios.py:27,48` e `docs/dados.txt:1-4`, `SECRET_KEY` de `wsbi/settings.py:12` e qualquer credencial derivada; verificar acessos recentes.
- Remover segredos da árvore e do histórico Git (ex.: `git filter-repo`/BFG) com aval do dono do repositório; substituir `docs/dados.txt` por exemplo sem segredo; avaliar tornar o repositório privado e remover screenshots internos (`docs/antigo.jpeg`, `sistema.jpg`, `docs/model-*.png`).
- Aplicar mitigação mínima no legado enquanto estiver exposto: desligar `DEBUG`, restringir `ALLOWED_HOSTS`, remover `CORS_ORIGIN_ALLOW_ALL`, proteger com autenticação básica/rede, ou tirá-lo do ar se não houver uso ativo.
- Higiene Git: criar `.gitignore`, remover do versionamento os 47 `.pyc`, `mydatabase` vazio, `app/views/__init__` (renomear/remover), `docs/diagram.mwb` incorreto; preservar `docs/diagram.mwb.bak` como referência histórica fora do código.
- Descoberta técnica (WSBI-03): acessar o PostgreSQL `frinexbi` com usuário somente leitura, inspecionar schema real/views/volume/usuários; validar grão e tipos de `vendedor` e `app_venda_por_dia_por_vendedor`; localizar fonte de vendas por filial, API `:8920`, módulos de alertas/metas e SSO; documentar em `docs/descoberta-fontes.md`.
- Definir matriz de paridade de relatórios (consultas SQL legadas como oráculo) e ambiente de homologação do novo serviço.

**Entregas:** credenciais rotacionadas; histórico limpo; repositório higienizado; documento de descoberta assinado; baseline de paridade.
**Critérios de aceite verificáveis:**
1. `grep` no working tree e no histórico (ferramenta tipo gitleaks) não encontra senha/`SECRET_KEY` do legado.
2. Credencial antiga não autentica mais no PostgreSQL.
3. `git ls-files` não contém `.pyc`, `mydatabase`, `docs/dados.txt` com segredo nem `docs/diagram.mwb` incorreto.
4. `docs/descoberta-fontes.md` responde as 10 questões abertas da seção 6 (ou marca “fora de escopo” com responsável).
5. Consultas de referência legadas documentadas com contagem e soma por vendedor/mês para validação futura.

### F1 — Fundação da nova aplicação (10 dias / 2 semanas)

**Escopo:** criar o novo projeto Django 5.2 LTS + PostgreSQL com configuração segura, CI, autenticação e layout base.

- Scaffold modular (`core`, `accounts`, `vendas`, `relatorios`, `integracoes`), settings por ambiente, `.env.example`, Dockerfile multi-stage e docker-compose (app + Postgres local).
- CI GitHub Actions: `ruff`, `pytest`, `coverage` (mínimo inicial configurável, alvo ≥80% em módulos de negócio), `python manage.py check --deploy`, `pip-audit`, `makemigrations --check`, build da imagem.
- Autenticação/RBAC inicial, login/logout, admin restrito, proteção global de rotas; templates base pt-BR com Bootstrap 5.3/HTMX/ECharts locais (sem CDN obrigatório), layout responsivo e acessível.
- Endpoints `/healthz` e `/readyz`, logging JSON, esqueleto de tratamento de erros (404/500 sem stacktrace) e pipeline de deploy para homologação.

**Critérios de aceite:**
1. `docker compose up` sobe app + PostgreSQL em ambiente limpo e `/healthz` retorna 200.
2. Pipeline CI verde em PR; falhas em lint, teste, migração pendente ou vulnerabilidade alta detectada bloqueiam merge.
3. Rota de negócio qualquer sem sessão redireciona para `/login`; `/admin/` exige superusuário.
4. `python manage.py check --deploy` sem alertas críticos com `DJANGO_DEBUG=false`.
5. Nenhum segredo ou URL interna em código/config versionada; `.env.example` apenas com placeholders.

### F2 — Dados, ETL reconciliado e dashboards reais (19 dias / ~4 semanas)

**Escopo:** substituir modelos e APIs hardcoded por dados reais com modelo correto, migrar o legado de forma reconciliada e entregar o dashboard.

- Models/migrations alvo (`vendedor`, `venda_diaria_vendedor`, `filial`/`venda_diaria_filial` conforme F0), constraints, índices e testes de integridade.
- Management command de ETL idempotente (dry-run + execução), lendo `frinexbi` somente leitura: normalização de `codigo`/`nome`/`email`, mapeamento `vendedor_idvendedor`→FK, `Float`→`Decimal(14,2)` com arredondamento e log de divergências > 0,01, tratamento de órfãos/duplicados, data local; relatório de reconciliação (contagem, soma por vendedor/mês, período, duplicidades).
- Serviços/endpoints reais: `/api/v1/vendas/dia-por-vendedor`, `/api/v1/vendas/dia-por-filial` (fonte confirmada; se não houver dado real de filial, exibir estado “fonte não configurada” em vez de constante), `/api/v1/relatorios/vendas-por-vendedor`.
- Dashboard novo com gráficos ECharts, totais calculados no servidor (Decimal), polling configurável ou atualização sob demanda (sem `setInterval` descontrolado), estados de carregamento/erro/vazio; remover placeholders sem rota (`relatorio_do_produto`) ou substituí-los por estado explícito “em breve” (sem formulários 404).
- Integração último pedido via backend (cliente HTTP com timeout/retry/fallback, URL configurável) e endpoint proxy; UI mostra “indisponível” sem quebrar o dashboard.

**Critérios de aceite:**
1. `makemigrations --check` limpo; migrations aplicam em banco vazio; testes cobrem FK, unicidade e `NUMERIC` (sem `Float` em dinheiro).
2. ETL em dry-run e execução gera relatório de reconciliação com **0 divergências de contagem/soma** acima de R$ 0,01 (ou divergências documentadas e aceitas); segunda execução não duplica linhas (idempotência).
3. Nenhuma constante de negócio nas APIs; testes com fixture retornam valores esperados e consultas batem com o oráculo legado para o período de referência.
4. Dashboard funciona com dados migrados em homologação; gráficos renderizam com ECharts local; falha da API de último pedido exibe aviso e não gera erro 500.
5. Nenhuma URL `http://localhost` ou IP interno nos arquivos estáticos; URLs vêm de configuração/rotas relativas.

### F3 — Relatório de vendas por vendedor seguro e usável (9 dias / ~2 semanas)

**Escopo:** reimplementar o relatório com validação, consultas parametrizadas, paridade e UX correta.

- Consulta agregada por dia/mês via ORM/`TruncDate`/`TruncMonth`/`Sum` (ou SQL 100% parametrizado se necessário), com índice composto `(vendedor, data)`; validar `codigo` vs `id` conforme F0 e usar a chave correta.
- Formulário server-side + HTMX: select de vendedores ativos do banco, validação de datas (`data_inicial <= data_final`), limite máximo de período (ex.: 366 dias, configurável), agrupamento restrito a `dia|mes`, mensagens de erro; remover hidden inputs com string serializada e parsing por `split`/`replace` (`vendas_por_vendedor.js:17-28`).
- Gráfico de linha com ECharts, rótulos corretos (ISO no contrato, pt-BR na tela), tabela acessível com valores e total; opcional export CSV (somente se aprovado).
- Testes de paridade com o SQL legado: mesmos totais por vendedor/mês/dia no período de referência; testes de injeção SQL com payloads em `codigorca`, datas e agrupamento; testes de permissão; testes E2E do formulário ao gráfico.

**Critérios de aceite:**
1. Nenhuma interpolação de entrada em SQL; testes com payloads de injeção não alteram a consulta e retornam erro de validação/lista vazia segura.
2. Requisição inválida (campos ausentes, datas invertidas, código inexistente, agrupamento inválido) retorna erro tratado (4xx/ mensagem), nunca `except:` mudo ou 500.
3. Totais do novo relatório batem com o orálogo legado em 100% dos casos de teste de paridade (dia e mês).
4. E2E: login → seleção de vendedor/período/agrupamento → gráfico e tabela renderizam sem erros de console; HTML sem IDs duplicados ou tags inválidas.
5. Consulta ao período de referência responde dentro do alvo acordado (ex.: p95 < 500 ms com volume de homologação).

### F4 — Módulos operacionais e atalhos (5 dias / 1 semana; P2, após decisão de escopo)

**Escopo:** decidir e, se aprovado, implementar os módulos que hoje são placeholders, ou removê-los da navegação.

- Atalhos (`/atalhos`): URLs Polibras/Sitef via variáveis de ambiente/config por ambiente, `target="_blank"` com `rel="noopener noreferrer"`, teste de renderização; ícones reaproveitados.
- Alertas de vencimento de produtos (30 dias) e Metas: somente se fonte de dados e regra forem confirmadas em F0; caso contrário, remover cards/formulários e registrar backlog futuro.
- `Alertas` e `Ferramentas`: implementar conteúdo mínimo útil se houver requisito; senão remover rotas/telas vazias e links do menu.
- Navegação: remover ou implementar “Faturamento”, “Cobrança”, “TI.” (`main.html:32-40`) e “OPÇÃO 2..6” (`relatorios.html:11-26`).

**Critérios de aceite:**
1. Nenhum link de menu leva a página vazia, rota 404 ou placeholder de teste.
2. URLs institucionais configuráveis por ambiente, sem IP interno hardcoded; links abrem em nova aba com `noopener noreferrer`.
3. Escopo de alertas/metas formalmente registrado (implementado com testes ou removido da UI com aprovação do PO).

### F5 — Produção, observabilidade e descomissionamento (7 dias / ~1,5 semana)

**Escopo:** colocar o novo serviço em produção com segurança, validar operação e desligar o legado.

- Ambiente produtivo: Nginx + TLS + Gunicorn, estáticos, variáveis/secret manager, PostgreSQL gerenciado/instância dedicada com backup automático e teste de restore; configuração de domínio/subdomínio.
- Observabilidade: logs JSON centralizados, Sentry, `/healthz`/`/readyz`, alertas de erro 5xx e falha de backup; revisão de segurança (headers, CSP, cookies, CSRF, rate limit, `pip-audit` limpo ou exceções documentadas).
- Cutover: janela acordada, snapshot final/ETL delta, reconciliação final, smoke tests, redirecionamento das URLs legadas, legado em modo somente leitura por 30 dias para rollback, depois desligamento e arquivamento.
- Documentação: README atualizado, runbooks (deploy, rollback, restore, rotação de segredo), inventário de ativos, plano de resposta a incidentes.

**Critérios de aceite:**
1. Deploy reproduzível em produção/homologação via pipeline; rollback testado e documentado.
2. Restore de backup validado em ambiente isolado com dados reconciliados.
3. Monitoramento detecta queda/erro 5xx; `check --deploy` sem críticos; varredura de segredos e dependências sem achados altos em aberto.
4. Aceite formal dos usuários-chave comparando dashboard e relatório com o legado; zero divergência de dados no período de paralelo.
5. Legado desligado após a janela de 30 dias; documentação e ativos atualizados.

---

## 4. Estratégia de migração de dados e do legado

1. **Preservar e higienizar:** antes de qualquer migração, rotacionar credenciais e limpar o histórico Git (F0). Fazer backup lógico do `frinexbi` (dump/`pg_dump`) em local seguro com acesso restrito.
2. **Conectar somente leitura:** criar usuário dedicado `wsbi_etl_ro` com `SELECT` apenas nas tabelas/views necessárias; conexão via variável de ambiente, nunca no código.
3. **Mapear e validar (F0):** obter schema real com `information_schema`/`\d`; comparar com `docs/diagram.mwb.bak`; documentar tipo de `data`, grão, duplicidades, órfãos, nulos, valores negativos e a relação `codigo`×`idvendedor`.
4. **ETL idempotente (F2):**
   - `vendedor`: deduplicar por `codigo` (se houver conflito, relatório de exceção e decisão manual); normalizar nome/email; manter `legado_id`.
   - `venda_por_dia_por_vendedor`: converter `valor` para `Decimal(14,2)` (arredondamento half-up; registrar diferenças > 0,01); converter data para data local `America/Sao_Paulo` (confirmar regra); resolver FK via mapa `idvendedor`→novo id; separar registros órfãos/inválidos em relatório.
   - Filial: se houver tabela/view, mapear de forma análoga; se a fonte for ERP externo, criar adaptador/ETL próprio somente após definição da F0 (não inventar dados).
5. **Reconciliação obrigatória:** comparar contagens, `SUM(valor)` por vendedor e mês, mínimo/máximo de data e amostras de linhas entre legado e alvo; meta de divergência zero (tolerância contábil definida com o negócio, ex.: R$ 0,01). Arquivar relatório de reconciliação como evidência de aceite.
6. **Corrida paralela:** manter legado como referência somente leitura e novo serviço em homologação com os mesmos dados; comparar respostas de dashboard e relatório (dia/mês) usando testes de paridade com o SQL legado como oráculo (`DATE_TRUNC('month'/'day')`).
7. **Cutover e rollback:** janela de manutenção curta; ETL delta final; smoke tests; redirecionar rotas; manter legado somente leitura por 30 dias; rollback = restaurar redirecionamento + snapshot anterior; após janela, desligar e arquivar.
8. **Descarte de resíduos:** remover do legado `docs/dados.txt` com segredo, `.pyc`, banco SQLite vazio, imagens internas e `docs/diagram.mwb` incorreto; manter `LICENSE` MIT e um `docs/legado/` opcional com o diagrama `.bak` e nota histórica.

---

## 5. Estratégia de testes e qualidade

| Nível | Ferramentas | Cobertura mínima / foco |
|---|---|---|
| Unitário | `pytest`, `pytest-django` | Serviços de agregação dia/mês e totais, arredondamento `Decimal`, validação de formulário/período, mapeamento ETL, cliente de integração com timeout/erro |
| Integração | PostgreSQL no CI (service container) | Migrações do zero, constraints (FK, unique, not null), queries reais, ETL idempotente e reconciliação |
| Segurança | Testes específicos + `bandit`/`pip-audit`/`gitleaks` | Payloads SQLi em todos os parâmetros, rotas sem login negadas, CSRF, headers, segredos |
| Contrato/paridade | Fixtures/consultas SQL legadas | Dashboard e relatório equivalentes ao oráculo no período de referência (contagem/soma/rótulos) |
| E2E | Playwright | Login, dashboard com dados semeantes, relatório dia/mês, erro de validação, atalhos |
| Performance | Teste leve com volume de homologação | p95 do relatório dentro do alvo; sem N+1; índices usados (`EXPLAIN`) |

**Gates de qualidade:** cobertura ≥ 80% em `vendas/`, `relatorios/` e `integracoes/`; `ruff` sem erros; `check --deploy` sem críticos; `makemigrations --check`; `pip-audit` sem vulnerabilidade alta/crítica aberta; revisão de código obrigatória; Dependabot/Renovate ativo; backups com teste mensal documentado.

---

## 6. Riscos e mitigações

| Risco | Prob. | Impacto | Mitigação |
|---|---|---|---|
| Credenciais já expostas (código, docs, histórico Git, repositório possivelmente público) | Alta | Crítico | Rotacionar imediatamente na F0; auditar acessos; limpar histórico; considerar tornar repo privado |
| Fonte de vendas por filial inexistente/documentada só no ERP | Média | Alto | WSBI-03 na F0; se não houver dado, exibir estado “não configurado” em vez de dados falsos; não bloquear MVP |
| Divergência de dados na migração (arredondamento Float→Decimal, fuso, duplicidades, `codigo`×`id`) | Média | Alto | ETL com dry-run, relatório de reconciliação, oráculo legado, corrida paralela e rollback |
| API `último_pedido` instável/desconhecida (URL local, TLS) | Alta | Médio | Descobrir contrato na F0; cliente backend com timeout/retry/fallback; UI degrada sem quebrar |
| Escopo crescer com módulos placeholders (alertas/metas/ferramentas) | Alta | Médio | F4 P2 separada; gate de decisão de produto; MVP = F0–F3 + F5 |
| Resistência/estranhamento de usuários pelo novo layout | Baixa | Médio | Reaproveitar identidade visual e fluxos; validação com usuários-chave na F2/F3; manual curto |
| Dependências e stack desatualizadas reaparecerem | Média | Médio | Lockfile, Renovate/Dependabot, `pip-audit` no CI, política de atualização trimestral |
| Perda de conhecimento (projeto de 2021, autor único) | Média | Médio | Documento de descoberta, ADRs curtos, runbooks, código e testes autoexplicativos |
| LGPD/privacidade de dados de vendedores e vendas | Média | Alto | Auth obrigatória, RBAC, minimização, logs sem PII, política de retenção, revisão jurídica |
| Indisponibilidade na janela de cutover | Baixa | Alto | Janela acordada, smoke tests, legado somente leitura 30 dias, rollback documentado |

---

## 7. Roadmap resumido

| Semana | Fase | Marco / resultado |
|---|---|---|
| 1 | F0 | Credenciais rotacionadas, histórico limpo, fontes documentadas, baseline de paridade |
| 2–3 | F1 | Novo serviço no ar em homologação, CI verde, login/RBAC e layout base |
| 4–7 | F2 | Modelo correto, ETL reconciliado, dashboard com dados reais e integração último pedido |
| 8–9 | F3 | Relatório por vendedor validado/parametrizado com paridade comprovada |
| 10 | F4 (opcional/P2) | Atalhos configuráveis e decisão sobre alertas/metas/ferramentas |
| 11–12 | F5 | Produção, observabilidade, backups testados, cutover e desligamento do legado |
| +30 dias | — | Janela de rollback (legado somente leitura) e descomissionamento definitivo |

**Esforço total:** 56 dias nominais (~67 dias com buffer de 20%), aproximadamente **3 meses para 1 desenvolvedor** ou **6–7 semanas com 2 desenvolvedores** (F2 e F3 parcialmente paralelizáveis após F1).

---

## 8. Questões abertas e decisões pendentes

| # | Decisão / questão | Necessária até | Responsável sugerido |
|---|---|---|---|
| 1 | Origem real das vendas por filial (tabela/view no `frinexbi`, ERP ou API) e modelo de filial | F0 / WSBI-03 | Negócio + TI Frinex |
| 2 | Grão e semântica da tabela de vendas (`valor` bruto/líquido/devoluções; uma linha por vendedor/dia?; data local) | F0 / WSBI-03 | Negócio + DBA |
| 3 | `codigo` do vendedor é igual a `idvendedor`? Regra de deduplicação se houver códigos repetidos | F0 / WSBI-03 | TI Frinex |
| 4 | Dono e contrato da API `https://localhost:8920/api/ultimo_pedido` (autenticação, TLS, SLA) | F0 / WSBI-03 | TI Frinex |
| 5 | Escopo de alertas de vencimento, metas, ferramentas, faturamento, cobrança e TI | F0 (decisão de produto; implementação F4) | Product owner / diretoria |
| 6 | Perfis de usuário, SSO/AD corporativo e restrição por filial/loja | F1 / WSBI-06 | TI + RH/gestores |
| 7 | Versão/instância do PostgreSQL alvo, política de backup/retenção e ambiente de homologação | F1 / WSBI-04 | Infraestrutura |
| 8 | Necessidade de exportação CSV/PDF e retenção de relatórios | F3 / WSBI-15 | Negócio |
| 9 | Licença MIT e visibilidade do repositório (público x privado) para dados internos | F0 / WSBI-01 | Walter Silva |
| 10 | Requisitos LGPD: base legal, retenção e mascaramento de dados de vendedores | F0 / F1 | Jurídico/DPO + TI |
| 11 | Manter URL/rota antiga com redirecionamento ou permitir novo path? | F5 / WSBI-22 | TI + usuários |
| 12 | Escolha final de biblioteca de gráficos (ECharts recomendado x Chart.js) e necessidade de tema claro/escuro | F1 / WSBI-07 | Produto + dev |
