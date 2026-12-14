# P0 | Credencial operacional dos workflows 02 e 03

**Proposta para aprovação.** O operador confirmou que os nós principais ativos usam `geogrid` em `asterix_voip_geogrid-postgres:5432/geogrid_queue`. Essa role é superusuária. A credencial de homologação é separada e fica fora desta mudança.

Os exports de 02 (`loc2fjlj6X4JSG8s`, 13 nós PostgreSQL) e 03 (`klP02zKE5nKZjn2S`, 10 nós PostgreSQL) apontam para `aBRZdfQW8FZrm1Ay`. Confira a mesma referência nas versões ativas antes da janela. Os exports disponíveis de 01 e 04 têm referências de importação genéricas. O inventário de outros consumidores ativos é uma pendência da VPS. Não editar a credencial compartilhada e não alterar quem mais a usa.

## O que o pacote instala

- `install-worker.sql` cria o login dedicado `p0_worker` inicialmente NOLOGIN, sem senha e sem atributos administrativos. A role de execução `p0_worker_executor` também tem NOLOGIN. O worker não é membro dela e não é proprietário de tabelas.
- O esquema `p0_worker_api` expõe 17 assinaturas específicas dos exports, com EXECUTE restrito. As funções originais permanecem intactas. A sessão do worker, nessa base, procura primeiro o novo esquema. Os wrappers fixam `search_path` seguro e chamam as funções originais qualificadas. O instalador aborta se a área de nomes `public` puder ser escrita por uma role fora da base de confiança, se houver colisão de nomes ou se faltar uma assinatura.
- O login lê diretamente apenas as quatro colunas de `geogrid_requests` que o 03 usa na recuperação após reinício. A role executora sem login tem as permissões dos caminhos conhecidos, incluindo remoção de pontos preparados antes do envio e gravação dos eventos internos de status da fila antiga. Isso não ativa consumidores de CRM.
- A guarda por UUID permanece no caminho original de reserva e autorização. A instalação da credencial é independente da habilitação do Standard manual.

## Checklist antes de apresentar a troca para aprovação

- [x] Backup PostgreSQL de produção com checksum e restauração em banco descartável.
- [x] Backup SQLite de produção com checksum e abertura de cópia descartável, `PRAGMA integrity_check` aprovado e 22 tabelas. [Evidência e caminho](P0-CANARY-PRODUCTION-CHECKS.md#evidência-do-backup-sqlite-de-produção).
- [ ] Reconferir o arquivo SQLite e seu checksum antes da janela efetiva de implantação.
- [ ] Fechar o inventário de credenciais nas revisões ativas de 02 e 03 e registrar os outros workflows que usam a credencial compartilhada.

As aprovações para troca controlada, instalação ou habilitação e execução paga continuam separadas.

## Sequência proposta

1. Na VPS, confira os IDs internos das credenciais de todos os nós PostgreSQL das duas **revisões ativas** e os demais workflows que usam a credencial antiga. Registre as associações e as revisões para rollback. Compare as funções com as referências homologadas e revalide fila, leases, reservas, recibos incertos, imagem e saúde da VPS.
2. Reconfirme o checksum do backup restaurável de `geogrid_queue`. Reconfirme também o [arquivo SQLite de produção já validado](P0-CANARY-PRODUCTION-CHECKS.md#evidência-do-backup-sqlite-de-produção) e seu checksum antes da janela.
3. Após aprovação específica, mantenha o Standard manual desabilitado, confirme `PG_ID` e aplique somente a camada operacional:

   ```bash
   sudo docker exec -i "$PG_ID" sh -c 'exec psql -X -U "${POSTGRES_USER:-postgres}" -d geogrid_queue -v ON_ERROR_STOP=1 -f -' < scripts/p0-canary/install-worker.sql
   sudo docker exec -it "$PG_ID" sh -c 'exec psql -X -U "${POSTGRES_USER:-postgres}" -d geogrid_queue -v ON_ERROR_STOP=1'
   ```

   Registre a senha pelo comando interativo `\password p0_worker`, com `password_encryption` em `scram-sha-256`. Mantenha a senha no cofre ou no campo da credencial n8n. Use `ALTER ROLE p0_worker LOGIN;` apenas quando a credencial nova puder ser configurada no n8n na janela aprovada. O script não contém senha de produção.

4. Crie uma credencial nova para `p0_worker`, com o host e banco de produção confirmados. Restrinja seu compartilhamento aos responsáveis por 02 e 03. Confira a conectividade e a identidade por consulta de leitura. As permissões de objetos são concedidas apenas em `geogrid_queue`. O PostgreSQL pode conceder CONNECT implicitamente por PUBLIC em outros bancos. Se a política exigir isolamento também na conexão, audite a ACL e o pg_hba para a nova role antes de liberar LOGIN. Não revogue CONNECT globalmente.

   ```sql
   BEGIN READ ONLY;
   SELECT current_database(), session_user, current_user, current_setting('search_path'),
          to_regprocedure('geogrid_authorize_task_post(uuid,uuid,text)') =
          to_regprocedure('p0_worker_api.geogrid_authorize_task_post(uuid,uuid,text)') AS usa_wrapper,
          has_table_privilege(current_user,'public.geogrid_budget','UPDATE') AS dml_direto,
          has_parameter_privilege(current_user,'session_replication_role','SET') AS muda_replicacao;
   ROLLBACK;
   ```

5. Somente na janela aprovada, impeça sobreposição de execuções e aguarde drenar o trabalho em trânsito. Troque apenas os vínculos dos nós PostgreSQL de 02 e 03 identificados no inventário e publique as duas revisões como unidade operacional. Preserve SQL, caminhos HTTP, cadência, IDs e todas as demais credenciais. Confira nas novas revisões que todos os nós financeiros usam a credencial nova. Verifique que não há uma segunda cópia ativa dos workflows. Valide saúde da fila e do polling com Standard fechado.
6. Após as validações de produção, aprove separadamente a guarda e o orçamento de US$ 0,009 conforme o [runbook](P0-SMART-GRID-RELEASE-READINESS-20261214.md). Faça apenas a prévia sem cobrança. Confirme preço externo e crédito atuais. O UUID e a execução paga exigem outra autorização. Não abra capacidade para outras empresas até conciliar o primeiro canário.

## Rollback

1. Feche a entrada Standard pelo EasyPanel e pelo `disable.sql`. Preserve o trigger por UUID, a fila, o ledger e o journal. Se houver recibo incerto, reconcilie antes de decidir qualquer reenvio.
2. Drene as execuções que usam o worker novo e restaure os vínculos/revisões anteriores de 02 e 03 em janela autorizada, sem mexer nos outros consumidores. Não reabra Standard manual sobre a credencial superusuária.
3. Somente depois de restaurar os vínculos, revogue o login dedicado com `ALTER ROLE p0_worker NOLOGIN;` e confirme zero sessões da role. Para remover a instalação, aplique `remove-worker.sql` no mesmo banco. O script requer Standard desligado, login fechado e ausência de sessões. É exclusivo para as duas roles criadas pelo pacote. Não reutilize essas roles para outros objetos, serviços ou bancos.

   ```bash
   sudo docker exec -i "$PG_ID" sh -c 'exec psql -X -U "${POSTGRES_USER:-postgres}" -d geogrid_queue -v ON_ERROR_STOP=1 -f -' < scripts/p0-canary/remove-worker.sql
   ```

O ensaio documentado em [n8n isolado](P0-N8N-ISOLATED-REHEARSAL.md) usa login equivalente, sem acesso a produção ou aos provedores. O checklist de instalação não autoriza implementação na VPS.
