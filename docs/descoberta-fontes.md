# Descoberta de fontes de dados, contratos externos e escopo funcional

- **Data:** 2027-01-01
- **Referência no backlog:** WSBI-03 (F0 · P0)
- **Status:** documento de trabalho preenchido com o que foi possível verificar no repositório; os itens que dependem de acesso à infraestrutura real (PostgreSQL `frinexbi`, API de último pedido, rede interna e decisão de produto) estão explicitamente marcados como **pendentes** com responsável sugerido.
- **Regra de segurança:** nenhuma credencial, senha, host interno ou valor de `docs/dados.txt` / `legacy/` é reproduzido aqui.

---

## 1. Schema real do PostgreSQL `frinexbi`

**Situação:** pendente de acesso ao banco legado com usuário `SELECT` somente leitura. Este ambiente não tem rota até a instância real do `frinexbi`.

Referências disponíveis no repositório:

- `docs/diagram.mwb.bak` (MySQL Workbench) descreve:
  - `vendedor`: `idvendedor` PK, `nome` varchar(250), `codigo` int, `email` varchar(250) (mais uma coluna espúria `vendedorcol`).
  - `venda_por_dia_por_vendedor`: `idvenda_por_dia_por_vendedor` PK, `valor` float, `data` date, `vendedor_idvendedor` int NOT NULL com FK para `vendedor`.
- `docs/diagram.mwb` contém schema de outro domínio (oficina/veículos) e não se aplica ao WS-BI.
- O legado em `legacy/app/models.py` declarava `Vendedor(nome, email CharField, codigo IntegerField sem unique)` e `Venda_por_dia_por_vendedor(data DateTimeField, valor FloatField, vendedor_idvendedor IntegerField sem FK)`.
- O SQL legado de relatório (`legacy/app/views/viewsTelas/relatorios.py`, preservado apenas como referência; não reproduzir credenciais) consultava `app_venda_por_dia_por_vendedor` com `DATE_TRUNC('day'/'month', data)` e filtrava `vendedor_idvendedor = codigorca`.

**Roteiro de validação (executar na F0 com usuário somente leitura, em ambiente autorizado):**

```sql
-- Colunas/tipos/índices reais
SELECT table_name, column_name, data_type, is_nullable
FROM information_schema.columns
WHERE table_schema = current_schema()
  AND table_name IN ('vendedor', 'app_venda_por_dia_por_vendedor', 'venda_por_dia_por_vendedor')
ORDER BY table_name, ordinal_position;

-- Volume, período e duplicidades (grão)
SELECT count(*) AS linhas,
       count(DISTINCT (vendedor_idvendedor, data)) AS chaves_distintas,
       min(data) AS data_min, max(data) AS data_max,
       min(valor) AS valor_min, max(valor) AS valor_max
FROM app_venda_por_dia_por_vendedor;

-- Relação codigo x idvendedor
SELECT count(*) AS vendedores,
       count(DISTINCT codigo) AS codigos_distintos,
       count(*) FILTER (WHERE codigo IS NULL) AS codigo_nulo
FROM vendedor;

-- Órfãos e negativos
SELECT count(*) FROM app_venda_por_dia_por_vendedor v
WHERE NOT EXISTS (SELECT 1 FROM vendedor d WHERE d.idvendedor = v.vendedor_idvendedor);
SELECT count(*) FROM app_venda_por_dia_por_vendedor WHERE valor < 0;

-- Oráculo de paridade por vendedor/mês
SELECT vendedor_idvendedor,
       date_trunc('month', data)::date AS mes,
       count(*) AS registros,
       sum(valor::numeric) AS total
FROM app_venda_por_dia_por_vendedor
GROUP BY 1, 2
ORDER BY 1, 2;
```

**Impacto das suposições adotadas na implementação:**

| Suposição adotada | Onde está no código | Se a fonte real divergir |
|---|---|---|
| Grão = 1 linha por vendedor/dia | `vendas.models.VendaDiariaVendedor` (`uniq_venda_diaria_vendedor_data`) e consolidação por soma no ETL | Ajustar constraint/ETL para o grão real (ex.: manter todas as linhas com id de origem) |
| `valor` em reais, sem negativos (devoluções não modeladas) | `DecimalField(14,2)` + `CheckConstraint(valor >= 0)`; ETL rejeita negativos e informa no relatório | Se devoluções forem parte da regra, remover constraint e definir sinal/estorno |
| `data` é data local de negócio (`America/Sao_Paulo`) | `TIME_ZONE` + conversão de timestamps no ETL | Ajustar conversão se a fonte já for data pura ou outro fuso |
| `codigo` é a chave natural única do vendedor | `Vendedor.codigo unique`, relatório e API filtram por `vendedor__codigo` | Se a chave correta for `idvendedor`, trocar o campo de filtro/select para `legado_id` |
| Tabelas legadas: `vendedor(idvendedor, codigo, nome, email)` e `venda_por_dia_por_vendedor(idvenda_por_dia_por_vendedor, valor, data, vendedor_idvendedor)` | `vendas.etl.carregar_dados_banco` | Ajustar nomes de tabela/colunas no leitor de banco ou exportar JSON adaptado |
| Filial sem fonte persistida confirmada | `Filial`/`VendaDiariaFilial` modeladas; `WSBI_FILIAL_FONTE_CONFIGURADA=false` por padrão exibe “Fonte de vendas por filial não configurada” | Ativar flag e carregar dados via ETL/adaptador quando a fonte existir |

---

## 2. Respostas às questões abertas do diagnóstico

| # | Questão | Situação em 2027-01-01 | Encaminhamento |
|---|---|---|---|
| 1 | Origem real das vendas por filial (tabela/view no `frinexbi`, ERP ou API) | **Pendente** de acesso à infraestrutura/negócio | API responde `fonte_configurada=false` e itens vazios; UI mostra estado explícito “Fonte de vendas por filial não configurada” em vez de constantes |
| 2 | Grão e semântica de `venda_por_dia_por_vendedor` (`valor` bruto/líquido/devoluções; uma linha por vendedor/dia?; data local?) | **Pendente** de inspeção no `frinexbi` | Suposições documentadas na seção 1; ETL consolida duplicatas por soma e registra rejeições/divergências |
| 3 | `codigo` do vendedor é igual a `idvendedor`? Regra de deduplicação? | **Pendente** de inspeção | Modelo separa `codigo` (único) e `legado_id` (idvendedor); ETL mapeia `idvendedor` → FK e usa `codigo` como chave natural exposta |
| 4 | Dono, contrato, auth, TLS e SLA da API de último pedido (antes `https://localhost:8920/api/ultimo_pedido`) | **Pendente**; endereço legado removido do frontend | Cliente backend configurável por `WSBI_ULTIMO_PEDIDO_URL` (e token opcional), timeout/retry/fallback; contrato reconhece campos `ultimo_pedido`, `horario`, `hora`, `timestamp`, `data_hora`, `data` em ISO/epoch/`hh:mm`; endpoint retorna 503 JSON quando indisponível |
| 5 | Escopo de alertas de vencimento, metas, ferramentas, faturamento, cobrança e TI | **Pendente de decisão de produto** | Placeholders removidos da UI; itens ficam fora de escopo até aprovação em WSBI-17. Nenhum botão “teste” ou formulário para rota inexistente permanece |
| 6 | Perfis de usuário, SSO/AD corporativo e restrição por filial/loja | Perfis iniciais implementados (`leitor`, `gestor`, `admin`); SSO/restrição por filial **pendentes de decisão** | Django auth + grupos; SSO (OIDC/SAML) pode ser adicionado como extensão (ex.: django-allauth) sem alterar o RBAC de telas |
| 7 | Versão/instância do PostgreSQL alvo, backup/retenção e homologação | **Pendente de infraestrutura** | Suporte a PostgreSQL 16/17/18; Docker Compose usa 17; backup/restore descritos no runbook e pendentes de execução no ambiente real |
| 8 | Exportação CSV/PDF e retenção de relatórios | **Pendente de decisão de negócio** | Não implementada (opcional na F3, dependia de aprovação) |
| 9 | Licença MIT e visibilidade do repositório | **Pendente de decisão de Walter Silva** (LICENSE mantida) | Repositório mantido como está; recomenda-se avaliar privacidade e histórico Git (WSBI-01) |
| 10 | Requisitos LGPD: base legal, retenção e mascaramento | **Pendente de jurídico/DPO**; controles técnicos aplicados | Auth obrigatória, RBAC, logs sem PII/segredos, auditoria de relatório com id de usuário e filtros (sem nome/e-mail), Sentry com scrubbing; política formal de retenção a definir |
| 11 | Manter URL/rota antiga com redirecionamento ou adotar novo path | Rota antiga `/relatorios/vendas_por_vendedor` redireciona 301 para `/relatorios/vendas-por-vendedor` | Demais URLs legadas falsas/removidas (`/alertas`, `/ferramentas`, APIs com dados fixos) — decisão de redirecionamento de host fica para o cutover (WSBI-22) |
| 12 | Biblioteca de gráficos e tema claro/escuro | ECharts 5 vendorizado localmente; tema claro | Tema escuro não implementado (sem requisito aprovado) |

---

## 3. Matriz de paridade (oráculo legado)

O oráculo do relatório legado é a agregação `SUM(valor)` agrupada por `DATE_TRUNC('day'|'month', data)` para um vendedor (`vendedor_idvendedor = codigo`). A nova implementação usa ORM parametrizado (`TruncDay`/`TruncMonth` + `Sum`) em `vendas.services.vendas_por_vendedor`, com valores em `Decimal(14,2)` e arredondamento half-up.

Evidências automatizadas já existentes:

- `relatorios/tests/test_api.py`: totais e séries diárias/mensais conferidos contra `Sum` direto no banco, validação de parâmetros e payloads de injeção SQL;
- `relatorios/tests/test_desempenho.py`: consulta agregada única e volume de 400 dias;
- `vendas/tests/test_etl.py`: reconciliação contagem/soma por vendedor, mês e total; idempotência; rejeição de órfãos/negativos/duplicados; arredondamento half-up; conversão de fuso.

**Pendente:** executar as consultas da seção 1 no `frinexbi` real, gerar o baseline de contagem/soma por vendedor/mês e rodar `importar_legado` (dry-run e execução) contra esse banco com usuário `wsbi_etl_ro` (SELECT apenas nas tabelas/views necessárias). Anexar o relatório JSON de reconciliação (`--saida-relatorio`) como evidência de aceite.
