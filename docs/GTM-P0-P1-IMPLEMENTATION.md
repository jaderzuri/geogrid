# GTM P0 + P1 — entrega para revisão
Base: PR #18, commit `1660c92b7beaebcf8049a371d669469a964e963f`. O diff preserva workflows, migrações, reservas e os indicadores históricos.

| Frente | Entrega | Gate pendente |
| --- | --- | --- |
| PDF Basic | Espera limitada por renderizador, deduplicação de pedidos simultâneos e erro amigável no painel | Concorrência em réplica e smoke Liberty em homologação |
| Histórico | Prévia sem escrita para Live manual armazenado | Recuperação Standard e verificação do histórico real |
| Central | Paginação de candidatos e CSV compatível com Excel pt-BR na Central | Segmentação por carteira e ampliação auditada da deduplicação |
| UX manual | Empresa e palavras-chave do painel principal, seleção explícita e custo localizado | Revisão de tabela de concorrentes e validação visual em homologação |
| Planejamento | Estimativa por palavra-chave e empresa na resposta do orçamento | Lote operacional e saldo atual para as dez empresas |
| Profundidade | Auditoria de 20/100 e gates documentados | Implementação e homologação do Standard expandido |

Nenhuma alteração em produção. A política e as tarifas da fila continuam sendo a referência para submissões.
