# Planejamento de dez empresas
Use a estimativa do painel administrativo com CSV, sem confirmar o lote. O formato esperado é `business_id,keywords,grid_size,spacing_km`, separando palavras-chave com `|`. A API de estimativa aceita até dez empresas e retorna `research_plan` com empresa, palavra-chave, grade, pontos e custo estimado conforme a tarifa vigente no controle financeiro. O cálculo não cria reserva.

Dez empresas com três palavras-chave 3×3 representam 30 pesquisas e 270 tarefas. Se a tarifa de reserva ainda for US$ 0,001 por tarefa, a estimativa acumulada é US$ 0,270. O teto por dia/evento e a disponibilidade efetiva dependem de gasto, reservas, pendências e quotas da janela. Com `max_pending_tasks=9`, só autorize a próxima pesquisa 3×3 quando houver nove vagas e saldo confirmado. Sem a lista aprovada e dados financeiros atuais, a autorização de execução permanece pendente.

## V2
No painel administrativo, selecione cada empresa e informe as palavras-chave e o espaçamento. Use **Adicionar empresa e palavras-chave selecionadas** no planejamento CSV. O formulário inicia em **Apenas planejar este CSV** e mantém a confirmação desabilitada nesse modo. A prévia discrimina as pesquisas, o saldo diário e por evento quando o controle está disponível, e os impedimentos. Nenhuma empresa é adicionada automaticamente. O fluxo integrado mantém uma empresa por submissão.

Na homologação da versão candidata, use exclusivamente a lista sintética. Valide `270` pontos, `0.270` USD à tarifa sintética de `0.001` USD e a contagem de pedidos antes e depois da estimativa. O saldo de produção é uma conferência operacional separada.
