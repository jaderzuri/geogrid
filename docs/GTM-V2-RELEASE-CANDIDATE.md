# Smart Grid by ZURI — versão candidata V2

- Branch `release/gtm-standard100-leads-v2`, PR #20, empilhado sobre o PR #19.
- SHA exato do código candidato `98aa526768078047edbc58f3e6d518be319ef6d5`. O commit seguinte publica este runbook. Use o SHA final aprovado no PR para vincular o CI ao digest publicado. Confira com `git rev-parse HEAD`.
- Dependências operacionais: PostgreSQL 16 com o schema anterior e as guardas financeiras existentes, FastAPI/Chromium, SQLite persistente e n8n compatível. Os ensaios n8n usam a imagem 1.123.21. Confirme a versão instalada e valide a importação antes de trocar os workflows.
- Dimensione memória para FastAPI, uma renderização Chromium e o pico do n8n, mantendo capacidade para produção. Reserve disco para camadas que ainda não existem, dump e restauração simultâneos, snapshot SQLite, logs e imagem anterior. Compare o pico do ensaio e os tamanhos efetivos com a folga no host. Os números históricos de memória e disco da VPS não medem o consumo da implantação V2. Mantenha uma réplica e um worker FastAPI para a topologia validada.

## Homologação local

Disponibilize em Docker as imagens `postgres:16-alpine`, `python:3.12-slim` e `n8nio/n8n:1.123.21`, Python 3.12 com dependências do repositório e testes, Chromium do Playwright e os cinco ativos fixados no CI. A variável `GEOGRID_TEST_MAPLIBRE_ASSETS` aponta para o diretório desses ativos. Opcionalmente configure `GEOGRID_TEST_PDF_EVIDENCE` para um diretório gravável de evidências sintéticas.

```bash
bash scripts/gtm-hml/run.sh
```

O comando usa um socket Docker local e rejeita variáveis financeiras e de SQLite preexistentes. O PostgreSQL do backup não tem rede. O PostgreSQL dos testes FastAPI usa uma porta efêmera de loopback. O n8n opera em uma rede interna. Nos cenários 20 e 100, o DataForSEO é simulado e os callbacks chegam ao FastAPI real, com SQLite temporário no contêiner. Use uma instalação Linux de Python 3.12 com dependências compatíveis com a imagem, pois o ensaio copia os pacotes para o contêiner descartável. Nos cenários de recibo perdido e recuperação pelo journal, as respostas HTTP são simuladas. A troca física dos digests depende do ambiente EasyPanel autorizado.

## Inspeção no Swarm — somente leitura

Execute no nó autorizado via SSH. Liste os serviços e selecione o PostgreSQL, FastAPI e n8n de **homologação** pelos nomes reais, redes e mounts que o ambiente apresenta. Um serviço compartilhado com produção exige identificação explícita do banco de destino. Confirme novamente o nó e a tarefa caso o contêiner mude.

```bash
sudo docker node ls
sudo docker service ls
sudo docker service ps --filter desired-state=running "$HML_APP_SERVICE"
sudo docker service inspect "$HML_APP_SERVICE" --format '{{.Spec.TaskTemplate.ContainerSpec.Image}} {{json .Spec.TaskTemplate.ContainerSpec.Mounts}}'
sudo docker ps --filter "label=com.docker.swarm.service.name=$HML_PG_SERVICE" --format '{{.ID}} {{.Names}} {{.Image}}'
sudo docker ps --filter "label=com.docker.swarm.service.name=$HML_N8N_SERVICE" --format '{{.ID}} {{.Names}} {{.Image}}'
sudo docker stats --no-stream
sudo docker system df -v
free -h
df -h /
```

Após verificar os nomes, atribua `HML_APP_CONTAINER`, `HML_PG_CONTAINER`, `HML_DB` e `HML_DB_ADMIN` com os identificadores aprovados. Use o role de migração somente na janela. Se for necessária autenticação adicional, use o mecanismo institucional da VPS sem expor credenciais no terminal ou nos logs.

```bash
sudo docker exec "$HML_PG_CONTAINER" psql -X -U "$HML_DB_ADMIN" -d "$HML_DB" -v ON_ERROR_STOP=1 -c "BEGIN READ ONLY; SELECT current_database(), current_user, current_setting('server_version'); SELECT rolname, rolsuper, rolcreaterole, rolbypassrls FROM pg_roles WHERE rolname IN ('p0_worker','p0_worker_executor'); ROLLBACK;"
sudo docker exec "$HML_APP_CONTAINER" python -c 'import os; print(os.environ.get("GEOGRID_DB", ""))'
```

## Instalação em homologação — altera dados ou serviços

1. Confirme que o SQLite, os workflows, a rede e as credenciais de homologação são exclusivos. Prepare backups consistentes e restaure-os em instâncias descartáveis separadas para verificar integridade e invariantes. Use `pg_dump -Fc` para PostgreSQL e a API de backup SQLite para banco em uso. Registre o digest anterior e endereço do serviço HML, sem credenciais.
2. Valide `HML_PG_CONTAINER`, `HML_DB` e a versão do arquivo no checkout aprovado. Aplique a 015 antes dos componentes V2.

```bash
sudo docker exec -i "$HML_PG_CONTAINER" psql -X -U "$HML_DB_ADMIN" -d "$HML_DB" -v ON_ERROR_STOP=1 < migrations/postgresql/015-standard-prospecting-depth.sql
```

3. Em instalações com a role `p0_worker` existente, a migração instala os wrappers novos no schema da role. Para banco descartável chamado `geogrid_queue` com roles ausentes, o script versionado `scripts/p0-canary/install-worker.sql` instala as roles e wrappers. Esse instalador tem guarda de nome e pressupõe o schema e o owner validados. Para outro nome de banco, valide o provisionamento equivalente antes da janela. Use a role operacional n8n sem privilégios administrativos. A role FastAPI testada tem leitura de orçamento, tarifas, lotes, pedidos e tarefas, além de inserção em lotes e pedidos. Privilégios de Live e outros módulos exigem validação separada. A aplicação Standard funcionou sem permissão de atualizar tetos ou tarifas.
4. No EasyPanel, publique o digest V2 na aplicação HML com o volume SQLite dedicado. A inicialização adiciona `operator_scope` e o armazenamento de excedentes. Valide sessão e saúde.
5. No n8n HML, importe primeiro `workflows/n8n/03-recuperacao-resultados.json`, valide polling em 20 e só então importe `workflows/n8n/02-processador-standard.json`. Revise todos os destinos e as credenciais antes de executar. Use somente PostgreSQL HML, FastAPI HML e simulador. A configuração das execuções deve evitar persistência indevida de contatos. Arquive os exports ativos anteriores.
6. Com simuladores, execute estimativa sem escrita, um lote 3×3 em 20, sessão e carteira de outro operador, recuperação, CSV e PDF. Depois teste a configuração 100 em banco descartável, inclusive a desativação da tarifa, recibo incerto e retorno protegido ao digest anterior. Restaure a V2 e repita o smoke em 20.

## Configuração e aceite

| Controle | Padrão seguro |
| --- | --- |
| `GEOGRID_DB` | Caminho no volume HML verificado |
| `GEOGRID_FINANCE_DATABASE_URL` | Credencial exclusiva HML provisionada no EasyPanel |
| `GEOGRID_STANDARD_DEPTH_100_ENABLED` | Ausente, profundidade padrão 20 |
| `geogrid_standard_depth_tariffs` | Sem linha ativa de 100 |
| `GEOGRID_MANUAL_STANDARD_ENABLED`, `GEOGRID_MANUAL_COMMERCIAL_ENABLED` | Habilitar na aplicação HML somente após confirmar a política financeira da fila e os destinos simulados |
| `ZURI_PROSPECTING_DATA_USE_APPROVED` | Ausente até confirmar retenção autorizada. Em HML, habilitar com dados sintéticos |
| `GEOGRID_MAP_PROVIDER`, `GEOGRID_MAP_STYLE` | `openfreemap`, `liberty`. A geração real requer `GEOGRID_MAP_PROVIDER_COMMERCIAL_USE_APPROVED` |
| Capacidade e Live | Manter a capacidade aprovada e Live inativo no ensaio comercial |

Aprovar a janela somente após verificar backups, grants efetivos, versão n8n, isolamento de destinos, smoke 20, matriz de autorização e rollback. A aprovação do Standard 100 requer confirmação contratual da tarifa da conta e reserva vinculada à profundidade. Qualquer canário pago exige autorização própria.

## Auditoria autorizada — somente leitura

```bash
sudo docker exec "$HML_APP_CONTAINER" python -m app.prospect_audit --operator "$OPERADOR_APROVADO" --format json
```

Esse comando conta as empresas já persistidas e suas observações autorizadas. Para pesquisas disponíveis para recuperação, pagine as prévias Live e Standard conforme o [runbook de recuperação](GTM-PROSPECTING-HISTORICAL-RECOVERY.md). Uma prévia conta chaves potencialmente recuperáveis em uma pesquisa. Seus totais não devem ser somados como empresas novas sem conciliar aliases, duplicidades entre pesquisas e registros existentes. Pesquisas incompletas, pontos sem resultados armazenados, registros Standard sem identidade forte, Standard sem lote de propriedade demonstrável e posições acima da profundidade efetivamente coletada podem ficar fora da recuperação.

Para fechar a autorização de 100 durante uma janela de rollback aprovada, desative primeiro a admissão no aplicativo e execute no PostgreSQL HML identificado:

```bash
sudo docker exec -i "$HML_PG_CONTAINER" psql -X -U "$HML_DB_ADMIN" -d "$HML_DB" -v ON_ERROR_STOP=1 <<'SQL'
BEGIN;
SELECT pg_advisory_xact_lock(1847219, 1);
UPDATE public.geogrid_standard_depth_tariffs SET enabled=false WHERE depth=100;
COMMIT;
SQL
```

O [rollback V2](GTM-ROLLBACK.md) usa a proteção ASGI ensaiada. Para o digest anterior com dados segregados, monte o módulo somente leitura e adapte o comando do serviço verificado para `python -m uvicorn rollback_guard:app --host 0.0.0.0 --port 8000`, mantendo porta e diretório reais da imagem. Valide o 503 de toda a administração comercial antes de expor a réplica. O [smoke Liberty real](GTM-PDF-RENDERING-FIX.md) deve rodar no ambiente externo autorizado.
