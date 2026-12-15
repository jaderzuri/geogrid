# Implantação assistida da V2

O [runbook da versão candidata](GTM-V2-RELEASE-CANDIDATE.md) define a sequência que substitui a implantação da V1. A V2 requer a migração PostgreSQL 015, a inicialização aditiva do SQLite pelo FastAPI e a atualização dos workflows versionados 03 e 02, nessa ordem.

Continuam válidas a verificação de backups restauráveis, do digest anterior, dos volumes e da capacidade. Valide primeiro em homologação com simuladores, Standard 20 e configuração de preço existente. A publicação, a abertura da modalidade 100 e uma submissão paga dependem de decisões operacionais separadas.
