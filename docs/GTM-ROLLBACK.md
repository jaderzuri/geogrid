# Rollback assistido da V2

1. Suspender admissão e submissões novas na janela aprovada. A flag do app afeta a admissão. A tarifa de 100 precisa ser desativada sob o lock transacional do ledger para bloquear autorizações ainda pendentes. Preservar pedidos, reservas, ledger, journal e observações.
2. Manter os componentes V2 até resolver tarefas de 100 e solicitações incertas. Conferir os IDs persistidos e a recuperação pelo journal. Preservar discrepâncias para revisão manual. Evitar reenvio de uma submissão incerta.
3. Restabelecer os workflows aprovados anteriores depois de drenar o contrato V2. Manter a migração aditiva 015 e o SQLite com o histórico. Uma restauração de dados é uma intervenção separada que pode substituir alterações legítimas.
4. Para executar o digest anterior com o SQLite que já recebeu dados segregados, montar `scripts/gtm-hml/rollback_guard.py` somente leitura no diretório de trabalho da imagem anterior e iniciar como `rollback_guard:app`. A proteção bloqueia toda a administração comercial no próprio processo. Verificar a montagem e o comando em **todas** as réplicas antes de roteá-las. Confirmar HTTP 503 no painel, na API de candidatos e no CSV, inclusive pelo acesso direto autorizado ao serviço, e HTTP 200 na página inicial.
5. Para reimplantar a V2, voltar ao ponto de entrada normal após validar o SHA, a compatibilidade dos workflows e a identidade do SQLite. Confirmar que a sessão e a segregação voltaram e que as reservas e o journal permanecem coerentes.

O ensaio local inicializou o código anterior do PR #19 sobre uma cópia do SQLite migrada, verificou a barreira HTTP e reiniciou a V2 com a carteira e os dados preservados. A troca física dos digests no EasyPanel depende de ensaio no ambiente autorizado.
