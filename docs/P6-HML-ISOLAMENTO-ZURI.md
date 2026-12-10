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
| FastAPI | `asterix_voip_geogrid-pdf-hml_geogrid-pdf-hml-data:/data`, `GEOGRID_DB=/data/geogrid.db`, alias de rede exclusivo `asterix_voip_geogrid-pdf-hml`, porta privada 8000 |
| Reconciliador | Mesmo volume e caminho; imagem FastAPI; `python -m app.express_reconciler`; DSN somente para o proxy e o papel `zuri_hml_reconciler` |
| n8n | `geogrid-n8n-hml-data:/home/node/.n8n`, criptografia própria, nenhuma porta publicada |
| Mock | Sem volume de dados. `zuri-hml-provider-mock:8081` e alias `places.googleapis.com` com TLS e CA de fixture para a busca feita pelo FastAPI |
| PgBouncer | Sem volume de dados. Config não secreta em `/etc/pgbouncer/pgbouncer.ini`; arquivo de autenticação restrito em `/run/secrets/zuri_hml_pg_users` |

O volume HML existente deve ser preservado integralmente. A configuração
padrão do verificador usa seu nome real. O teste do Swarm reprova se o
FastAPI HML anterior ou qualquer outro contêiner ainda o mantiver ativo.
Só reutilize esse volume após snapshot consistente, confirmação do
`GEOGRID_DB` e autorização de handoff dos escritores HML. Este PR não
autoriza parar o serviço atual. Se for necessário mantê-lo rodando,
prepare uma cópia em volume distinto, com plano e pré-validação próprios.
Não crie um volume vazio sob outro nome para substituir os dados.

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
docker volume inspect asterix_voip_geogrid-pdf-hml_geogrid-pdf-hml-data --format '{{.Name}} {{.Driver}}'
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
# Com a campanha sintética e o teto aprovados, ainda com o ingresso fechado:
python3 scripts/p62_hml_isolation.py database --activation-limit 0.01 --campaign "$HML_SYNTHETIC_CAMPAIGN"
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

## Gate de capacidade e retenção — inventário de 09/12/2026

Ubuntu Server, Docker 29.3.0 e Swarm de nó único
`cportal-agenciazuri` (Ready/Active/Leader). RAM total 3,8 GiB, disponível
2,3 GiB. Swap 3,8 GiB, com 414 MiB em uso. Raiz de 37 GB, 28 GB usados,
6,6 GB disponíveis e 82% ocupados. Docker registrou 18 imagens
(13 associadas), 14,34 GB de imagens, 10,17 GB potencialmente recuperáveis,
23 contêineres (12 ativos), 122,7 MB de camada de escrita, três volumes
(um ativo), 806,2 MB em volumes e cache de build zero.

### Persistência e preservação

| Serviço confirmado | Origem | Montagem |
| --- | --- | --- |
| FastAPI produção | `asterix_voip_geogrid_geogrid-data` | `/data` |
| FastAPI HML atual | `asterix_voip_geogrid-pdf-hml_geogrid-pdf-hml-data` | `/data` |
| PostgreSQL compartilhado | bind `/etc/easypanel/projects/asterix_voip/geogrid-postgres/data` | `/var/lib/postgresql/data` |

A ausência de volume nomeado no PostgreSQL é esperada. Preserve o bind.
Compare `SHOW data_directory` com seu destino. O backup lógico é
`pg_dump -Fc` **somente de `geogrid_homologacao`**, com checksum e
restauração testada em PostgreSQL 16 descartável. Não copie os arquivos
do PostgreSQL ativo como backup e não altere `geogrid_queue` ou o serviço
compartilhado. Confira o caminho efetivo do `GEOGRID_DB` dos dois
FastAPI, o volume do reconciliador e a consistência do backup SQLite
antes de autorizar a instalação.

### Imagens, camadas e rollback

| Objeto reportado | Classificação inicial |
| --- | --- |
| `easypanel/asterix_voip/geogrid:latest` e `easypanel/asterix_voip/geogrid-pdf-hml:latest` | Ativas, 3,8 GB brutos cada e **2,694 GB compartilhados**. Preservar ambas. Resolver tags para IDs/digests atuais. |
| `smart-grid-rollback:20261128-113930` e `easypanel/asterix_voip/geogrid:rollback-1e589d9` | 3,78 GB brutos cada, sem contêiner associado segundo o inventário. Preservar até comprovar recuperação e sucessor aprovado. |
| `zuri/geogrid:pre-go-p512b2-20261208` | 3,8 GB brutos, contêiner parado associado. Preservar imagem e contêiner enquanto a função de recuperação estiver aberta. |
| `smart-grid-homolog-mock:1.1` e `:1.0` | 74,1 MB brutos cada. Priorizar a versão aprovada por digest. A outra é candidata à análise, inclusive para rollback. |
| Contêineres históricos e volumes Mautic, cerca de 806 MB | Candidatos à identificação de proprietário e finalidade. Preservar todos. |

O scanner lista os IDs, tags e volumes reais, e cruza contêineres
inclusive parados, specs atuais, PreviousSpec e histórico Swarm com
uma lista de retenção fornecida pelo operador. `docker system df -v`
separa tamanho compartilhado e exclusivo. O relatório não declara
nenhum objeto dispensável. Um candidato só passa à lista de remoção
manual após verificar dependências fora do nó, recuperar o artefato
por digest e obter aprovação do proprietário. Não some 3,8 GB por
tag, não trate a coluna recuperável como livre e não faça limpeza
automática, inclusive prune. Os 6,6 GB são o único espaço livre informado.

Use um único digest FastAPI aprovado para API e reconciliador. O reuso
sem pull exige imagem local por digest e evidência de que contém o código
P6.2/P6.3 aprovado e o suporte Chromium. Um `:latest` ativo não prova
compatibilidade. Reutilize a imagem mock e a versão n8n já disponível
quando seus digests forem aprovados. HML usa instância n8n única, sem
modo fila ou réplicas adicionais. PgBouncer permanece obrigatório para
o isolamento do banco compartilhado.

### Orçamento e decisão

Estimativa inicial de engenharia, a validar fora da VPS: FastAPI sem
renderização 180–300 MiB, Chromium/WebGL incremental 450–800 MiB,
n8n 300–500 MiB, reconciliador 90–160 MiB, mock e PgBouncer juntos
60–120 MiB. Total simultâneo estimado **1.080–1.880 MiB**. São
intervalos de planejamento, não limites medidos. Comece com uma
renderização e um diagnóstico sintético por vez e uma réplica por
serviço. Só defina limites Docker após medir o pico com Chromium e
a variação da produção em janela representativa. Some o pico HML,
a variação da produção e folga do sistema/recuperação. Swap não é
capacidade para esse gate. Se houver pressão de swap, OOM ou falta
de medição, interrompa e ajuste o plano.

No disco, some por filesystem **camadas adicionais medidas**, pico
temporário de pull/descompactação, dump, restauração descartável
(inclua índices e WAL), logs, SQLite/PDFs, volume interno do n8n,
incremento de rollback e crescimento de produção. Use o tamanho
observado de um dump/restauração equivalente. Aplique retenção e
limite de logs para medir o crescimento. Como exemplo, uma imagem
3,8 GB totalmente nova já consumiria parte substancial dos 6,6 GB
antes do backup, restauração, scratch e margens. Se o digest já
estiver local, o incremento da imagem pode ser zero. O cálculo
continua dependente dos demais itens e dos filesystems reais. Faça
o pull ou ensaio em host descartável, não na VPS durante o preflight.
A restauração pode ocorrer fora da VPS, contabilizada em seu próprio
filesystem verificado pelo operador.

**NO-GO para instalação com o inventário atual.** Não está demonstrado
que o pico cabe sem concorrer com produção nem que dump, restauração,
artefatos e reserva de rollback cabem nos filesystems disponíveis.
Não é possível concluir se a ampliação do disco é necessária antes
da medição incremental. O script retorna PASS/0 para plano medido
que cabe, WARNING/1 se faltar evidência e FAIL/2 quando os recursos
são insuficientes. WARNING mantém o gate fechado.

### Próxima inspeção somente leitura para liberar o gate de backup

Na VPS, a partir do checkout deste PR, use aliases previamente
autorizados e arquivos privados. Os comandos não imprimem DSNs:

```sh
python3 scripts/p62_hml_capacity.py --retain-images /caminho/rollback-digests.txt
df -B1 / /etc/easypanel/projects/asterix_voip/geogrid-postgres/data
psql -X 'service=zuri_hml_readonly' -v ON_ERROR_STOP=1 \
  -c "BEGIN READ ONLY; SELECT current_database(), pg_database_size(current_database());
      SHOW data_directory; ROLLBACK;"
```

Se a role de leitura não puder ver `data_directory`, peça ao operador
do banco que confira a mesma consulta e devolva apenas destino e
tamanho. Para as três imagens relevantes use também
`docker image inspect --format '{{.Id}} {{json .RepoDigests}} {{json .RootFS.Layers}}' IMAGEM`
e compare o digest com a imagem homologada. Execute
`docker service inspect --format '{{json .Spec.TaskTemplate.ContainerSpec.Mounts}}' SERVIÇO`
para conferir mounts. O scanner informa somente `PGDATA` e
`GEOGRID_DB` das variáveis observadas, sem imprimir o ambiente inteiro.

Para avaliar o orçamento, execute novamente com `--plan /caminho/plano.json`.
O JSON contém `evidence` (referência às medições), `persistence_verified`
(booleano), `memory_bytes` (bytes positivos para `hml_peak`,
`production_growth`, `os_headroom`) e `disk`. Para cada chave de disco
especifique `{"path":"/diretorio-real-existente","bytes":N}`:
`image_increment`, `pull_scratch`, `backup`, `restore`, `sqlite_pdf`
(inclua volume n8n), `logs`, `rollback_increment` e `production_growth`.
Só `image_increment` e `rollback_increment` aceitam zero com reuso
documentado. Se a restauração for externa, valide seu orçamento no
host de restauração e represente como evidência separada. Não use um
diretório fictício para declarar capacidade local. Valide também na
aprovação final os limites e os picos de cada serviço ativo.

### SQLite confirmado na inspeção (serviços atuais)

| Serviço | Contêiner observado | Caminho efetivo | Arquivo principal |
| --- | --- | --- | --- |
| `asterix_voip_geogrid` | `cd71c43e4194` | `/data/geogrid.db` no volume de produção | 2.383.872 bytes |
| `asterix_voip_geogrid-pdf-hml` | `8c8dce7aec3e` | `/data/geogrid.db` no volume HML | 2.297.856 bytes |

O volume HML também contém `geogrid-seed.db`, `geogrid-seed.db-wal`
e `geogrid-seed.db-shm`. Preserve todos. O tamanho do arquivo principal
sozinho não mede todo o volume nem prova consistência do backup.

A configuração proposta mantém **`GEOGRID_DB=/data/geogrid.db`** e
prioriza o volume HML existente, sem sobrescrever dados. Antes do
handoff autorizado, capture backup consistente com a API de backup
do SQLite e execute `PRAGMA integrity_check` na cópia. Preserve também
um snapshot completo do volume com escritores HML quiescentes,
incluindo WAL/SHM e seed. Não apague, substitua ou faça checkpoint dos
arquivos ativos como parte da inspeção. Teste restauração em volume
descartável, compare checksums e confirme que FastAPI e reconciliador
enxergam o mesmo arquivo autorizado somente após desligar o escritor
HML antigo na janela aprovada. Se o escritor antigo precisar permanecer,
use uma restauração consistente em **volume independente**, com teste
e rollback próprios. A separação comprovada entre os dois serviços
atuais não constitui evidência dos mounts dos serviços futuros.

Para liberar o backup restaurável faltam confirmar o destino de
`SHOW data_directory`, tamanho real do banco HML para dimensionar o
dump, espaço dos filesystems de backup/restauração, e janela aprovada
para snapshot HML e verificação de integridade da restauração. A
produção fica fora da janela. Depois, valide os mounts reais da nova
pilha e a ausência de escritor legado antes de abrir ingresso.

Exemplo para dimensionamento, sem valor de aceite: se as medições
resultarem em 0,5 GB de dump, 1,5 GB de restauração local, 0,5 GB
temporários de pull, 0,3 GB para SQLite/PDF/n8n, 0,2 GB de logs,
0,8 GB de crescimento de produção e 0,3 GB adicionais para rollback,
o subtotal será **4,1 GB**. Com digest FastAPI já local, compare esse
subtotal mais os incrementos medidos de mock, n8n e proxy com o
filesystem. Se o FastAPI exigir outros 3,8 GB exclusivos, o mesmo
cenário sobe para **7,9 GB** antes desses incrementos e excede os
6,6 GB reportados. Se os artefatos estiverem em filesystems distintos,
não transfira a folga de um filesystem para o outro.

O verificador lê a configuração efetiva do processo reconciliador
no próprio contêiner e valida banco, usuário, host e porta sem
imprimir o DSN. O entrypoint deve terminar com `exec` do processo.
Para cumprir o teste de privilégios, revise os grants em
`geogrid_homologacao` e remova `EXECUTE` herdado de `PUBLIC` nas
funções de administração listadas pelo preflight, somente após
autorizar a janela e confirmar consumidores HML. A prova em lote
fica restrita ao reconciliador, ressalvados o proprietário da função
e os superusuários do cluster. Não conceda a role a outros logins.
