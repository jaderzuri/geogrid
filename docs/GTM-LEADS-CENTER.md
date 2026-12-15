# Central de Leads
O painel existente permite filtrar candidatos por pesquisa, palavra-chave, categoria, origem, contato e qualificação. A API aceita `offset` e mantém ordenação por última observação e ID. Os totais representam o conjunto filtrado. Novas capturas durante a navegação podem deslocar registros entre páginas.

O botão de exportação usa `excel=true`, com delimitador ponto e vírgula, UTF-8 com BOM e proteção de fórmulas. Clientes existentes mantêm o delimitador original por padrão. A exportação conserva o escopo geral anterior de registros elegíveis e a aprovação de uso de dados e não replica os filtros de tela.

CID e Place ID continuam sendo as chaves fortes existentes. A Central segue o acesso comercial administrativo atual. Uma carteira própria por operador e um escopo de exportação equivalente aos filtros exigem trabalho adicional antes de incorporar resultados Standard manuais.
