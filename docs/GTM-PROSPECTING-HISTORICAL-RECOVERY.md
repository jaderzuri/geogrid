# Recuperação histórica
Na Central, em Configurações, informe o ID de uma pesquisa Live manual concluída e escolha **Simular importação**. O POST autenticado a `/api/commercial/admin/prospects/reprocess/{scan_id}?dry_run=true` lê o SQLite local e informa ocorrências, chaves distintas antes de conciliar aliases e quantidade com telefone. A prévia encerra antes de qualquer INSERT ou UPDATE e usa a mesma autorização de uso da fonte exigida pela importação.

A importação individual existente continua disponível em **Importar candidatos armazenados**. O conjunto de observações idempotentes é persistido somente após aprovação de retenção. O simulador não acessa DataForSEO.

A recuperação e ingestão de Standard manual estão pendentes. Os resultados Standard históricos retidos no fluxo atual se limitam ao Top 20. Qualquer recuperação deve usar exclusivamente os resultados existentes e manter separadas as pesquisas de cada operador autorizado.

Para Live manual, `POST /api/commercial/admin/prospects/reprocess-page` aceita `scan_ids`, `business_id`, `start_date` (inclusiva), `end_date` (exclusiva), `limit` (até 25) e `dry_run` (padrão true). Guarde `through_id`, `next_after_id` e os filtros. Reenvie o limite superior e avance usando o próximo ID como `after_id`. Use `dry_run=false` após revisar a página e reenvie exatamente os mesmos filtros e cursor. Em uma interrupção, repetir a página é seguro pelas chaves idempotentes. Por se tratar de um limite de IDs, pesquisas antigas que mudarem de estado durante a paginação podem surgir numa segunda varredura.

Para contagem inicial, rode em uma cópia restaurada do SQLite com o caminho aprovado:

```bash
sqlite3 -readonly "$GEOGRID_DB" "
  SELECT result_provider, status, count(*) FROM scans GROUP BY 1,2;
  SELECT count(*) FROM commercial_prospects WHERE data_mode='authorized';
  SELECT count(*) FROM commercial_prospect_observations
    WHERE source_provider IN ('dataforseo_live', 'dataforseo_standard');
"
```

## V2 — Standard Normal e Priority manual
`POST /api/commercial/admin/standard-scans/recover` exige a sessão comercial e a autorização da fonte. Envie `X-GeoGrid-Manual: 1` no modo permanente. O operador vem da sessão e a propriedade vem do lote no PostgreSQL. O cursor combina `after_id` e `through_id`, em ordem de UUID. É possível filtrar por `request_ids`, `business_id`, `keyword`, `modality`, `start_date` e `end_date`. Execute inicialmente com `dry_run: true`. Depois de inspecionar a prévia, repita a mesma página com `dry_run: false` e o `through_id` retornado. Avance com `next_after_id` e preserve os filtros. Repetir uma página já gravada não duplica observações.

Datas usam a finalização UTC no PostgreSQL. Como os UUIDs não são cronológicos, uma pesquisa concorrente que finalize abaixo do limite superior pode entrar na janela. Uma nova varredura idempotente cobre alterações ocorridas durante a operação. O painel também oferece prévia e importação de um UUID por vez.

O histórico manual sem vínculo de lote comprovável não entra na carteira. Standard histórico usa os resultados já retidos no SQLite. O diagnóstico não é refeito e nenhum endpoint do provedor é acionado.

Para auditar o acervo autorizado de uma carteira, execute em um serviço aprovado, após confirmar o operador:

```bash
docker exec <CONTEINER_FASTAPI_AUTORIZADO> python -m app.prospect_audit --operator <OPERADOR_APROVADO> --format json
```

A CLI abre SQLite com `mode=ro`, usa uma transação de leitura e não imprime contatos. Ela conta candidatos e observações retidos, pontos e profundidade observada de pesquisas com observações, e agrupamentos por provedor, categoria e palavra-chave. Ela não contabiliza pesquisas sem candidatos retidos, cidade não estruturada ou conflitos descartados antes da persistência. A API `GET /api/commercial/admin/prospects/audit` usa a sessão como escopo.
