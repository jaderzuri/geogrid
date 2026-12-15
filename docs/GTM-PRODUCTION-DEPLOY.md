# Implantação assistida
1. Aprovar o SHA revisado e confirmar CI e smoke de homologação. Identificar digest atualmente em execução e testar disponibilidade da imagem anterior.
2. Reconferir os backups restauráveis de PostgreSQL e SQLite de produção, o volume efetivamente montado e a capacidade disponível. Registrar a janela aprovada.
3. Em homologação, reutilizar o armazenamento autorizado, provedores simulados e credenciais isoladas. Exercitar login, estimativa, histórico, download Basic e falha temporária, sem confirmar lote real.
4. Somente após autorização de produção, publicar a imagem revisada no EasyPanel com as mesmas definições financeiras, credenciais, volumes e flags existentes. O diff não contém migração ou pacote de atualização n8n.
5. Reconferir versão, saúde, SQLite, sessão, histórico e orçamento via estimativa antes da primeira pesquisa. Qualquer envio pago requer autorização própria.
