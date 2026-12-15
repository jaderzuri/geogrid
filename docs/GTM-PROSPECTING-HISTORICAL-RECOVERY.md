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
