# Implantação assistida
1. Aprovar o SHA revisado e confirmar CI e smoke de homologação. Identificar digest atualmente em execução e testar disponibilidade da imagem anterior.
2. Reconferir os backups restauráveis de PostgreSQL e SQLite de produção, o volume efetivamente montado e a capacidade disponível. Registrar a janela aprovada.
3. Em homologação, reutilizar o armazenamento autorizado, provedores simulados e credenciais isoladas. Exercitar login, estimativa, histórico, download Basic e falha temporária, sem confirmar lote real.
4. Somente após autorização de produção, publicar a imagem revisada no EasyPanel com as mesmas definições financeiras, credenciais, volumes e flags existentes. O diff não contém migração ou pacote de atualização n8n.
5. Reconferir versão, saúde, SQLite, sessão, histórico e orçamento via estimativa antes da primeira pesquisa. Qualquer envio pago requer autorização própria.

## Ordem V2 em ambiente autorizado
1. Revisar backups restauráveis de PostgreSQL e SQLite, digest de volta, credenciais do worker e janela. Manter a flag de 100 ausente e a tarifa desabilitada.
2. Em homologação, aplicar a 015 depois das migrações anteriores no banco descartável. Verificar as duas funções V2 e seus wrappers sob a role efetiva. Confirmar que a autorização antiga não aceita um pedido de 100.
3. Publicar o FastAPI V2 com o SQLite autorizado. A inicialização aplica de forma aditiva `operator_scope` e a tabela de excedentes. Validar o painel, aceite de callbacks V1 e a recuperação sem escrita financeira.
4. Importar o workflow 03 V2 no n8n isolado e exercitar polling com tarefas de 20. Em seguida importar o 02 V2 e exercitar a autorização e o journal. Usar simuladores e manter limites de capacidade.
5. A ativação de 100 depende de confirmação da tarifa da conta, autorização de retenção, aceitação do ambiente e aprovação operacional separada. Não remover a guarda vigente nem ampliar saldo para aprovar a simulação.
