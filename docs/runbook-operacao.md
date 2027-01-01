# Runbook de operação — WS-BI

- **Data:** 2027-01-01
- **Escopo:** deploy, rollback, backup/restore, rotação de segredo, observabilidade e resposta a incidentes.
- **Observação:** os procedimentos que dependem de infraestrutura real (Nginx/TLS, PostgreSQL gerenciado, registry de imagens, secret manager) estão descritos como passos executáveis, mas **não foram executados contra os ambientes de homologação/produção neste trabalho** — foram validados localmente apenas o build da imagem, o `docker compose` com PostgreSQL 17, migrações do zero em PostgreSQL 18, `check --deploy`, `pip-audit` e a suíte de testes.

---

## 1. Arquitetura de execução

```
Internet/Intranet → Nginx (TLS, headers, reverse proxy) → Gunicorn (core.wsgi:application) → PostgreSQL
                                                             └── WhiteNoise (estáticos com manifest/hash)
```

- A imagem Docker roda como usuário sem privilégios (`app`).
- O `entrypoint.sh` executa `python manage.py migrate --noinput` e `python manage.py collectstatic --noinput` antes de iniciar o Gunicorn.
- Em produção (`DJANGO_ENV=production`) a aplicação exige `DJANGO_SECRET_KEY` e `DATABASE_URL` PostgreSQL; SQLite é rejeitado.
- Healthchecks: `/healthz` (processo vivo) e `/readyz` (conectividade com o banco; retorna 503 se falhar).

## 2. Variáveis e segredos

- Nenhum segredo vive no repositório ou na imagem. Forneça `DJANGO_SECRET_KEY`, `DATABASE_URL` (e credenciais do banco) via secret manager/orquestrador.
- `.env` é apenas para desenvolvimento local e está no `.gitignore`. `.env.example` contém somente placeholders.
- Outras variáveis relevantes: `DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS`, `SENTRY_DSN`, `WSBI_ULTIMO_PEDIDO_URL`, `WSBI_ULTIMO_PEDIDO_TOKEN`, `WSBI_ATALHO_*`, `WSBI_DASHBOARD_POLLING_SECONDS`, `WSBI_RELATORIO_MAX_DIAS`, `WSBI_FILIAL_FONTE_CONFIGURADA`, `WSBI_LEGADO_DATABASE_URL`.

### Rotação de segredo (procedimento)

1. Gere nova `DJANGO_SECRET_KEY` (ex.: `python -c "from django.core.management.utils import get_random_secret_key as k; print(k())"`) e nova senha do banco.
2. Atualize o secret manager e o banco (ALTER USER) de forma coordenada.
3. Faça deploy gradual/rolling restart dos processos web; sessões existentes serão invalidadas (usuários refazem login).
4. Verifique `/readyz` e logs de erro.
5. Para o segredo legado exposto (WSBI-01): rotacione a senha do PostgreSQL `frinexbi`, `SECRET_KEY` antiga e credenciais correlatas; audite acessos; remova o segredo do histórico Git (BFG/`git filter-repo`) com aval do dono; depois remova `docs/dados.txt` e `legacy/` do repositório/CI (e as exclusões temporárias do `.gitleaks.toml`).

## 3. Deploy

### 3.1 Build e publicação da imagem

```bash
docker build -t wsbi:<versao> .
# Publique no registry da organização (credenciais via CI/secret manager)
docker push <registry>/wsbi:<versao>
```

No CI (`.github/workflows/ci.yml`), o build da imagem é validado a cada push/PR; a publicação em registry de homologação depende de configurar credenciais do registry (pendente de infraestrutura).

### 3.2 Banco

```bash
# Aplicar migrações no banco alvo (a imagem já executa no entrypoint, ou manualmente)
python manage.py migrate --noinput
python manage.py collectstatic --noinput   # se estáticos forem servidos fora do container
```

- Migrações são versionadas; `makemigrations --check --dry-run` é gate do CI.
- O banco da aplicação é separado do `frinexbi` legado; o ETL lê o legado com usuário somente leitura.

### 3.3 Exemplo de Nginx (TLS)

```nginx
upstream wsbi_app {
    server 127.0.0.1:8000;
}

server {
    listen 80;
    server_name wsbi.exemplo.interno;
    return 301 https://$host$request_uri;
}

server {
    listen 443 ssl;
    server_name wsbi.exemplo.interno;
    ssl_certificate     /etc/ssl/certs/wsbi.crt;
    ssl_certificate_key /etc/ssl/private/wsbi.key;
    client_max_body_size 1m;

    add_header Strict-Transport-Security "max-age=31536000; includeSubDomains" always;

    location /static/ {
        alias /srv/wsbi/staticfiles/;
        expires 7d;
    }

    location / {
        proxy_pass http://wsbi_app;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Request-ID $request_id;
    }
}
```

- Defina `DJANGO_TRUST_PROXY_HEADER=true`, `DJANGO_SECURE_SSL_REDIRECT=true`, cookies seguros e `DJANGO_ALLOWED_HOSTS`/`DJANGO_CSRF_TRUSTED_ORIGINS` com o domínio real.
- A CSP e os headers de segurança (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`, HSTS) são emitidos pela aplicação; evite duplicar/afrouxar no proxy.

### 3.4 Docker Compose (homologação local)

```bash
cp .env.example .env   # preencha DJANGO_SECRET_KEY e POSTGRES_PASSWORD fortes
docker compose up -d --build
docker compose ps
curl -fsS http://localhost:8000/healthz
curl -fsS http://localhost:8000/readyz
docker compose exec web python manage.py createsuperuser
```

Validado localmente em 2027-01-01: build da imagem, subida de `web` + `db` (PostgreSQL 17), migrações automáticas, `collectstatic` com manifest, `/healthz` e `/readyz` retornando 200 e estáticos servidos com hash.

## 4. Rollback

1. **Rollback de aplicação:** publique/rode a imagem anterior (`wsbi:<versao-anterior>`) e reinicie os processos web. O entrypoint aplica migrações; por isso, migrações devem ser compatíveis para frente/trás (evite DROP destrutivo no mesmo deploy).
2. **Rollback de migração específica:** `python manage.py migrate <app> <migracao_anterior>` (exige backup validado antes; não há migração destrutiva nesta entrega).
3. **Rollback de cutover:** manter o legado somente leitura por 30 dias e restaurar o redirecionamento/rotas para o serviço antigo; snapshot do banco novo preservado. Documentar decisão e comunicar usuários.

## 5. Backup e restore (PostgreSQL)

**Política sugerida (a acordar com infraestrutura):** backup diário automatizado, retenção mínima de 30 dias, criptografia em repouso/trânsito, monitoramento de falha de backup e **teste de restore mensal** em ambiente isolado.

```bash
# Backup lógico
pg_dump --format=custom --no-owner --no-acl \
  --file=/backups/wsbi-$(date +%Y%m%d).dump "$DATABASE_URL"

# Restore em banco isolado (homologação/teste)
createdb -h <host> -U <admin> wsbi_restore_test
pg_restore --no-owner --no-acl --clean --if-exists \
  --dbname="postgres://<user>:<senha>@<host>/wsbi_restore_test" \
  /backups/wsbi-YYYYMMDD.dump

# Validação de reconciliação pós-restore (contagens e somas)
psql "postgres://<user>:<senha>@<host>/wsbi_restore_test" -c "
SELECT count(*) AS vendas, sum(valor) AS total FROM vendas_vendadiariavendedor;
SELECT count(*) AS vendedores FROM vendas_vendedor;
"
```

- Criptografe o dump (ex.: GPG/KMS) antes de sair do host e restrinja acesso.
- O restore só é considerado válido após subir a aplicação apontando para o banco restaurado, passar `/readyz` e comparar contagens/somas com o relatório de reconciliação do ETL.
- **Pendência:** executar o teste de restore real e registrar evidência (WSBI-20).

## 6. Observabilidade e alertas

- **Logs:** JSON no stdout com `timestamp`, `level`, `logger`, `message`, `request_id`, `method`, `path` (sem query string), `status`, `duration_ms`. Eventos de negócio/auditoria (`wsbi.auditoria`) registram `usuario_id`, filtros e totais, sem nomes/e-mails. Senhas/tokens nunca são logados.
- **Correlação:** o middleware aceita `X-Request-ID` (sanitizado) ou gera UUID e devolve o header na resposta; configure o Nginx para repassar/gerar.
- **Sentry:** defina `SENTRY_DSN`; `send_default_pii=False` e `before_send` com scrubbing de headers/cookies/segredos (`core.observability.scrub_event`).
- **Saúde:** configure probes/alertas para `/healthz` e `/readyz` (liveness/readiness) e alerta de 5xx nos logs/metrics do proxy.
- **Auditoria:** consultas ao relatório geram log `relatorio_vendas_por_vendedor` (usuário, código do vendedor, período, agrupamento, registros, total) — retenção conforme política LGPD a definir.
- **Pendência:** dashboards/alertas centralizados (Sentry + métricas Prometheus opcionais) dependem da infraestrutura de observabilidade.

## 7. Incidentes e segurança

- **Suspeita de vazamento de segredo:** rotacione imediatamente `DJANGO_SECRET_KEY`, credenciais do banco e token de integração; invalide sessões; revise logs de acesso; registre incidente.
- **Indisponibilidade da API de último pedido:** o dashboard degrada para “Último pedido indisponível” sem erro 500; verifique `WSBI_ULTIMO_PEDIDO_URL`, conectividade e timeout/retries.
- **Falha de banco:** `/readyz` retorna 503; orquestrador deve retirar a instância de rotação; verifique backup antes de qualquer intervenção destrutiva.
- **LGPD:** acesso somente autenticado e por perfil; evite exportar dados de vendedores (nome/e-mail) para logs ou ferramentas externas; atenda solicitações de titulares conforme política jurídica.

## 8. Checklist de go-live (produção)

- [ ] Credenciais legadas rotacionadas e histórico Git limpo (WSBI-01) — **pendente/bloqueante**.
- [ ] PostgreSQL de produção provisionado, migrações aplicadas e backup automático com restore testado.
- [ ] Nginx + TLS + domínio + `DJANGO_ALLOWED_HOSTS`/`DJANGO_CSRF_TRUSTED_ORIGINS` configurados.
- [ ] Secret manager configurado; nenhum `.env` no servidor/imagem.
- [ ] `DJANGO_ENV=production`, `check --deploy` sem alertas, `pip-audit` e `gitleaks` verdes no CI.
- [ ] ETL executado em dry-run e produção com reconciliação zero (ou divergências aceitas formalmente).
- [ ] Usuários criados e associados aos grupos `leitor`/`gestor`/`admin`; superusuário restrito.
- [ ] Monitoração de `/healthz`, `/readyz`, 5xx e falha de backup ativa.
- [ ] Plano de cutover/rollback aprovado e legado em somente leitura por 30 dias.
