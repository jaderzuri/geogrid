# Standard Normal manual | preparação para 14/12/2026

**NO-GO para deploy e execução paga até fechar as verificações de produção.** Este pacote não depende de Express, Landing ou PDF automático. A base é a main em `5b8c3f56af556e3b331638f77eb6c8a89124fcea`. Os hashes de três arquivos centrais na VPS coincidem com essa referência. A imagem em execução não publica a revisão no rótulo OCI, portanto o SHA integral do build segue sem comprovação.

## Evidências e limites

- Backup PostgreSQL de produção restaurado em PG16 isolado com checksum, 13 tabelas e política system/default. Os backups HML já foram restaurados e não precisam ser repetidos. Não inclua dumps ou seus dados no Git.
- O [backup SQLite de produção](P0-CANARY-PRODUCTION-CHECKS.md#evidência-do-backup-sqlite-de-produção) passou na abertura de uma cópia descartável com `PRAGMA integrity_check`, 22 tabelas e checksum OK. Reconferir o arquivo antes da janela.
- Os grafos observados de 02 e 03 mostram o ramo manual, a autorização persistida antes do POST, o GET por task ID e a conclusão protegida. As execuções observadas não provam a revisão exata ou processamento real. O branch manual evita Google Places. A recuperação usa journal e não reexecuta o POST no grafo inspecionado.
- O bloqueio Live tem contabilidade própria e seus limites são preservados. Standard cria o dia UTC na reclamação elegível, sob o lock compartilhado. O evento manual precisa existir antes da entrada.
- O orçamento interno para nove tarefas de US$ 0,001 é US$ 0,009. A tabela recebida do provedor indica US$ 0,0006 por bloco Maps Standard. O custo-base de US$ 0,0054 presume um bloco por tarefa e uma única submissão. Confirme tarifa, adicionais e tratamento de tarefas rejeitadas antes do canário.
- O trigger barra outros pedidos na entrada, na nova reserva e na transição de autorização. O FastAPI ainda deriva o pedido com UUIDv5 do lote e valida claim, empresa e palavra-chave. A função financeira continua responsável pela forma da grade, reserva e autorização única. Integrações que submetam fora da função não são cobertas pelo trigger. Confirme os caminhos ativos e privilégios antes de aplicar.

## Testes

Na raiz, com dependências Python instaladas e imagem local postgres:16-alpine:

```bash
bash scripts/p0-canary/test-local.sh
python -m pytest -q tests/test_n8n_queue_artifacts.py tests/test_commercial_api.py tests/test_external_api.py
```

O primeiro comando cria um PostgreSQL local descartável, aplica o esquema versionado e testa a instalação, a chamada FastAPI, concorrência, recuperação de recibo, polling, finalização e remoção com preservação do ledger. Usa somente fixtures sintéticas. Não execute contra um banco existente. Nenhum teste executou o n8n ativo. Veja a [evidência do ensaio n8n isolado](P0-N8N-ISOLATED-REHEARSAL.md) e a [checagem final da VPS e do SQLite](P0-CANARY-PRODUCTION-CHECKS.md). A correspondência dos snapshots ativos permanece um gate.

## Gate da credencial operacional

A captura de produção confirma que o caminho apresentado no 02 e no 03 usa `geogrid`, uma role superusuária. O [plano de troca da credencial](P0-N8N-WORKER-CUTOVER.md) deve ser aprovado e validado antes de instalar a guarda ou habilitar o Standard. Mantenha a credencial administrativa para os demais usos existentes.

## Operação autorizada futuramente

1. Inspecione em leitura a tarefa FastAPI, o ID da imagem e o uso de memória e disco. Compare os grafos ativos e a definição de `geogrid_claim_next_request(text)` e `geogrid_authorize_task_post(uuid,uuid,text)` com 011. Confirme que nenhuma outra credencial ou workflow submete o evento manual sem a função financeira. Confirme que o dia UTC, fila e reservas estão compatíveis.

   ```bash
   free -h
   df -h / /home/zuri
   sudo docker stats --no-stream
   sudo docker service ps asterix_voip_geogrid
   sudo docker ps --filter 'label=com.docker.swarm.service.name=asterix_voip_geogrid-postgres' --format '{{.ID}} {{.Image}}'
   sha256sum -c /home/zuri/backups/geogrid-prod/geogrid_queue-RjFbvpaE.dump.sha256
   ```

   Se o backup não cobrir a janela de mudança, gere um novo dump restrito ao banco certo com `pg_dump -Fc`, verifique SHA-256 e restaure em PG16 descartável sem rede. Preserve o mount de origem. A mudança do ambiente FastAPI pode recriar uma tarefa Swarm. Confirme imagem, volume SQLite existente, valor anterior e saúde. Antes da janela, reconfirme a presença e o checksum do SQLite de produção já restaurado.

2. Após aprovação de mudança, copie apenas os scripts revisados do SHA aprovado para a sessão administrativa. Defina `PG_ID` com o ID confirmado na inspeção, e `LOTE`, `PEDIDO`, `EMPRESA_ID`, `PALAVRA_CHAVE` com os valores aprovados no canal operacional. Verifique o vínculo localmente:

   ```bash
   python3 -c 'from uuid import UUID,uuid5; import sys; assert uuid5(UUID(sys.argv[1]),"0")==UUID(sys.argv[2])' "$LOTE" "$PEDIDO"
   sudo docker exec -i "$PG_ID" sh -c '
     exec psql -X -U "${POSTGRES_USER:-postgres}" -d geogrid_queue -f - "$@"
   ' sh -v "batch_id=$LOTE" -v "request_id=$PEDIDO" -v "business_id=$EMPRESA_ID" -v "keyword=$PALAVRA_CHAVE" < scripts/p0-canary/install.sql
   ```

   A transação exige Standard desligado, tetos esperados e ausência de operação manual em aberto. Se falhar, investigue antes de prosseguir. Em seguida, ajuste somente GEOGRID_MANUAL_STANDARD_ENABLED=true no EasyPanel após aprovação e confira o processo efetivo. Em uma sessão administrativa autenticada, apenas **Calcular estimativa** deve mostrar nove tarefas, US$ 0,009 e modalidade disponível. Confirme ausência de pedidos novos. O botão **Confirmar lote** gera sua própria chave e não serve para este canário.

3. Autorize separadamente o canário com empresa, palavra-chave, UUID, 3×3, 1 km, profundidade 20, nove vagas livres, custo externo confirmado e nenhuma notificação. Use a sessão autenticada para uma única requisição ao endpoint administrativo Standard, com Idempotency-Key igual ao lote aprovado e approved_total_usd igual a 0.009000. Preserve a chave se o recibo for perdido. Concilie journal, IDs de provedor e ledger antes de qualquer reenvio.

4. O relatório deve legendar cada uma das nove células com posição, fora do Top 20, sem resultado ou erro conforme os dados persistidos. Confira empresa, palavra-chave, data, centro e grade. Use a exportação protegida se estiver funcional e validada no serviço implantado. Caso contrário, prepare um relatório manual a partir dos resultados reais persistidos, com revisão humana. A entrega automática P6.3 e a renderização real de PDF ainda não estão demonstradas.

## Rollback

Restaure a variável anterior no EasyPanel e feche a entrada pelo banco. Preserve a guarda enquanto houver pedido, reserva ou recibo incerto. Reconcilie pelo fluxo existente. Execute o segundo comando somente após confirmação da ausência de trabalho manual pendente. O histórico do evento e os valores gastos são preservados.

```bash
sudo docker exec -i "$PG_ID" sh -c 'exec psql -X -U "${POSTGRES_USER:-postgres}" -d geogrid_queue -f -' < scripts/p0-canary/disable.sql
sudo docker exec -i "$PG_ID" sh -c 'exec psql -X -U "${POSTGRES_USER:-postgres}" -d geogrid_queue -f -' < scripts/p0-canary/remove.sql
```

**Próxima ação:** revisão técnica do diff, confirmação em leitura dos snapshots ativos e aplicação somente em banco descartável até aprovação. O disparo pago exige autorização separada.
