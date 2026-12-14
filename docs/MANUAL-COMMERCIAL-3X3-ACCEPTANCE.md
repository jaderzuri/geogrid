# Homologação integrada do Modo Comercial Manual 3×3

**GO para revisão e para preparar a implantação controlada de 3×3. NO-GO para habilitar produção nesta etapa.** Grades 5×5, 7×7 e 9×9 estão fora desta liberação.

## Evidências de 14/12/2026

| Cenário | Resultado |
|---|---|
| Workflow 02 → 03 | PASS. n8n 1.123.21 com os exports de produção adaptados somente no ensaio, login `p0_worker`, PostgreSQL descartável e simuladores HTTP em rede interna. Três pesquisas em duas empresas e três palavras-chave produziram 27 células e 27 GETs para três POSTs simulados. Zero chamadas Places e CRM. |
| Capacidade | PASS. Durante a primeira pesquisa de nove pontos, uma nova execução do 02 manteve o segundo pedido `queued` com zero autorizações. Ele foi processado após a finalização da primeira. |
| Orçamento | PASS. Uma quarta pesquisa foi bloqueada pelo evento e não emitiu POST. O teste FastAPI também negou o lote acima do teto diário. Valores simulados foram usados apenas no banco descartável. |
| Concorrência e idempotência | PASS. Duas chamadas concorrentes com a mesma chave devolveram o mesmo lote. Outra sessão não pôde usar a chave nem acessar a pesquisa ou o PDF. O worker autorizou um pedido uma só vez sob concorrência. |
| Falha de persistência e reinício | PASS. Uma falha injetada depois do POST deixou o recibo no journal. Após reinício e simulação da expiração do lease, o 02 persistiu os IDs originais e o 03 concluiu as nove células sem outro POST. |
| Rede e recibo perdido | PASS. O simulador aceitou um POST e fechou a conexão antes de responder. Após reinício e novas execuções, o estado permaneceu `submission_uncertain`, com uma autorização, zero IDs persistidos e reserva retida. Ao todo foram quatro POSTs simulados para três pesquisas concluídas e uma incerta, sem reenvio de nenhuma. |
| Migração e rollback | PASS. A migração desabilitou a guarda provisória no mesmo commit que instalou a permanente. O rollback reabilitou a guarda anterior e preservou os fingerprints da fila, journal e valores de orçamento diário e por evento. Com reserva incerta, o rollback foi recusado. |
| Histórico | PASS em fixture. Uma pesquisa concluída de `Grupo Rps — fixture` com nove pontos no SQLite permaneceu idêntica durante instalação, atividade e rollback. O histórico real permanece pendente de comparação com snapshots da VPS. Nenhum arquivo de produção foi acessado. |
| Heatmap e PDF | PASS visual com dados sintéticos. A grade exibe nove células e distingue Top 20, fora do Top 20, sem resultado e erro. O Basic saiu em uma página A4 retrato com nove marcadores, legenda e rodapé. A cartografia foi interceptada por um GeoJSON local, portanto o ensaio não comprova disponibilidade dos tiles Liberty em produção. |

A inspeção encontrou dois defeitos no heatmap: ranking nulo podia receber cor de Top 3 e o estado SQLite `error` aparecia como pendente. Ambos foram corrigidos e cobertos no teste Chromium. Uma tentativa do teste de histórico usou uma pesquisa em andamento, que a inicialização do FastAPI marcou como interrompida. A verificação final usa um histórico realmente concluído e passou.

- [Heatmap sintético 3×3](evidence/manual-commercial-3x3/manual-heatmap-3x3.png)
- [PDF Basic 3×3 sintético](evidence/manual-commercial-3x3/basico-3x3.pdf)

## Reprodução

Os arquivos de origem dos dois workflows são os exports identificados em [P0-N8N-ISOLATED-REHEARSAL.md](P0-N8N-ISOLATED-REHEARSAL.md). Não publique os exports brutos ou credenciais.

```bash
bash scripts/p0-canary/n8n/run.sh commercial "$EXPORT02" "$EXPORT03"
bash scripts/p0-canary/test-local.sh tests/test_manual_commercial_postgresql.py
python -m pytest -q tests/test_n8n_queue_artifacts.py tests/test_commercial_api.py tests/test_external_api.py
GEOGRID_TEST_MAPLIBRE_ASSETS="$MAPLIBRE_ASSETS" GEOGRID_TEST_PDF_EVIDENCE="$EVIDENCE_DIR" \
  python -m pytest -q tests/test_manual_commercial_heatmap.py \
  tests/test_server_reports.py::test_chromium_report_with_offline_cartography
```

O ensaio n8n semeia o contrato sintético no PostgreSQL e usa simulador HTTP para o FastAPI. O teste de integração separado cobre o FastAPI e o SQLite reais contra PostgreSQL com o mesmo perfil de worker. A validação não executa workflows ativos, nem usa o provedor pago.

## Sequência para liberação

1. Confirmar os vínculos ativos de 02 e 03, a role operacional do PR #16 e o acesso a Liberty no ambiente de destino. Conferir os checksums dos backups PostgreSQL e SQLite já restaurados.
2. Para a Grupo Rps, comparar o snapshot validado do SQLite de produção com um segundo snapshot consistente, tirado na janela autorizada. Após aplicação aprovada, repetir a comparação sem transferir os arquivos para fora da VPS. O comparador lê os snapshots e aceita pesquisas novas, mas falha se qualquer registro histórico de referência mudar.

   ```bash
   python3 scripts/manual-commercial/verify-sqlite-history.py "$SQLITE_ANTES" "$SQLITE_DEPOIS" 'Grupo Rps'
   ```

3. Após autorização, fechar a entrada manual e conciliar leases e reservas. Aplicar a migração transacional e validar login, orçamento, histórico e prévia no painel sem confirmar o lote. A guarda provisória de produção só pode ser desabilitada pela transação autorizada. [Comandos, precondições e rollback](MANUAL-COMMERCIAL-MODE.md)
4. Solicitação real exige autorização separada e confirmação de preço. Em caso de rollback, feche a entrada, preserve as evidências pagas, concilie o journal e restaure a guarda provisória conforme o runbook. Nenhuma alteração, merge, deploy ou cobrança executada nesta homologação.
