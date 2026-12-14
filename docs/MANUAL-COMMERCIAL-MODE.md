# Modo Comercial Manual

## Escopo do draft

O painel permite cadastrar ou selecionar uma empresa, informar palavras-chave, grade e espaçamento, calcular a estimativa e confirmar explicitamente o valor. O CSV continua disponível para lotes. O histórico, o progresso, a grade de posições e o PDF Basic ficam restritos ao operador do lote. O cadastro de empresa usa coordenadas informadas pelo operador. A prévia e o cadastro não chamam o provedor.

Os workflows 02 e 03, a credencial operacional, as rotas existentes de estimativa e envio e os formatos históricos de SQLite, ledger e journal são preservados. O modo novo exige a sessão administrativa existente, validação de origem e um cabeçalho não simples nos POSTs. O servidor valida novamente preço, cotas e orçamento sob o lock do ledger. Há até três lotes abertos por operador, além dos limites existentes de entrada. Os pedidos em fila sem reserva contam contra o saldo disponível para novos lotes. A reserva e a autorização de envio continuam sob controle do processador.

A aprovação armazena operador, chave do lote, teto e contrato por UUID de pedido. A guarda PostgreSQL confere o contrato na inserção, na reserva e na autorização. Mudanças na identidade do pedido, no snapshot aprovado ou na contagem de autorizações já usadas são rejeitadas conforme a transição. O worker não recebe acesso direto às aprovações nem aos saldos.

### Capacidade e parecer

Com `max_pending_tasks=9`, pedidos 3×3 podem ser enfileirados para várias palavras-chave e empresas, mas só uma pesquisa de nove pontos pode ocupar a capacidade ao mesmo tempo. A prévia recusa 5×5, 7×7 e 9×9 nessa configuração. O claim 011 reserva todos os pontos de um pedido de uma vez e o 03 conclui a mesma grade. Aceitar uma grade de 25 pontos nessas condições criaria uma espera permanente. O draft não implementa particionamento persistente com reconstrução de uma grade única. Manter **NO-GO para o escopo definitivo de grades maiores** até homologar esse contrato com o limite de nove preservado.

## Checklist de homologação e rollout

1. Homologue a credencial não administrativa do PR #16, os vínculos ativos de 02 e 03 e a ausência de caminhos de envio alternativos. Valide os backups de produção e a capacidade. Sem acesso à VPS, este PR não comprova essas condições.
2. Em PostgreSQL descartável, aplique as migrações vigentes e homologue as duas transações abaixo com a guarda provisória instalada e histórico prévio. Rode os testes de API e complete 02 e 03 com provedores simulados usando a role restrita. Valide também a renderização PDF e a grade no ambiente de homologação com um resultado sintético. Os testes locais deste PR exercitam FastAPI, SQLite, funções do processador e journal real em PostgreSQL sob o login restrito p0_worker, com PDF substituído por fixture. Eles não executam os workflows n8n nem fazem validação visual do PDF.
3. Apenas após homologação e aprovação específica, feche a entrada manual no FastAPI e no PostgreSQL e concilie fila, leases e reservas. Execute a instalação no banco `geogrid_queue` com `psql` e `ON_ERROR_STOP`:

   ```bash
   sudo docker exec -i "$PG_ID" sh -c 'exec psql -X -U "${POSTGRES_USER:-postgres}" -d geogrid_queue -v ON_ERROR_STOP=1 -f -' < scripts/manual-commercial/install.sql
   ```

   A transação instala o novo trigger e desabilita a guarda provisória somente no mesmo commit. Se a guarda provisória já estava em estado inesperado ou houver trabalho não conciliado, a transação aborta. A coluna de aprovação é aditiva. O rollout da aplicação e a ativação de `GEOGRID_MANUAL_COMMERCIAL_ENABLED=true`, do controle Standard e do orçamento exigem aprovação explícita. Uma prévia com o modo ativo fica indisponível quando o novo trigger não está habilitado.
4. Valide primeiro cadastro, estimativa, grade de capacidade e isolamento por operador. A prévia deve deixar fila e ledger intactos. Qualquer canário pago requer autorização separada, parâmetros e teto explícitos, além da reconciliação prevista no runbook existente.

## Rollback

Feche o Standard no FastAPI e no PostgreSQL. Concilie pedidos, respostas incertas e reservas antes de executar:

```bash
sudo docker exec -i "$PG_ID" sh -c 'exec psql -X -U "${POSTGRES_USER:-postgres}" -d geogrid_queue -v ON_ERROR_STOP=1 -f -' < scripts/manual-commercial/rollback.sql
```

A transação reabilita a guarda provisória quando presente e remove os triggers e a função da política nova. A coluna de aprovação fica no banco como evidência dos lotes históricos. Reverta a aplicação com os controles fechados. Preserve o registro de cada autorização e não reproduza `task_post` para recuperar um recibo perdido.

## Testes reproduzíveis

```bash
bash scripts/p0-canary/test-local.sh tests/test_manual_commercial_postgresql.py
python -m pytest -q tests/test_n8n_queue_artifacts.py tests/test_commercial_api.py tests/test_external_api.py
node --check app/static/commercial-admin.js
```

Resultado local: **39 testes aprovados**. Foram 37 testes de API e artefatos versionados, um teste PostgreSQL do Standard existente com 1.470 tarefas simuladas e um teste PostgreSQL da nova guarda com login operacional. A nova integração verificou origem e sessão, teto diário, rejeição de outro operador, concorrência da mesma chave, tentativa de adulteração, reserva retida após falha de POST, recuperação do journal, finalização e rollback. A validação de sintaxe do JavaScript passou. Nenhum provedor pago foi chamado.
