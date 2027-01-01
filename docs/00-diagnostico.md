# 00 — Diagnóstico técnico do WS-BI

- **Data:** 2027-01-01
- **Repositório:** `/home/wsi/repositorios/github/WS-BI` (`WalterSilva5/WS-BI`, branch `master`)
- **Último commit:** `295e2d9` (2021-05-09) — “delete LICENSE.txt”
- **Histórico:** 5 commits entre 2021-05-01 e 2021-05-09
- **Natureza:** painel de Business Intelligence (Django + templates + Google Charts) do ecossistema **Frinex** (icones Polibras/Sitef, base `frinexbi`; o diretório/host de aplicação do legado em `iniciarServidor.sh:1` coincide com a credencial de banco exposta — valor não reproduzido aqui)
- **Escopo deste documento:** diagnóstico somente leitura; nenhum código-fonte foi alterado.

---

## 1. Resumo executivo

O WS-BI é um protótipo/MVP pequeno (~500 linhas de código próprio relevante) de um painel web de BI para acompanhar **vendas do dia por vendedor e por filial** e gerar um **relatório de vendas por vendedor por período (dia/mês)**. A maior parte do valor funcional está concentrada em duas telas; as demais (“Alertas”, “Ferramentas”, opções 2–6 de relatórios, cards de vencimento e metas) são placeholders vazios ou apontam para rotas inexistentes.

O código tem problemas graves de segurança e confiabilidade: **SQL injection** no relatório, **credenciais de banco e SECRET_KEY hardcoded**, **`DEBUG=True` com `ALLOWED_HOSTS=['*']`**, **ausência total de autenticação/autorização**, APIs retornando **dados fixos de teste** e uso híbrido/inconsistente de **SQLite (vazio) + PostgreSQL**. Dependências estão em versões EOL (Django 3.1, Python 3.6/3.9), não há testes (`app/tests.py` é só boilerplate), não há CI/CD nem configuração de produção, e o repositório versiona 47 arquivos `.pyc`, um banco SQLite vazio e uma senha em texto plano em `docs/dados.txt`.

Pelos critérios técnicos, o custo de “evoluir o legado” é próximo ou maior que o de reconstruir: quase não há código reaproveitável com segurança, a superfície funcional real é pequena e bem compreendida, e o modelo de dados precisa ser corrigido (FK real, `Decimal` para dinheiro, fonte única de verdade). A recomendação detalhada em `01-plano-de-melhoria.md` é **reconstruir** o serviço com reaproveitamento do domínio, das regras de agregação e da identidade visual.

---

## 2. Visão geral, domínio e integração externa

### 2.1 O que o sistema faz

1. **Dashboard inicial (`/`) — “RELATÓRIO DO DIA”**
   - Gráfico de colunas “Vendas por vendedor” e total vendido.
   - Gráfico de colunas “Vendas por filial” e total.
   - Blocos “Produtos com vencimento nos próximos 30 dias” e “Metas alcançadas” com botões de teste.
   - Tentativa de exibir “hora do último pedido” (elemento de destino ausente no HTML).
2. **Relatórios (`/relatorios`)**
   - Menu com “Vendas por vendedor” ativo e cinco botões “OPÇÃO 2..6” sem ação.
3. **Relatório Vendas por Vendedor (`/relatorios/vendas_por_vendedor`)**
   - Formulário: vendedor (select), período (`data_inicial`, `data_final`), agrupamento (`dia`/`mes`).
   - Consulta SQL direta ao PostgreSQL `frinexbi` e gráfico de linha com o resultado.
4. **Atalhos (`/atalhos`)**
   - Links externos fixos para Polibras (`https://23.1.1.221/`) e portal Sitef (`http://sitefgwconciliacao.softwareexpress.com.br/sitefweb/`).
5. **Telas vazias:** `/alertas`, `/ferramentas` (apenas título).
6. **Admin Django (`/admin/`)** habilitado, sem modelos registrados (`app/admin.py:1-3`).

### 2.2 Integração com o ecossistema externo

- **PostgreSQL `frinexbi`**: usado apenas no relatório via `psycopg2` e credenciais fixas em `app/views/viewsTelas/relatorios.py:26-27,47-48`; a mesma conexão está documentada em `docs/dados.txt:1-4`.
- **API de último pedido**: chamada direta do navegador para `https://localhost:8920/api/ultimo_pedido` em `app/static/app/js/index/buscar_horario_do_ultimo_pedido.js:2`. O endpoint **não existe neste repositório**; é um serviço externo a confirmar.
- **Links operacionais**: Polibras em rede interna (IP privado `23.1.1.221`) e portal Sitef; sem configuração por ambiente.
- **Dependências do ecossistema:** `cx-Oracle==8.1.0` e `iniciarServidor.sh:1` apontam para `ORACLE_HOME` 11.2.0 XE, sugerindo integração Oracle/Frinex em outro sistema ou intenção não implementada — não há import de `cx_Oracle` no código.

---

## 3. Inventário funcional

### 3.1 Rotas e telas

| Rota | View | Template | Função real | Observações |
|---|---|---|---|---|
| `/` | `app/views/viewsTelas/index.py:4-5` | `app/templates/index.html` | Dashboard do dia | Gráficos alimentados por APIs com dados fixos |
| `/relatorios` | `app/views/viewsTelas/relatorios.py:8-9` | `app/templates/relatorios/relatorios.html` | Menu de relatórios | Só 1 link ativo; opções 2–6 inertes (`relatorios.html:11-26`) |
| `/relatorios/vendas_por_vendedor` | `app/views/viewsTelas/relatorios.py:12-66` | `app/templates/relatorios/vendas_por_vendedor.html` | Relatório por vendedor/período | GET lista vendedores via ORM; POST executa SQL raw no PostgreSQL |
| `/alertas` | `app/views/viewsTelas/alertas.py:4-5` | `app/templates/alertas.html` | Placeholder | Apenas título |
| `/ferramentas` | `app/views/viewsTelas/ferramentas.py:4-5` | `app/templates/ferramentas.html` | Placeholder | Apenas título |
| `/atalhos` | `app/views/viewsTelas/atalhos.py:4-5` | `app/templates/atalhos.html` | Links externos | URLs fixas; `target="__blank"` |
| `/admin/` | `django.contrib.admin` | — | Admin Django | Nenhum model registrado |

Definição das rotas em `app/urls.py:8-27` e `wsbi/urls.py:4-7`. Não há rota para `relatorio_do_produto`, embora os formulários do dashboard postem para ela (`index.html:26,29,32,35,43,46,49,52`).

### 3.2 Endpoints/APIs expostos

| Método/Rota | Implementação | Comportamento |
|---|---|---|
| `GET /api/api_vendas_do_dia_por_vendedor` | `app/views/viewsApi/api_vendas_do_dia_por_vendedor.py:7-15` | Retorna **dados fixos** `[['teste1',15512],['teste2',512312]]` via `buscarVendas()` |
| `GET /api/api_vendas_do_dia_por_filial` | `app/views/viewsApi/api_vendas_do_dia_por_filial.py:6-15` | Retorna **dados fixos** `{'filial1':100512,'filial2':80252}` e define cabeçalhos CORS manualmente (`:10-13`) |
| `POST /relatorios/vendas_por_vendedor` | `app/views/viewsTelas/relatorios.py:12-66` | Consulta o PostgreSQL com SQL montado via `.format()` |
| `GET https://localhost:8920/api/ultimo_pedido` | Fora do repositório (`buscar_horario_do_ultimo_pedido.js:2`) | Consumido pelo JS do dashboard; destino sem elemento correspondente no template |

### 3.3 Modelos de dados (Django)

`app/models.py:4-12` e migração `app/migrations/0001_initial.py`:

| Modelo | Campo | Tipo Django | Observações |
|---|---|---|---|
| `Vendedor` | `id` | AutoField (implícito) | PK |
| | `nome` | `CharField(250)` | `:5` |
| | `email` | `CharField(250, blank="true")` | `:6` — string truthy em vez de booleano; deveria ser `EmailField` |
| | `codigo` | `IntegerField` | `:7` — sem `unique` |
| `Venda_por_dia_por_vendedor` | `id` | AutoField (implícito) | PK |
| | `data` | `DateTimeField` | `:10` — diagrama `.bak` indica `DATE` |
| | `valor` | `FloatField` | `:11` — ponto flutuante para dinheiro |
| | `vendedor_idvendedor` | `IntegerField` | `:12` — inteiro solto, **sem ForeignKey/constraint** |

Tabela gerada pelo Django: `app_venda_por_dia_por_vendedor`, que é justamente a tabela referenciada no SQL raw do relatório (`relatorios.py:21,41`). Porém o ORM usa SQLite `mydatabase` (`wsbi/settings.py:67-72`), enquanto o relatório usa PostgreSQL `frinexbi` via `psycopg2` — **dois bancos desconectados**.

### 3.4 Fluxos principais

1. **Carregamento do dashboard:** `index.html:58-61` carrega `slide.js`, `buscar_horario_do_ultimo_pedido.js`, `gerar_grafico_venda_do_dia_por_vendedor.js` e `gerar_grafico_venda_do_dia_por_filial.js`. Cada script de gráfico faz `$.getJSON('http://localhost/api/...')` a cada 120 s e desenha com Google Charts. O script de último pedido consulta `https://localhost:8920` a cada 120 s, mas `#hora_do_ultimo_pedido` não existe no HTML (referência comentada em `buscar_horario_do_ultimo_pedido.js:18-19`).
2. **Relatório por vendedor:** GET carrega `Vendedor.objects.all().values()` do SQLite (`relatorios.py:13`) e renderiza o select com `value="{{vendedor.codigo}}"` (`vendas_por_vendedor.html:11`). No POST, lê `request.POST["codigorca"]`, `"agrupar"`, `"data_inicial"`, `"data_final"` (`relatorios.py:16-25,38-46`), executa SQL no PostgreSQL `frinexbi`, formata rótulos por fatiamento de string (`:34,55`), guarda a lista serializada em hidden input (`vendas_por_vendedor.html:30`) e o JS `vendas_por_vendedor.js:17-28` remove colchetes/vírgulas com `split` para montar o gráfico.
3. **Atalhos:** links estáticos em `atalhos.html:8-31`.

---

## 4. Inventário técnico

### 4.1 Stack e versões

| Camada | Tecnologia | Versão / evidência |
|---|---|---|
| Linguagem | Python | `Pipfile:18` declara 3.9; `iniciarServidor.sh:1` executa `python3.6`; `.pyc` versionados de 3.6/3.7/3.8 |
| Framework web | Django | `requirements.txt:4` = 3.1.6; `Pipfile:13` / `Pipfile.lock` = 3.1.7 (divergência) |
| Banco ORM | SQLite | `wsbi/settings.py:67-72`, arquivo `mydatabase` (0 bytes, versionado) |
| Banco do relatório | PostgreSQL | `psycopg2==2.8.6` (`requirements.txt:9`), conexão hardcoded em `relatorios.py:26-27,47-48` |
| Driver Oracle | cx-Oracle | `requirements.txt:3` e `Pipfile:12` = 8.1.0; **sem uso no código** |
| CORS | django-cors-headers | 3.7.0; `django-cors-middleware==1.5.0` no `Pipfile:9` sem uso |
| Frontend | Bootstrap CSS 4.1.3 + Bootstrap JS 3.3.5 | `bootstrap.min.css` vs `bootstrap.min.js` (versões incompatíveis) |
| Frontend | jQuery 3.5.1 | `app/static/app/js/jquery.js` |
| Frontend | Google Charts loader | `app/static/app/js/googlecharts.js` (loader local que baixa módulos do `gstatic.com`) |
| Outras libs | openpyxl 3.0.6, et-xmlfile 1.0.1, jdcal 1.4.1, autopep8 1.5.4, pycodestyle 2.6.0, toml 0.10.2 | `requirements.txt:2,6-8,10,13` — sem import no código |
| Formato `requirements.txt` | UTF-16 LE com CRLF | `file requirements.txt`; linha 1 contém BOM |

### 4.2 Estrutura e tamanho

```
WS-BI/
├── manage.py, Pipfile, Pipfile.lock, requirements.txt, README.MD, LICENSE
├── iniciarServidor.{sh,bat}, mydatabase (0 bytes), sistema.jpg, WSBI.ico
├── wsbi/            (settings, urls, wsgi, asgi)
├── app/
│   ├── models.py, admin.py, apps.py, tests.py, urls.py, migrations/
│   ├── templates/   (main, index, atalhos, alertas, ferramentas, relatorios/*)
│   ├── static/app/  (css, fonts, img/icons, js — libs vendorizadas + 5 JS próprios)
│   └── views/       (viewApi.py, viewTelas.py, viewsApi/*, viewsTelas/*)
└── docs/            (dados.txt, diagram.mwb, diagram.mwb.bak, antigo.jpeg, model-1..3.png)
```

Métricas aproximadas (excluindo `.git` e bibliotecas minificadas):

- **Arquivos versionados:** 118 (`git ls-files`), dos quais **47 são `.pyc`** de `__pycache__`.
- **Python:** ~379 linhas (inclui `manage.py`, `wsbi/*`, settings com 111 linhas, migrations e views; lógica de aplicação real ≈ 130 linhas).
- **Templates HTML:** 217 linhas em 7 arquivos.
- **JavaScript próprio:** 183 linhas em 5 arquivos.
- **CSS próprio:** 34 linhas (`style.css`); Bootstrap/jQuery/fontes são vendorizados.
- **Assets:** `sistema.jpg` (132 KB), `WSBI.ico` (41 KB), fontes FontAwesome/Glyphicons (~600 KB) e 3 screenshots genéricos em `docs/`.

### 4.3 Git e documentação existente

- Histórico mínimo: `35b6e96` (commit inicial com 117 arquivos), `099b711`, `31bf2bf`, `80855d3`, `295e2d9`. Sem tags, sem PRs/CI no repositório.
- **Sem `.gitignore`**: `.pyc`, `__pycache__`, `mydatabase`, `docs/dados.txt` e imagens estão versionados. Há `.pyc` de módulos antigos que não existem mais (`porFilial`, `porVendedor`, `ultimoPedido`, `urlsApi`, `urlsTelas` em `app/views/__pycache__` e `app/views/viewsApi/__pycache__`).
- `LICENSE`: MIT (2021, Walter Pereira Da Silva).
- `README.MD:1-9`: instruções mínimas e com erro (`http://loocalhost`); só cita `.bat`, não documenta banco, PostgreSQL, variáveis de ambiente nem configuração.
- **`docs/diagram.mwb`** (2021-03-09): não corresponde ao WS-BI — contém schema de oficina/veículos (`veiculo`, `oleo`, `servico`, `abastecimento`, `servico_efetuado`, `troca_de_oleo`). É um arquivo enganoso/errôneo no local.
- **`docs/diagram.mwb.bak`**: contém o schema esperado do BI em MySQL Workbench: `vendedor` (`idvendedor` PK, `nome` varchar 250, `codigo` int, `email` varchar 250 e uma coluna espúria `vendedorcol` varchar 45) e `venda_por_dia_por_vendedor` (`idvenda_por_dia_por_vendedor` PK, `valor` float, `data` **date**, `vendedor_idvendedor` int NOT NULL com FK `fk_venda_por_dia_por_vendedor_vendedor`).
- **`docs/dados.txt:1-4`**: documenta host/tipo, usuário, senha e database do PostgreSQL em texto plano (credencial **não reproduzida aqui** por política de segurança).
- **`docs/model-1.png`, `model-2.png`, `model-3.png`**: telas genéricas de templates de dashboard (“Dashiboard”, “Xtreme”, “Corona”), sem relação com o WS-BI.
- **`docs/antigo.jpeg`**: screenshot de versão anterior em `23.11.247:8000` mostrando “VENDAS DO DIA POR VENDEDOR” (vendedores 1–5), “VENDAS DO DIA POR FILIAL”, “STATUS DO PEDIDO” e “HORA DO ÚLTIMO PEDIDO”.
- **`sistema.jpg`**: screenshot da versão atual demonstrando exatamente os dados fixos “teste1/teste2” e valores de exemplo.

---

## 5. Dívidas técnicas e riscos de segurança

Severidade: **Crítica** (explorável/perda de dados/credencial exposta), **Alta** (quebra funcional/operacional relevante), **Média** (manutenibilidade/risco latente), **Baixa** (higiene/estilo).

### 5.1 Críticas

| # | Problema | Evidência | Impacto |
|---|---|---|---|
| C1 | **SQL injection no relatório**: entradas POST concatenadas via `.format()` direto na query | `app/views/viewsTelas/relatorios.py:25` e `:46` (campos `codigorca`, `data_inicial`, `data_final`) | Leitura/execução arbitrária no PostgreSQL; endpoint sem autenticação |
| C2 | **Credenciais de banco hardcoded** no código e em arquivo versionado | `relatorios.py:27` e `:48`; `docs/dados.txt:1-4`; ambos no histórico do git (`35b6e96`) | Credencial comprometida (repositório público no GitHub); acesso direto ao `frinexbi` |
| C3 | **SECRET_KEY fixa** no repositório | `wsbi/settings.py:12` | Forja de sessões/assinaturas; comprometida |
| C4 | **Sem autenticação/autorização** em nenhuma tela ou API | `app/urls.py:8-27`; `wsbi/settings.py:33-42` apenas instala middleware, sem `login_required` | Dados financeiros e nomes/e-mails de vendedores expostos a qualquer visitante; `/admin/` público |
| C5 | **Dados de produção ausentes/hardcoded**: endpoints retornam constantes de teste | `api_vendas_do_dia_por_vendedor.py:8-15`; `api_vendas_do_dia_por_filial.py:8-15` | Dashboard não reflete a operação; risco de decisão sobre dados falsos |

### 5.2 Altas

| # | Problema | Evidência | Impacto |
|---|---|---|---|
| A1 | **`DEBUG=True` e `ALLOWED_HOSTS=['*']`** | `wsbi/settings.py:15,17` | Páginas de erro com traceback/config; Host header poisoning |
| A2 | **CORS totalmente aberto** (`CORS_ORIGIN_ALLOW_ALL=True` e cabeçalhos manuais `*`) | `wsbi/settings.py:18`; `api_vendas_do_dia_por_filial.py:10-13` | Exposição cross-origin; configuração duplicada/contraditória |
| A3 | **Banco híbrido e divergente**: ORM lê SQLite vazio (`mydatabase`), relatório lê PostgreSQL via SQL raw; schema do model difere do diagrama `.bak` e da tabela real | `settings.py:67-72`; `relatorios.py:13,26-27`; `models.py:9-12` vs `docs/diagram.mwb.bak`; `mydatabase` com 0 bytes | Select de vendedores vazio em instalação limpa; relatório depende de banco não gerenciado pelo Django; drift de schema |
| A4 | **`except:` nu engole qualquer erro** e imprime mensagem de debug | `relatorios.py:63-64`; também `print(valores)` em `:57` | Falhas de SQL/conexão/validação passam como sucesso com dados vazios; vazamento de log |
| A5 | **Dependências EOL**: Django 3.1 (fim de suporte em 2021), Python 3.6/3.9, jQuery 3.5.1, Bootstrap 3/4 misturado, psycopg2 2.8.6, cx-Oracle 8.1.0 | `requirements.txt:1-13`; `Pipfile:7-13`; versões em `jquery.js`, `bootstrap.min.*` | Sem patches de segurança; incompatibilidade com ecossistema atual |
| A6 | **Deploy improvisado e inseguro**: `runserver 0.0.0.0:80`, sem Gunicorn/Nginx/TLS, caminho e Python 3.6 fixos, `ORACLE_HOME` 11g XE sem uso | `iniciarServidor.sh:1`; `iniciarServidor.bat:1` | Servidor de desenvolvimento exposto na rede; não escala; reprodutibilidade nula |
| A7 | **Zero testes e zero CI** | `app/tests.py:1-3` (só comentário); nenhum workflow/config | Refatorações e correções sem rede de segurança; regressões silenciosas |
| A8 | **Dados fixos no frontend/URLs fixas**: `http://localhost/api/...`, `https://localhost:8920`, IP interno `23.1.1.221`, URL Sitef `http://` | `gerar_grafico_venda_do_dia_por_vendedor.js:2`; `..._por_filial.js:2`; `buscar_horario_do_ultimo_pedido.js:2`; `atalhos.html:10,23` | Quebra fora da máquina local; mixed content; dependência de ambiente não configurável |

### 5.3 Médias

| # | Problema | Evidência | Impacto |
|---|---|---|---|
| M1 | **Modelagem de dados inadequada**: `FloatField` para dinheiro; FK como `IntegerField` sem constraint nem índice; `data` como `DateTimeField` para data de negócio; `codigo` sem `unique`; `email` `CharField` com `blank="true"` (string) | `app/models.py:6-12`; `app/migrations/0001_initial.py:19-20,28` | Erros de arredondamento, órfãos, duplicidade de vendedor, ambiguidade de fuso/data |
| M2 | **Possível bug de chave vendedor**: select envia `vendedor.codigo`, mas SQL filtra `vendedor_idvendedor = codigorca` (diagrama indica FK para `idvendedor`) | `vendas_por_vendedor.html:11`; `relatorios.py:22,42`; `diagram.mwb.bak` | Se `codigo != idvendedor`, relatório retorna vazio/dados errados |
| M3 | **Validação inexistente**: acesso direto a `request.POST["..."]` sem checagem de presença/formato; `agrupar` só compara `=="mes"`, qualquer outro valor cai no ramo diário; sem limite de intervalo | `relatorios.py:16-25,38-46` | `KeyError`/erro 500 engolido, consultas caras, resultados inesperados |
| M4 | **Conexão/cursor por requisição sem pooling, timeout ou `finally`** | `relatorios.py:26-36,47-58` | Esgotamento de conexões, vazamento em exceção, latência |
| M5 | **Configuração Django frágil**: `DIRS` relativo (`"app/templates"`), `STATIC_URL = "static/"` sem barra inicial, `TIME_ZONE='UTC'` com UI pt-BR, `LANGUAGE_CODE='en-us'`, `CommonMiddleware` duplicado e `CorsMiddleware` no fim | `wsbi/settings.py:41-42,49,97-99,110` | Estáticos quebrados em rotas aninhadas; horários de venda deslocados; CORS pode não atuar como esperado |
| M6 | **Dependências e ambientes divergentes**: `requirements.txt` (UTF-16, 13 pacotes) ≠ `Pipfile` (7 pacotes) ≠ `Pipfile.lock`; `psycopg2` só no requirements; pacotes não usados; `django-cors-middleware` só no Pipfile | `requirements.txt`; `Pipfile:6-13`; `Pipfile.lock` | Build não reproduzível; vulnerabilidades não rastreadas; confusão de instalação |
| M7 | **Frontend legado**: Bootstrap CSS 4.1.3 com JS 3.3.5; JS com variáveis globais implícitas, `setInterval` sem cleanup, parser de string frágil (`split('[')`, `split(']')`, `split(',')`), HTML inválido (`<h>`, `<text>`), `id` duplicado (`id="vendedor "`), tags de abertura/fechamento incorretas | `bootstrap.min.css`/`bootstrap.min.js`; `vendas_por_vendedor.js:17-28`; `index.html:8,24,41`; `vendas_por_vendedor.html:3,9,19` | Quebra de layout/JS, manutenção difícil, acessibilidade ruim |
| M8 | **Dados sensíveis/LGPD sem controle**: nomes/e-mails de vendedores e valores de vendas sem autorização, auditoria ou retenção; screenshots internos versionados | `models.py:4-7`; `atalhos.html:10`; `docs/antigo.jpeg`, `sistema.jpg` | Exposição de dados pessoais/financeiros e de topologia interna |
| M9 | **Histórico Git poluído com segredo e artefatos**: senha em `docs/dados.txt` desde o commit inicial; 47 `.pyc`; `mydatabase` vazio; `docs/diagram.mwb` errado | `git show 35b6e96`; `git ls-files` | Segredo recuperável mesmo após remoção simples; ruído e confusão |

### 5.4 Baixas

| # | Problema | Evidência |
|---|---|---|
| B1 | Imports não usados (`render`, `HttpResponse`) e `app/views/__init__` sem extensão `.py` | `relatorios.py:1,4`; `index.py:1-3`; `app/views/__init__` |
| B2 | Assets sem uso (FontAwesome, Glyphicons), `docs/model-1..3.png` genéricos | `app/static/app/fonts/`; `docs/` |
| B3 | Nav com botões “FATURAMENTO”, “COBRANÇA” e “TI.” apontando para `/`; `<button>` dentro de `<a>` | `main.html:18-40` |
| B4 | `target="__blank"` (nome de janela, não `_blank`) e links externos sem `rel="noopener noreferrer"` | `atalhos.html:11,24` |
| B5 | README com erro de digitação e instruções incompletas | `README.MD:4-7` |
| B6 | `admin.py` sem registro de modelos; `apps.py` mínimo | `app/admin.py:1-3`; `app/apps.py:1-5` |

---

## 6. Qualidade de dados e modelagem

1. **Valor monetário em `FloatField`** (`models.py:11`; `migrations/0001_initial.py:19` e `.bak` como `FLOAT`) — somas com arredondamento binário e formatação no cliente. Deveria ser `DECIMAL/NUMERIC` com escala fixa.
2. **Relacionamento sem integridade referencial**: `vendedor_idvendedor` é `IntegerField` (`models.py:12`), sem `ForeignKey`, sem índice no Django, sem `ON DELETE`. O diagrama `.bak` mostra FK, mas o código Django não a representa.
3. **Cardinalidade/grão indefinidos**: não há `unique_together` em (`vendedor`, `data`), nem coluna de filial. A tabela de vendas por filial não existe — o endpoint é constante hardcoded. O grão (uma linha por vendedor/dia ou múltiplas vendas) está **a confirmar**.
4. **Data/tempo**: model usa `DateTimeField` (`models.py:10`) enquanto o diagrama `.bak` e o SQL (`To_date`, `DATE_TRUNC`) tratam como data; `TIME_ZONE='UTC'` (`settings.py:99`) pode deslocar o dia de venda no horário de Brasília. Rótulos do gráfico são extraídos por fatiamento de `str(timestamp)` (`relatorios.py:34,55`), frágil a mudança de driver/formato.
5. **Duplicidade de vendedor**: `codigo` sem `unique` (`models.py:7`), permitindo dois vendedores com mesmo código; o formulário usa `codigo` como chave de filtro (`vendas_por_vendedor.html:11`), enquanto a FK lógica é `idvendedor`.
6. **Dois bancos, duas verdades**: SQLite `mydatabase` (vazio, 0 bytes) para o ORM e PostgreSQL `frinexbi` para o relatório. Não há migrations aplicadas ao PostgreSQL nem ETL documentado.
7. **Documentação de schema contraditória**: `docs/diagram.mwb` é de outro domínio (oficina); `docs/diagram.mwb.bak` tem o schema do BI mas com coluna espúria `vendedorcol` e sem `AUTO_INCREMENT`/índices explícitos.

---

## 7. Testes

- `app/tests.py:1-3` contém apenas `from django.test import TestCase` e comentário; **zero testes**.
- Sem pytest/coverage configurados, sem fixtures, sem testes de migração, sem testes de API, sem CI.
- `mydatabase` vazio indica que nem o fluxo `migrate`/seed foi versionado.
- Consequência: SQL injection, campos ausentes, falha de conexão, gráficos com dados vazios e incompatibilidade Bootstrap/jQuery passam despercebidos.

---

## 8. Build, execução e deploy

- **Instalação:** `README.MD:4` sugere `pip install -r requirements.txt`; o arquivo está em **UTF-16 LE com CRLF** (`requirements.txt:1`), e divergente do `Pipfile`/`Pipfile.lock`.
- **Execução:** `iniciarServidor.bat:1` e `iniciarServidor.sh:1` rodam `python manage.py runserver 0.0.0.0:80` (servidor de desenvolvimento, porta privilegiada). O `.sh` fixa diretório `/home/<usuario>/aplicativos/frinexbi`, `python3.6` e `ORACLE_HOME=/usr/lib/oracle/product/11.2.0/xe` — nada disso é parametrizado e o Oracle não é usado no código.
- **Banco:** SQLite relativo `mydatabase` (`settings.py:69-70`) depende do diretório corrente; o relatório exige um PostgreSQL externo `frinexbi` acessível em `localhost` (`relatorios.py:27,48`).
- **Estáticos:** `STATIC_ROOT` em `staticfiles/` (`settings.py:111`) não é gerado no repositório; não há WhiteNoise/Nginx.
- **Produção:** sem Gunicorn/uWSGI, Dockerfile, docker-compose, `.env.example`, healthcheck, backup, logging estruturado ou pipeline CI/CD.

---

## 9. Código morto, duplicado e artefatos estranhos

- Páginas vazias: `alertas.html`, `ferramentas.html`.
- Opções 2–6 de relatórios sem ação (`relatorios.html:11-26`).
- Botões “Faturamento”, “Cobrança”, “TI.” apontando para `/` (`main.html:32-40`).
- Placeholders “Produtos com vencimento nos próximos 30 dias” e “Metas alcançadas”: formulários apontando para `relatorio_do_produto`, rota inexistente (`index.html:24-55`).
- `slide.js` anima containers com 4 botões “teste 1..4” apenas; lógica de rolagem duvidosa (`atual > scrollTop`).
- `buscar_horario_do_ultimo_pedido.js` roda a cada 120 s chamando API externa, mas o elemento `#hora_do_ultimo_pedido` está apenas comentado (`:18-19`).
- 47 `.pyc` versionados, incluindo módulos antigos inexistentes (`porFilial`, `porVendedor`, `ultimoPedido`, `urlsApi`, `urlsTelas`).
- `docs/diagram.mwb` (schema de veículos/óleo) e `docs/model-1..3.png` (dashboards genéricos) não pertencem ao projeto.
- Dependências sem uso: `cx-Oracle`, `openpyxl`, `et-xmlfile`, `jdcal`, `autopep8`, `pycodestyle`, `toml`, `django-cors-middleware`; imports `render`/`HttpResponse` não usados.
- `bootstrap.min.js` (v3.3.5) carregado junto com CSS v4.1.3; FontAwesome/Glyphicons sem referência em templates.

---

## 10. O que vale a pena reaproveitar

| Item | Reaproveitamento |
|---|---|
| Domínio e escopo funcional | Dashboard do dia (vendas por vendedor e filial), relatório por vendedor com período e agrupamento dia/mês, atalhos operacionais |
| Regra de agregação do relatório | Semântica de `DATE_TRUNC('month'/'day')` e soma por vendedor (`relatorios.py:20-25,38-46`) como **oráculo de paridade** para os testes da nova implementação |
| Entidades | `Vendedor` e `Venda_por_dia_por_vendedor` como base do modelo alvo, corrigindo tipos, FK, unicidade e índices |
| Identidade visual / UX | Estrutura do dashboard e paleta/ícones Polibras e Sitef (`app/static/app/img/icons/`) como referência; telas `sistema.jpg` e `docs/antigo.jpeg` documentam a intenção original |
| Licença | MIT (`LICENSE`) |
| Documentos | `docs/diagram.mwb.bak` como pista do schema relacional (após validação contra o banco real); `docs/dados.txt` apenas como evidência de configuração a ser eliminada |

Observação: o código em si tem pouco valor de reaproveimento direto — é mais seguro reimplementar as consultas, validações, autenticação e frontend na stack alvo do que adaptar os arquivos atuais.

---

## 11. Pontos a confirmar (não verificáveis neste repositório)

1. **Origem real das vendas por filial**: existe tabela/view no `frinexbi` ou no ERP Frinex? O endpoint atual é constante (`api_vendas_do_dia_por_filial.py:8`).
2. **Cardinalidade e semântica da tabela de vendas**: uma linha por vendedor/dia ou múltiplas? `valor` é líquido/bruto, inclui devoluções? A coluna `data` é data local de Brasília?
3. **Relação `codigo` vs `idvendedor`**: o formulário envia `codigo` (`vendas_por_vendedor.html:11`) e o SQL filtra `vendedor_idvendedor` (`relatorios.py:22,42`). São iguais na base real?
4. **Serviço `https://localhost:8920/api/ultimo_pedido`**: qual sistema expõe, contrato, autenticação, certificado TLS e SLA?
5. **Módulos planejados**: “Produtos com vencimento nos próximos 30 dias”, “Metas alcançadas”, “Alertas”, “Ferramentas”, “Faturamento”, “Cobrança” e “TI.” fazem parte do escopo ou eram economias de layout? Onde vivem os dados?
6. **Usuários e acessos**: quem deve acessar (gestores, diretoria, vendedores)? Há SSO/AD corporativo? Acesso por filial/loja?
7. **Infraestrutura**: versão e local do PostgreSQL `frinexbi`, existência de réplica somente leitura, VPN/rede para `23.1.1.221`, volume de dados e frequência de carga.
8. **Finalidade do SQLite e do `cx-Oracle`**: `mydatabase` vazio era apenas scaffold? O Oracle é fonte futura ou resquício de outro projeto?
9. **Licença e privacidade**: o repositório é público? A licença MIT para dados financeiros/internos é intencional? Há requisitos LGPD/retenção?
10. **Arquivo `docs/diagram.mwb`**: confirmar se pode ser removido/substituído pelo schema correto (hoje contém modelo de oficina).
