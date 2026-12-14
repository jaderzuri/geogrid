# Verificação da VPS e backup SQLite antes do canário

Os comandos da primeira seção são de leitura. A criação de uma cópia SQLite na segunda seção grava um novo arquivo de backup e inicia apenas um contêiner descartável. Execute essa etapa somente na janela aprovada. A instalação e o POST pago continuam sujeitos às aprovações distintas do [runbook](P0-SMART-GRID-RELEASE-READINESS-20261214.md).

## Identidade, configuração e ledger

Na VPS:

```bash
sudo docker ps --filter label=com.docker.swarm.service.name=asterix_voip_geogrid --format '{{.ID}} {{.Image}}'
sudo docker ps --filter label=com.docker.swarm.service.name=asterix_voip_geogrid-postgres --format '{{.ID}} {{.Image}}'
free -h
df -h / /home/zuri
sudo docker stats --no-stream
sha256sum -c /home/zuri/backups/geogrid-prod/geogrid_queue-RjFbvpaE.dump.sha256
```

Defina `APP_ID` e `PG_ID` com os IDs únicos retornados.

```bash
sudo docker inspect --type container --format 'image={{.Image}} {{range .Mounts}}{{println .Type .Name .Destination .RW}}{{end}}' "$APP_ID"
image_id=$(sudo docker inspect --type container --format '{{.Image}}' "$APP_ID")
sudo docker image inspect "$image_id" --format 'image_id={{.Id}} repo_digests={{json .RepoDigests}} revision={{index .Config.Labels "org.opencontainers.image.revision"}}'
sudo docker exec "$APP_ID" sh -c 'sha256sum app/main.py app/live_finance.py app/manual_standard.py app/external_api.py'
sudo docker exec "$APP_ID" python -c 'import os; from app.commercial import landing_diagnostics_gate; print("manual_enabled:", os.getenv("GEOGRID_MANUAL_STANDARD_ENABLED") == "true", "commercial_gate:", landing_diagnostics_gate())'
sudo docker exec -i "$PG_ID" sh -c 'exec psql -X -U "${POSTGRES_USER:-postgres}" -d geogrid_queue -v ON_ERROR_STOP=1 -P pager=off -f -' <<'SQL'
BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
SET LOCAL statement_timeout = '5s';
SELECT current_database(), (now() AT TIME ZONE 'UTC')::date AS dia_utc;
SELECT p.oid::regprocedure AS assinatura, md5(pg_get_functiondef(p.oid)) AS definicao,
       p.prosecdef AS security_definer, pg_get_userbyid(p.proowner) AS owner
FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
WHERE n.nspname='public' AND p.proname IN (
 'geogrid_claim_processor_request','geogrid_claim_next_request',
 'geogrid_prepare_tasks','geogrid_authorize_task_post','geogrid_journal_paid_response',
 'geogrid_claim_paid_response_recovery','geogrid_save_post_response',
 'geogrid_ready_to_finalize','geogrid_finalize_request','geogrid_recover_expired_work')
ORDER BY 1;
SELECT tgname, tgenabled FROM pg_trigger
WHERE tgrelid='public.geogrid_requests'::regclass AND NOT tgisinternal
ORDER BY 1;
SELECT scope_type, scope_key, enabled, manual_standard_enabled, max_pending_tasks,
       daily_cap_usd, default_event_cap_usd, estimated_task_cost_usd,
       cap_amount_usd, spent_amount_usd, reserved_amount_usd
FROM public.geogrid_budget
WHERE (scope_type='system' AND scope_key='default')
   OR (scope_type='event' AND scope_key='manual-standard')
   OR (scope_type='daily' AND scope_key=to_char(now() AT TIME ZONE 'UTC','YYYY-MM-DD'));
SELECT count(*) FILTER (WHERE status='queued') AS fila,
       count(*) FILTER (WHERE budget_reserved_usd>0) AS pedidos_com_reserva,
       coalesce(sum(total_points) FILTER (
         WHERE status IN ('claimed','scan_created') AND budget_reservation_state='reserved'
       ),0) AS pontos_reservados,
       (SELECT count(*) FROM public.geogrid_tasks
        WHERE state IN ('submission_started','submission_uncertain','submitted','polling','pending')) AS tarefas_ativas
FROM public.geogrid_requests;
ROLLBACK;
SQL
```

Compare as definições no mesmo PostgreSQL major com uma cópia local migrada até a revisão confirmada. Hash divergente exige revisão da função antes de instalar. No n8n, confira as revisões dos snapshots de execução de 02 e 03, a função de autorização imediatamente anterior ao único POST e a busca apenas por ID no 03. Em todos os workflows ativos, localize nós para `task_post`, `task_get`, Google Places e CRM. Audite também chamadas por expressões em nós Code ou subworkflows. Não compartilhe credenciais, corpos de execução ou JSON de configuração sem sanitizar. Compare a role da credencial ativa do n8n com o owner de `geogrid_requests`. Na sessão administrativa, use a role não secreta como parâmetro `-v "worker_role=..."` e consulte, sem executar funções de negócio:

```sql
BEGIN READ ONLY;
SELECT rolname, rolsuper, rolreplication,
       pg_has_role(rolname, (SELECT relowner FROM pg_class
         WHERE oid='public.geogrid_requests'::regclass), 'MEMBER') AS membro_do_owner,
       has_parameter_privilege(rolname, 'session_replication_role', 'SET')
           AS pode_alterar_modo_replicacao
FROM pg_roles
WHERE rolname=:'worker_role';
ROLLBACK;
```

Uma role superusuária, capaz de trocar o modo de replicação ou de assumir o owner pode contornar a guarda. Registre essa condição como bloqueio até demonstrar o controle efetivo no caminho ativo.

## Evidência do backup SQLite de produção

**PASS em 14/12/2026, conforme saída fornecida pelo operador da VPS.** O snapshot foi criado pela API SQLite Backup a partir do contêiner de `asterix_voip_geogrid`, do volume `asterix_voip_geogrid_geogrid-data` montado em `/data` e de `GEOGRID_DB=/data/geogrid.db`. O FastAPI seguiu em execução. A abertura de uma cópia descartável passou em `PRAGMA integrity_check`, com **22 tabelas**. O checksum retornou `OK`.

- Produção: `/home/zuri/backups/geogrid-prod/geogrid-prod-gD3Q9B1m.db`.
- Homologação: `/home/zuri/geogrid-hml-backup-20261211.db`.

Antes da janela efetiva, reconfirme a presença e o checksum do backup de produção já validado:

```bash
test -s /home/zuri/backups/geogrid-prod/geogrid-prod-gD3Q9B1m.db &&
  sha256sum -c /home/zuri/backups/geogrid-prod/geogrid-prod-gD3Q9B1m.db.sha256
```

## Backup SQLite consistente e verificação da cópia

Se for necessário produzir outro snapshot, confirme previamente que o mount real do FastAPI é `asterix_voip_geogrid_geogrid-data:/data`, que `GEOGRID_DB` aponta para `/data/geogrid.db` e que o Docker ainda tem a imagem carregada. Após aprovação, execute em Bash na VPS. A API SQLite Backup lê o snapshot com WAL quando presente. O volume é montado somente para leitura e o dump não sai da VPS. Em caso de incompatibilidade com WAL ou permissões, pare e investigue. Não faça cópia bruta do SQLite ativo.

```bash
(
  set -euo pipefail
  umask 077
  : "${APP_ID:?Defina o ID do FastAPI em execução}"
  volume=asterix_voip_geogrid_geogrid-data
  test "$(sudo docker inspect --format '{{range .Mounts}}{{if eq .Destination "/data"}}{{.Name}}{{end}}{{end}}' "$APP_ID")" = "$volume"
  sudo docker exec "$APP_ID" python -c 'import os; assert os.environ.get("GEOGRID_DB")=="/data/geogrid.db"'
  image=$(sudo docker inspect --format '{{.Image}}' "$APP_ID")
  dir=/home/zuri/backups/geogrid-prod
  mkdir -p "$dir"
  dump=$(mktemp "$dir/geogrid-prod-XXXXXXXX.db")
  sudo docker run --rm -i --pull=never --network none --read-only --tmpfs /tmp \
    --mount "type=volume,source=$volume,target=/source,readonly" \
    --entrypoint python "$image" - > "$dump" <<'PY'
import shutil
import sqlite3
import sys

with sqlite3.connect("file:/source/geogrid.db?mode=ro", uri=True, timeout=5) as source:
    with sqlite3.connect("/tmp/snapshot.db") as target:
        source.backup(target, pages=128)
with sqlite3.connect("file:/tmp/snapshot.db?mode=ro", uri=True) as restored:
    if restored.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
        raise SystemExit("SQLite integrity check failed")
with open("/tmp/snapshot.db", "rb") as data:
    shutil.copyfileobj(data, sys.stdout.buffer)
PY
  test -s "$dump"
  sha256sum "$dump" > "$dump.sha256"
  sha256sum -c "$dump.sha256"
  python3 - "$dump" <<'PY'
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

with tempfile.TemporaryDirectory() as staging:
    restored = Path(staging) / "geogrid.db"
    shutil.copyfile(sys.argv[1], restored)
    with sqlite3.connect(restored.as_uri() + "?mode=ro", uri=True) as connection:
        if connection.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise SystemExit("Restore test failed")
        tables = connection.execute("SELECT count(*) FROM sqlite_master WHERE type='table'").fetchone()[0]
        if tables == 0:
            raise SystemExit("No tables in restored copy")
        print(f"PASS: SQLite reaberto em cópia descartável, tabelas={tables}")
PY
)
```

## Validação sem cobrança após instalação aprovada

Rode este bloco após `install.sql` e antes de habilitar a variável do FastAPI. Confirme que há exatamente uma guarda habilitada, que o evento tem US$ 0,009 e que o UUID ainda não existe na fila.

```bash
: "${PEDIDO:?Defina o UUID aprovado}"
sudo docker exec -i "$PG_ID" sh -c '
  exec psql -X -U "${POSTGRES_USER:-postgres}" -d geogrid_queue -v ON_ERROR_STOP=1 -P pager=off -f - "$@"
' sh -v "pedido=$PEDIDO" <<'SQL'
BEGIN READ ONLY;
SELECT count(*) AS guarda_ativa FROM pg_trigger
WHERE tgrelid='public.geogrid_requests'::regclass
  AND tgname='geogrid_p0_manual_canary_guard' AND tgenabled IN ('O','A');
SELECT manual_standard_enabled FROM public.geogrid_budget
WHERE scope_type='system' AND scope_key='default';
SELECT cap_amount_usd, spent_amount_usd, reserved_amount_usd FROM public.geogrid_budget
WHERE scope_type='event' AND scope_key='manual-standard';
SELECT count(*) AS pedido_ja_enfileirado FROM public.geogrid_requests
WHERE request_id=:'pedido'::uuid;
ROLLBACK;
SQL
```

Depois de aplicar a variável no FastAPI mediante aprovação, use somente **Calcular estimativa**. Consulte novamente a fila e o ledger para confirmar que a prévia não criou uma solicitação, reserva ou autorização. Se houver qualquer divergência, feche o Standard com `disable.sql` e restaure a configuração anterior do FastAPI conforme o runbook. Preserve a guarda e o journal até conciliar o que já tiver sido autorizado.

## Referência para comparação

Hashes obtidos dos arquivos versionados no SHA de revisão anterior:

| Arquivo | SHA-256 |
|---|---|
| `app/main.py` | `5c3816d2b3b9f97180a663aae8745a221b5ce766f031b790714a95983aa57231` |
| `app/live_finance.py` | `b4910288fe0bb124b30e2f51f91fcefc11c75e0294ec76ecd10b24192b19e0a4` |
| `app/manual_standard.py` | `cab0a02f483b06a95c52b5bf77ef68b9736af6b2fb6217d051ead211b62f0bb2` |
| `app/external_api.py` | `9c10ce8cdd556a7bdf05bd3f49d712aee5e2ed7c852df7e41a9e1bbb4624eae7` |

Referência do SQL obtida em PostgreSQL 16 descartável, com migrações até 012:

| Função | MD5 da definição |
|---|---|
| `geogrid_authorize_task_post` | `a194a0c8696c405b61923cc47b40717d` |
| `geogrid_claim_next_request` | `db9ed5dc975dd158438bbbba60b70bcc` |
| `geogrid_claim_paid_response_recovery` | `3563053571630467184a168825875494` |
| `geogrid_claim_processor_request` | `ff046fc7148b9b5281ef72ed8e67cce5` |
| `geogrid_finalize_request` | `bda786872f68a83ce6460c18f285fbaf` |
| `geogrid_journal_paid_response` | `6c393cbd30a0b552d454b893754fcb0e` |
| `geogrid_prepare_tasks` | `644607a1c30762dc8cdd90fc8d575a46` |
| `geogrid_ready_to_finalize` | `9f9c2f87c5b9f5399667a5bf9be59334` |
| `geogrid_recover_expired_work` | `05221be5d27adc9b4b25fec341fd9dc1` |
| `geogrid_save_post_response` | `070e2ad22c447e6672ca34fcd368162b` |

## Gate de privilégios do n8n em 14/12

**PASS administrativo, NO-GO operacional.** A auditoria fornecida pelo operador de `geogrid_queue` confirmou que `geogrid_homolog_worker` não é superusuária, não pode alterar `session_replication_role`, não pode assumir as roles proprietárias e não tem DML direto nas cinco tabelas examinadas. A consulta não encontrou funções SECURITY DEFINER acessíveis nos esquemas auditados. Os dois exports examinados dos workflows 02 e 03 referenciam a mesma credencial PostgreSQL. A configuração relatada dessa credencial indica essa role. Ainda é necessário conferir o vínculo em todos os nós PostgreSQL das revisões ativas e o destino efetivo. Uma amostra de `pg_stat_activity` sem conexões do n8n não demonstra a identidade do executor.

O teste negativo em PostgreSQL 16 descartável criou uma role sem DML, com SELECT nas tabelas e EXECUTE explícito em `public.geogrid_claim_processor_request(text)`. A chamada retornou `42501: permission denied for table geogrid_requests`, com zero pedidos, tarefas e reservas. Portanto, EXECUTE e SELECT, por si sós, não tornam o claim operacional sob SECURITY INVOKER. Isso reproduz a incompatibilidade de privilégios observada, sem comprovar que a mesma assinatura e o mesmo schema são resolvidos pela sessão ativa do n8n. O teste anterior com login operacional e funções intermediárias de escopo restrito completou o canário simulado, preservou a guarda por UUID e negou DML direto e alteração de trigger. Nenhum teste usou a credencial real ou o banco de produção.

### Conferência da sessão e ACLs

No n8n, identifique nas revisões ativas o ID da credencial em cada nó PostgreSQL do 02 e 03. Confira host, porta, banco e usuário na configuração e inventarie outros workflows ativos com o mesmo ID. Se o operador puder abrir uma sessão de leitura com esse mesmo login e destino, confirme a resolução efetiva sem executar nenhum nó financeiro:

```sql
BEGIN READ ONLY;
SELECT current_database(), session_user, current_user,
       inet_server_addr(), inet_server_port(), current_setting('search_path'),
       to_regprocedure('geogrid_claim_processor_request(text)')::oid AS claim_resolvido,
       to_regprocedure('geogrid_claim_pending_tasks(text,integer)')::oid AS polling_resolvido;
ROLLBACK;
```

Em uma sessão administrativa de leitura no banco confirmado, consulte as permissões efetivas da role. Atualize o nome apenas se a credencial ativa indicar outro. A presença de um wrapper em schema diferente ou de um overload exige comparação com a resolução da sessão acima.

```sql
BEGIN READ ONLY;
SET LOCAL statement_timeout = '5s';
SELECT n.nspname AS esquema, p.oid AS oid_local, p.oid::regprocedure AS assinatura,
       p.prosecdef AS security_definer,
       has_schema_privilege('geogrid_homolog_worker', n.oid, 'USAGE') AS uso_schema,
       has_function_privilege('geogrid_homolog_worker', p.oid, 'EXECUTE') AS pode_executar
FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
WHERE p.proname IN (
    'geogrid_claim_processor_request', 'geogrid_claim_next_request',
    'geogrid_prepare_tasks', 'geogrid_authorize_task_post',
    'geogrid_journal_paid_response', 'geogrid_claim_paid_response_recovery',
    'geogrid_save_post_response', 'geogrid_mark_paid_response_recovered',
    'geogrid_log_post_outcomes', 'geogrid_record_processor_error',
    'geogrid_mark_failed_points_reported', 'geogrid_claim_pending_tasks',
    'geogrid_record_task_result', 'geogrid_ready_to_finalize',
    'geogrid_finalize_request', 'geogrid_recover_expired_work',
    'geogrid_list_unreported_failures', 'geogrid_mark_smartgrid_reported'
)
ORDER BY 1,3;

SELECT c.relname AS tabela,
       has_table_privilege('geogrid_homolog_worker', c.oid, 'SELECT') AS leitura_integral,
       has_any_column_privilege('geogrid_homolog_worker', c.oid, 'SELECT') AS alguma_leitura,
       has_any_column_privilege('geogrid_homolog_worker', c.oid, 'UPDATE') AS alguma_escrita
FROM pg_class c
WHERE c.oid IN ('public.geogrid_requests'::regclass, 'public.geogrid_tasks'::regclass,
                'public.geogrid_budget'::regclass, 'public.geogrid_execution_logs'::regclass,
                'public.geogrid_retry_policy'::regclass, 'public.geogrid_paid_response_journal'::regclass)
ORDER BY 1;

SELECT a.attname,
       has_column_privilege('geogrid_homolog_worker', a.attrelid, a.attnum, 'SELECT') AS pode_ler
FROM pg_attribute a
WHERE a.attrelid='public.geogrid_requests'::regclass
  AND a.attname IN ('request_id','scan_id','finished_at','status')
ORDER BY 1;
ROLLBACK;
```

Se o 02/03 tiver um caminho já seguro e funcional, reutilize-o. Se ficar comprovado que essa role chama diretamente as funções SECURITY INVOKER sem os privilégios requeridos, o ajuste candidato é reutilizar a role de login existente e expor somente as operações necessárias por wrappers em schema dedicado, com owner sem login, caminhos de busca seguros e sem EXECUTE para PUBLIC. Restrinja a leitura direta do 03 às colunas exigidas pela recuperação. Preserve as funções financeiras atuais e a guarda por UUID. Verifique o impacto nos demais consumidores antes de propor qualquer mudança de schema ou resolução de funções. Nenhum GRANT ou mudança de credencial foi aplicado.
