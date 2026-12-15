# Central de Leads
O painel existente permite filtrar candidatos por pesquisa, palavra-chave, categoria, origem, contato e qualificação. A API aceita `offset` e mantém ordenação por última observação e ID. Os totais representam o conjunto filtrado. Novas capturas durante a navegação podem deslocar registros entre páginas.

O botão de exportação usa `excel=true`, com delimitador ponto e vírgula, UTF-8 com BOM e proteção de fórmulas. Clientes existentes mantêm o delimitador original por padrão. Na V2 a exportação usa o mesmo recorte de filtros e autorização da listagem.

CID e Place ID continuam sendo as chaves fortes existentes. A Central segue o acesso comercial administrativo atual. As regras vigentes da V2 estão na seção seguinte.

## V2 — carteira, detalhes e CSV
A Central exibe o acervo administrativo legado e os candidatos Standard importados para o operador autenticado. O hash de identidade e as conciliações CID/Place ID são segregados por carteira. A API aplica essa mesma regra na listagem, contagem, observações, recuperação e exportação. As coleções administrativas existentes sem dono permanecem no escopo das sessões comerciais administrativas existentes.

Na aba **Empresas candidatas**, aplique os filtros e revise os totais elegíveis e inelegíveis. Use **Exportar CSV elegível** para todos os elegíveis do recorte ou marque até 200 da página corrente e use **Exportar selecionados**. Exporte até 5.000 candidatos por arquivo, refinando o recorte quando necessário. Os filtros e os IDs são revalidados no servidor. CID longo e campos que poderiam disparar fórmulas são tratados na serialização. A interface oferece observações com origem, palavra-chave, grade, posição e contagens Top 3/10/20. A presença por grade usa os pontos observados. O histórico exibe avaliações quando os registros de origem e a identidade forte permitem vinculá-las, e oferece um link do Maps por CID ou Place ID. Cidade e estado estruturados ainda requerem ampliação do armazenamento.
