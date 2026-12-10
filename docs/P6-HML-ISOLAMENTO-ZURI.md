# P6.2/P6.3 — Isolamento HML na VPS ZURI

Este é um plano de instalação, com pontos de aprovação. O PR #11 contém a P6.2 e o PR #13 contém a P6.3. Use imagens por digest construídas dos SHAs aprovados após integrar na ordem #10, #11, #13. O candidato PostgreSQL já foi ensaiado em cópia descartável.

## Sequência operacional e tipo de ação

| Ordem | Etapa | Tipo e condição |
| --- | --- | --- |
| 1 | Inspeção inicial na VPS e verificação dos aliases PostgreSQL | Somente leitura |
| 2 | Backup de `geogrid_homologacao` | Leitura no banco, com gravação de arquivo privado |
| 3 | Restauração de teste | Escrita somente no PostgreSQL descartável, fora do cluster compartilhado |
| 4 | Criar overlay, volumes e proxy HML | Mudança HML após aprovação 1 |
| 5 | Validar topologia, configuração do proxy e separação dos destinos antes do DDL | Somente leitura. A checagem completa `swarm` é repetida depois da instalação dos serviços, com ingressos fechados |
| 6 | Aplicar 012 → 013 → 014 em `geogrid_homologacao` | DDL, com autorização específica e conferência do banco na própria sessão |
| 7 | Instalar FastAPI, reconciliador, n8n e simulador HML | Mudança HML. Workflows inativos e gates fechados até concluir os checks `swarm` e `database` |
| 8 | Smoke P6.2 + P6.3 com simuladores | Escrita em ambiente isolado, após aprovação 2 |
| 9 | Rollback, se necessário | Mudança restrita aos serviços HML. Preservar volumes, ledger e produção |

Este PR parte da P6.2. Para executar `webgl` e o smoke combinado,
use o script deste pacote com `--root` apontando para o checkout
integrado que inclui a P6.3 e suas fixtures. A branch P6.2 sozinha
serve aos checks de preparação, workflows, Swarm e banco.

## Topologia

```mermaid
flowchart LR
  subgraph Hoje
    A["Rede A compartilhada"] --- PR["FastAPI produção"]
    A --- OLD["FastAPI HML atual"]
    A --- PG["PostgreSQL 16"]
    A --- N["n8n atual"]
    A --- M["Simulador atual"]
    B["Rede B"] --- PR
    B --- OLD
    B --- PG
    C["Rede C"] --- N
    N -->|"credencial atual / callbacks produção"| PR
    N -->|"geogrid_queue"| PG
  end
  subgraph Nova_overlay_HML["Nova overlay privada zuri-hml-p62"]
    NH["n8n HML / 01–04"] --> FH["FastAPI HML / alias exclusivo"]
    NH --> MH["Mock HML"]
    FH --> MH
    FH --- V["SQLite e PDFs / volume HML"]
    R["Reconciliador"] --- V
    R --> P["PgBouncer HML"]
    NH --> P
  end
  P -->|"único alias, geogrid_homologacao"| PG
```

A overlay HML será interna e não attachable. Somente o PgBouncer cruza a fronteira, com uma segunda interface na A e encaminhamento IP desligado. Ele não oferece túnel HTTP ou TCP genérico. Os demais serviços novos têm apenas a overlay HML, sem portas publicadas e sem rota padrão IPv4 ou IPv6. Não adicione A/B/C a FastAPI, n8n, mock ou reconciliador. Nenhum serviço existente precisa ser reconectado, pausado ou reinicializado. A fase inicial não publica o domínio HML. Use um runner descartável na overlay para os testes.

**Reuso.** PostgreSQL compartilhado, banco `geogrid_homologacao`, imagens FastAPI/n8n, códigos do simulador, workflow 01–04, reconciliador e renderer Basic. Reutilizar a imagem do mock evita deslocar o simulador preso à A. A instância atual do n8n, a credencial atual, `geogrid_queue` e todo volume existente de produção ficam intactos.

**Novos serviços.** `zuri-hml-fastapi`, `zuri-hml-n8n`, `zuri-hml-provider-mock`, `zuri-hml-reconciler` e `zuri-hml-pg`. O PgBouncer é o único componente de infraestrutura adicional além da própria pilha HML. Não há segundo servidor PostgreSQL nem armazenamento de objetos adicional.

## A. Preparação sem aplicar na VPS

No checkout aprovado, gere os JSONs desativados. As verificações comparam todos os nodes e conexões com a versão esperada, incluindo as expressões HTTP dinâmicas e a política sem redirects.

```sh
python3 scripts/p62_hml_isolation.py prepare --directory hml-import
python3 scripts/p62_hml_isolation.py verify --directory hml-import
```

Crie credenciais novas, em um cofre próprio, e registre **somente IDs** em um manifesto privado com as chaves JSON `postgres`, `google`, `dataforseo`, `callback`. Guarde a evidência da criação na instância HML e confirme a procedência de cada segredo. O script verifica IDs vinculados e nomes de secrets, mas nomes e IDs, sozinhos, não comprovam os valores. Não importe credenciais, dumps do n8n ou volumes de produção. Use secrets Swarm `zuri_hml_*` montados. Se a aplicação espera variáveis, o entrypoint HML deve lê-las dos arquivos aprovados no startup, sem `set -x` ou impressão. Fixe as imagens e esse entrypoint por digest.

| Serviço novo | Volume e configuração |
| --- | --- |
| FastAPI | `geogrid-pdf-hml-data:/data`, `GEOGRID_DB=/data/geogrid-hml.sqlite`, alias de rede exclusivo `asterix_voip_geogrid-pdf-hml`, porta privada 8000 |
| Reconciliador | Mesmo volume e caminho; imagem FastAPI; `python -m app.express_reconciler`; DSN somente para o proxy e o papel `zuri_hml_reconciler` |
| n8n | `geogrid-n8n-hml-data:/home/node/.n8n`, criptografia própria, nenhuma porta publicada |
| Mock | Sem volume de dados. `zuri-hml-provider-mock:8081` e alias `places.googleapis.com` com TLS e CA de fixture para a busca feita pelo FastAPI |
| PgBouncer | Sem volume de dados. Config não secreta em `/etc/pgbouncer/pgbouncer.ini`; arquivo de autenticação restrito em `/run/secrets/zuri_hml_pg_users` |

FastAPI e reconciliador usam a restrição `node.labels.zuri_hml_data==true`, com um único nó elegível e uma réplica por serviço, para compartilhar o SQLite local. Os PDFs são blobs no SQLite HML. O worker deve usar volume dedicado, mesmo ao restaurar snapshot.

O PgBouncer usa uma réplica e uma única entrada em `[databases]`. Use a imagem pinada com comando `pgbouncer /etc/pgbouncer/pgbouncer.ini` e com `net.ipv4.ip_forward=0` e `net.ipv6.conf.all.forwarding=0` no namespace. Ausência de wildcard, ausência de administração pública e SCRAM são requisitos verificáveis.

```ini
[databases]
geogrid_homologacao = host=asterix_voip_geogrid-postgres port=5432 dbname=geogrid_homologacao

[pgbouncer]
listen_addr = *
listen_port = 6432
auth_type = scram-sha-256
auth_file = /run/secrets/zuri_hml_pg_users
pool_mode = session
max_client_conn = 32
```

O proxy deve aceitar somente os novos logins `zuri_hml_n8n` e `zuri_hml_reconciler`. Nenhum DSN de aplicação aponta diretamente ao PostgreSQL compartilhado. Se `PUBLIC` permite `CONNECT` em `geogrid_queue`, a rejeição do proxy e a ausência de caminho direto continuam obrigatórias. Não altere ACL de produção nem adicione regras permissivas ao serviço PostgreSQL compartilhado.

## B. Ordem na VPS com aprovações explícitas

### 1. Leitura, backup e restauração

```sh
ssh zuri@187.102.163.164
cd /caminho/do/checkout-aprovado
set -eu
set +x
umask 077
docker service ls --format '{{.Name}} {{.Replicas}}' | grep -E 'geogrid|n8n'
for id in rumw9iop1icqzo80k686u9oyo ox61kxx2pnc7g75o45wtd617t 0o5tpc7rkzf6jrog1g6l4hqv2; do
  docker network inspect --format '{{.Id}} {{.Name}} {{.Driver}} {{.Internal}}' "$id"
done
test "$(psql -X 'service=zuri_hml_backup' -Atc 'SELECT current_database()')" = geogrid_homologacao
backup="geogrid_homologacao-$(date -u +%Y%m%dT%H%M%SZ).dump"
pg_dump -Fc --dbname='service=zuri_hml_backup' --file="$backup"
pg_restore --list "$backup" >/dev/null
sha256sum "$backup"
```

A conferência do índice do dump não substitui o teste de restauração. Em PostgreSQL 16 descartável e vazio, fora do cluster compartilhado, configure `service=zuri_hml_restore` apontando a `geogrid_p62_clone` e execute `pg_restore --exit-on-error --no-owner --no-privileges --dbname='service=zuri_hml_restore' "$backup"`. Confira tabelas e funções. Use dados sintéticos em testes funcionais e manuseie backups com o sigilo dos dados originais.

**Aprovação 1.** Operador confirma backup restaurável, destino de todos os aliases, digest das imagens, procedência das credenciais e desenho de rede. Antes dessa decisão, execute apenas as leituras e prepare os arquivos.

### 2. Depois de aprovação para criar a overlay e aplicar o DDL HML

```sh
docker network create --driver overlay --internal --opt encrypted zuri-hml-p62
docker node update --label-add zuri_hml_data=true "${HML_SWARM_NODE:?}"
docker volume create geogrid-pdf-hml-data
docker volume create geogrid-n8n-hml-data

test "$(psql -X 'service=zuri_hml_owner' -Atc 'SELECT current_database()')" = geogrid_homologacao
for version in 012 013 014; do
  psql -X 'service=zuri_hml_owner' -v ON_ERROR_STOP=1     -c 'DO $guard$ BEGIN IF current_database() <> $db$geogrid_homologacao$db$ THEN
        RAISE EXCEPTION $msg$Destino incorreto$msg$; END IF; END $guard$;'     -f migrations/postgresql/"$version"-*.sql
done
psql -X 'service=zuri_hml_readonly' -v ON_ERROR_STOP=1 -f scripts/p62_hml_preflight.sql
```

Crie os dois logins exclusivos, sem associação a papéis de produção, ACL global, superuser, criação de DB ou roles. Conceda ao reconciliador apenas `CONNECT`, `USAGE` do schema e `EXECUTE` em `public.geogrid_express_settled_batch(uuid[], text[])`. Para o n8n, use a lista de funções dos JSONs e dependências SQL, testada sob seu login no clone. Os invocadores precisam dos DML necessários em fila, tarefas, journal, ledger e log, leitura de política e inserção via trigger no outbox. Não conceda cancelamento, prova em lote, despacho CRM, alteração de esquema ou privilégios em `geogrid_queue`. Revise também a herança de `PUBLIC` no banco HML. A role de migração jamais é credencial de serviço.

### 3. Instalar serviços fechados no EasyPanel

- [ ] Criar FastAPI HML com ingressos e geração desligados. Fixar imagem, alias, volume e nó. Proibir host binds, Docker socket, extras hosts, capacidades adicionais e redes herdadas. Se o EasyPanel adicionar a A automaticamente, interromper e usar um serviço Swarm novo com associação explícita.
- [ ] Instalar reconciliador com a mesma imagem, segredo novo e volume compartilhado. Os DSNs usam `zuri-hml-pg:6432/geogrid_homologacao`.
- [ ] Criar n8n HML com banco interno SQLite e volume novo. Sem publicação de portas ou dados de execução. Usar URL privada `http://zuri-hml-n8n:5678`.
- [ ] Configurar mock HML com chaves fictícias, TLS e CA da fixture. O FastAPI usa `GEOGRID_BUSINESS_FINDER_PROVIDER=google_places` com chave fictícia e o alias DNS resolve ao mock local. Manter `ZURI_COMMERCIAL_SIMULATOR_ENABLED=false` para que o Express passe pelo n8n. Com WebGL, use os recursos de mapa locais do smoke e egress fechado.
- [ ] Configurar `ZURI_N8N_LEADS_WEBHOOK_URL=http://zuri-hml-n8n:5678/webhook/zuri-smart-grid-hml/leads` e o par `ZURI_N8N_STATUS_WEBHOOK_URL` terminado em `/status`. Manter `ZURI_COMMERCIAL_DIAGNOSTICS_ENABLED=false`, `ZURI_N8N_EXPRESS_PIPELINE_ENABLED=false` e `GEOGRID_EXPRESS_BASIC_PDF_ENABLED=false` até o gate.

## C. Gate PASS/FAIL e checklist n8n

```sh
python3 scripts/p62_hml_isolation.py swarm
# Em runner descartável da overlay, sem rota externa, com aliases psql e secrets HML:
python3 scripts/p62_hml_isolation.py database
# Na imagem FastAPI do HML, com o checkout e as fixtures de teste disponíveis:
python3 scripts/p62_hml_isolation.py webgl --root /app --map-assets /map-fixtures
```

Execute `database` somente após `swarm` aprovar a configuração efetivamente montada. A prova negativa é rejeição específica pelo proxy para `geogrid_queue`; timeout ou senha inválida não contam como PASS. O teste de DB valida o destino, papéis, privilégios e objetos 012–014. O teste de rede verifica o namespace efetivo de cada tarefa HML, o membro intermediário e as rotas. Não envie HTTP, credenciais, consultas ou callbacks aos provedores e à produção para testar bloqueio. Evidencie que DNS da aplicação encaminha Places apenas ao IP do mock na overlay e que o callback resolve apenas ao IP do FastAPI HML. Se a sobreposição ou DNS não for comprovada, NO-GO.

- [ ] Montar o diretório `hml-import` somente leitura na instância HML e executar `n8n import:workflow --separate --input=/import/hml` e `n8n list:workflow` no contêiner HML. Rejeitar qualquer ID existente antes da primeira importação.
- [ ] Vincular apenas credenciais HML. Exportar cada workflow depois de vincular, mantendo nomes de arquivos correspondentes, e executar `python3 scripts/p62_hml_isolation.py verify --directory hml-export --bindings hml-credential-ids.json`. Execute a exportação de workflow, sem exportar credenciais. Se o n8n normalizar os nodes, revise a diferença até a verificação passar.
- [ ] Manter 05–06 ausentes. Confirmar `01/04` com paths exclusivos e `02/03` sem gatilhos em execução durante a revisão. Atualizar apenas a instância nova.
- [ ] Verificar logs e secrets por procedência e nomes, sem despejar variáveis, definição de credencial ou corpos de execução. Confirme que SQL, controle do ledger e configuração de retry ficam no banco HML.

**Aprovação 2.** Todos os checks estruturais e de runtime devem passar. Depois autorize somente o smoke com fixtures. Use o cenário combinado versionado com os overlays `compose.yaml`, `compose.p62.yaml` e `compose.p63.yaml`, em projeto descartável de rede interna, conforme [o runbook combinado](P6-SPRINT-INTEGRACAO.md). Ele termina com PASS apenas se P6.2 e P6.3 passarem, incluindo Chromium/WebGL, PDF Basic de uma página, titularidade, revogação e reaproveitamento do mesmo arquivo. Use o comando completo da seção “Primeiro smoke combinado”, sem credenciais reais. Erro de WebGL, de ledger, de acesso cruzado ou de retry é NO-GO. Na VPS, valide o renderer na imagem e nó HML selecionados com a mesma cartografia local. Caso o smoke integrado passe só em outro Chromium, não contabilize WebGL da instalação como aprovado.

**Aprovação 3.** Só após aceitar o smoke, ativar as versões HML de 01–04 e ingressos privados monitorados, com simuladores e bloqueios ainda ativos. Dados sintéticos apenas. Canário pago e publicação pública exigem autorizações separadas.

## Rollback

Fechar o ingresso HML. Desativar apenas workflows HML e parar reconciliador/worker HML antes de restaurar as imagens compatíveis. Se houver IDs simulados persistidos, preservar journal, reservas, SQLite, PDFs e logs de verificação. Não remover redes A/B/C, os volumes ou serviços de produção, nem executar `down --volumes` na pilha persistente. Deixar 012–014 aditivas. Qualquer restauração deve apontar a um banco HML descartável ou destino autorizado e identificado. Em caso de aparente contato com produção, parar os serviços HML e investigar sem repetir a requisição.
