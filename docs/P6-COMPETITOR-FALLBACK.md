# P6 — Próxima atualização UX: empresa sem Google Perfil, concorrente de referência

**Status:** especificação aprovada para próxima atualização; ainda não implementada. Branch independente, dependente da P6.2, sem deploy, sem chamadas pagas.

## Objetivo comercial
Quando o visitante não possuir um Google Perfil da Empresa ou não encontrar seu negócio na pesquisa, **não encerrar a jornada**. Oferecer buscar **um concorrente conhecido** para visualizar o contexto competitivo da região e captar uma oportunidade comercial de criação/otimização do GBP.

**Mensagem clara (sem inferência enganosa):**
> **Não encontrou sua empresa no Google? Seu concorrente pode estar aparecendo para os clientes que procuram exatamente o que você vende.**
> Mesmo que sua empresa ainda não tenha um Perfil da Empresa, a ZURI pode ajudar a construir sua presença local.
> **Informe um concorrente conhecido e descubra como os negócios da sua região podem aparecer no Google Maps.**

Não confundir "não encontrei" com "não existe", nem afirmar perda de clientes ou vendas comprovadas sem evidência.

## UX / gatilhos
- O formulário inicial permanece na **primeira dobra em desktop e celular**.
- Disponibilizar duas opções visíveis: "Não encontrei minha empresa" e "Ainda não tenho Perfil da Empresa no Google".
- Na resposta de zero candidatos, além da assistência atual, mostrar CTA primário **"Pesquisar um concorrente conhecido"** e secundário **"Quero criar ou melhorar meu Perfil no Google"**.
- Em falha do provedor, identificar "Não foi possível pesquisar agora" e preservar a alternativa de atendimento assistido; não classificar como invisibilidade.
- Na seção de concorrente solicitar somente **nome público do estabelecimento** e cidade/UF; URL pública do Google Maps opcional. Não solicitar telefone privado, e-mail ou dados pessoais do concorrente.
- Mostrar candidatos e exigir seleção explícita quando o Business Finder estiver disponível.
- Após seleção, usar linguagem "Concorrente de referência", nunca "minha empresa".

## Jornada comercial
1. Capturar o nome da empresa do visitante, seu contato e consentimentos LGPD (obrigatórios/opcionais existentes).
2. Registrar motivo: `no_gbp_declared`, `business_not_found`, `provider_unavailable` (distintos).
3. Se houver concorrente, armazenar nome/Place ID/URL públicos como **referência competitiva**, com papel `competitor_reference` separado do campo de empresa do visitante.
4. Criar ou atualizar **lead de atendimento assistido** no CRM, associado à origem Smart Grid e ao motivo da jornada, sem confundir o contato com o concorrente.
5. Oferecer ao prospect **criação/otimização do Google Perfil da Empresa + diagnóstico de visibilidade local**.
6. Se houver uma análise demonstrativa de mapa/relatório, rotular **"Exemplo ilustrativo"**.
7. **Não acionar o Express real 3×3 para a empresa do concorrente** usando o token de confirmação comercial do prospect. Uma análise real de referência deve exigir contrato separado, política de acesso, controles antiabuso e orçamento expressamente aprovados.

## Copy sugestiva
**Headline:** "Se sua empresa não é encontrada, o cliente pode escolher quem aparece."
**Complemento:** "Não encontrou seu perfil? Mostre um concorrente conhecido. Vamos revelar como a visibilidade local influencia as opções que o consumidor encontra."
**CTA:** "Quero analisar um concorrente da minha região"
**Ponte ZURI:** "Não basta aparecer. É preciso ser escolhido. A ZURI ajuda sua empresa a conquistar visibilidade, credibilidade e rentabilidade."
**Oferta:** "Quero aparecer para os clientes certos"

Evitar "seu concorrente já está recebendo seus clientes" como afirmação factual; preferir **"pode estar recebendo oportunidades"**.

## Critérios de aceite
- Responsividade desktop/mobile e acessibilidade; formulário inicial não deslocado.
- Fluxo com zero candidatos, ausência declarada de perfil e erro de provedor separados.
- Dados do concorrente não substituem empresa do lead nem sua confirmação, e não geram perfil falso.
- Lead assistido criado com consentimentos apropriados, idempotência e rastreabilidade de origem.
- Nenhuma consulta paga sem gates, reserva, quotas e aprovação explícita.
- Cobertura de testes: fluxos alternativos, CPF/telefone pessoal não coletado do concorrente, origem do lead, privacidade, mobile/desktop, falhas e duplicidade.
- Registrar eventos agregados `business_not_found`, `no_gbp_declared`, `competitor_reference_selected`, `assisted_lead_created` sem PII nos logs.

## Próximos passos para Codex
Criar implementação em PR separado **após homologação da P6.2**. Reutilizar o Business Finder e o fluxo assistido, preservando os bloqueios P6.2. Entregar UI, API, armazenamento, testes e documentação; não implantar ou ativar provedor pago.

**Dependências:** PR #10 — LP aprovada; PR #11 — motor Express. Essa especificação não autoriza merge nem deploy.
