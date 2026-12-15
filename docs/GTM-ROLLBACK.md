# Rollback
Com aprovação da operação, retornar ao digest anterior pelo EasyPanel, preservando volumes, credenciais, configuração financeira e workflows ativos. Conferir sessão, saúde, histórico SQLite, pendências, reservas e journal. Conciliar trabalhos em andamento antes de autorizar qualquer repetição. Restauração de dados é uma decisão de recuperação separada, pois pode substituir alterações legítimas posteriores ao backup. O diff GTM não introduz migrações.

## V2
1. Com autorização separada, primeiro bloquear novas admissões de 100 e desativar a tarifa no banco para impedir autorizações ainda não consumidas. Preservar ledger e journal.
2. Manter consumidor e backend compatíveis com V2 até reconciliar os pedidos de 100 já enviados, incertos ou com resultados pendentes. Não ressubmeter pedidos para concluir rollback. Pedidos ainda enfileirados devem passar pelo procedimento de cancelamento ou revisão aprovado, sem mudar a profundidade gravada.
3. Depois de drenar o V2, retomar os workflows compatíveis com a versão anterior e retornar ao digest autorizado. A migração é aditiva e pode permanecer instalada, inclusive com a proteção contra envio legado de um pedido de 100.
4. O FastAPI do PR #19 não conhece a coluna de carteira. Antes de voltar para ele, desabilitar o acesso à Central/CSV anterior por bloqueio de ingress validado, ou manter um backend que já filtre carteira. Não liberar a Central antiga com os registros da V2 acessíveis.
