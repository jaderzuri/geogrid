# Profundidade DataForSEO
- Standard Normal e Priority passam pelo workflow 02. `Build Nine Standard Tasks` declara `depth: 20`. A prioridade vem de `request.standard_priority` com fallback 1.
- Workflow 03 recupera o resultado Advanced por ID persistido. A normalização filtra `maps_search` e aplica `slice(0, 20)` antes do callback. Aumentar apenas a profundidade da submissão deixaria os itens extras fora da importação.
- Live parte de 20. Acima de 20, o ledger usa uma tarifa habilitada em `geogrid_live_depth_tariffs` e revalida profundidade e preço antes da chamada. `run_scan` mantém Top 20 nos pontos que alimentam os indicadores e guarda extras autorizados em `live_prospecting_point_results`.
- A lista comercial pode ter menos registros do que a profundidade solicitada. Tipo de resultado, identidade forte, empresa alvo e aprovação de retenção afetam o total.
- A tabela enviada pelo operador indica, para Google Maps, US$ 0,0006 Normal, US$ 0,0012 Priority e US$ 0,002 Live por 100 resultados. A consulta documental a partir deste ambiente recebeu 403 do proxy. Considerar essa tabela uma referência de preço até validar cobrança contratual, arredondamento, opções adicionais e tratamento de respostas parciais. A reserva interna é calculada pela tarifa configurada no ledger.

Para Standard até 100, a autorização deve persistir modalidade, profundidade e tarifa imutáveis por pedido. Validar a propagação na submissão, separar Top 20 de excedentes na ingestão, autorizar retenção e testar o mesmo payload com profundidades 20/100, comprovando métricas idênticas. A seção V2 descreve o contrato que substitui essa configuração fixa.

## V2
- O Standard Normal manual 3×3 aceita 20 ou 100. Priority, Express e demais solicitações seguem em 20. O valor padrão é 20.
- A profundidade persistida na solicitação é imutável. O preço de 100 precisa coincidir com a tarifa Normal usada pelo ledger, e a autorização de submissão revalida a tarifa vigente e a reserva exata. A migração 015 não provisiona preço nem habilita a modalidade.
- O workflow 02 constrói a grade e substitui a profundidade exclusivamente pelo retorno da autorização transacional V2. O 03 obtém a profundidade pelo ID e token de polling persistidos. O contrato de callback V2 separa os primeiros 20 resultados dos excedentes, até 80, com posição original. O FastAPI valida a autorização pelo ID da tarefa, pesquisa e célula.
- Os excedentes são armazenados em SQLite, na tabela `standard_prospecting_point_results`, quando a retenção é permitida. `observed_count` registra a quantidade de itens de Maps armazenados naquele ponto, inclusive respostas curtas. A carta de diagnóstico não lê essa tabela.
- `GEOGRID_STANDARD_DEPTH_100_ENABLED` ausente equivale a desativado na admissão. Para suspender também autorizações de pedidos já enfileirados, desabilite a linha da tarifa com autorização operacional. Essa mudança deve preceder rollback e não encerra reservas em andamento.
