# Sprint de integração e homologação

## Preparação e sequência de integração

Reutilize a Landing aprovada, os workflows 01–04, a reserva e a
reconciliação Express e o gerador Basic profissional. O PR #12 contém
somente a especificação da jornada alternativa.

1. Preserve a ponta aprovada da P6.1. Revise #10 contra `main`.
2. Revise #11 contra a P6.1. Após a integração autorizada da P6.1,
   compare o novo diff contra `main`, troque a base e exija novo CI.
3. Revise #13 contra a P6.2. Após a integração autorizada da P6.2,
   compare o diff da P6.3 contra `main` e exija novo CI.
4. Se houver squash, reaplique apenas os commits da fase sobre a
   nova base. Registre heads aprovados e commits integrados por SHA
   antes de selecionar a imagem da homologação.

```sh
for pr in 10 11 13; do
  gh pr view "$pr" --repo jaderzuri/geogrid \
    --json baseRefName,headRefOid,mergeable,statusCheckRollup
done
```

## PostgreSQL e instalação em homologação

A validação do catálogo real requer `geogrid-hml-schema.sql` no
workspace. Restaure somente o esquema em PostgreSQL 16 descartável
com privilégios limitados, identifique 001–014 por objetos e assinaturas,
compare a configuração esperada dos workflows n8n e ensaie 013/014 e
rollback no clone. Não deduza o destino efetivo pelo nome
`geogrid_homologacao`. Um operador deve confirmar o nome do banco
nas conexões efetivas dos workflows 01–04 e do reconciliador, com
a saída redigida. Sem isso, a análise do export prova apenas o
catálogo do banco exportado, mesmo que compatível. `geogrid_queue`
é o nome do banco na pilha descartável deste repositório.

Siga [os comandos operacionais da P6.2](P6.2-HOMOLOGACAO-OPERACIONAL.md)
para preflight, ordem de DDL, EasyPanel, importação n8n e rollback.
O procedimento de instalação real continua condicionado ao catálogo
e à identificação do destino. Produção fica fora desta sprint.

## Primeiro smoke combinado em rede isolada

Use somente fixtures e credenciais sintéticas. A imagem Playwright
precisa estar provisionada antes de fechar a rede. Disponibilize
os arquivos oficiais MapLibre 4.7.1 `maplibre-gl.js` e
`maplibre-gl.css` em um diretório local e confira a integridade
usada pelo gerador profissional. Execute o cenário único:

```sh
export P63_MAP_ASSETS_HOST=/caminho/absoluto/para/maplibre-4.7.1
p63_compose() {
  docker compose -p zuri-p63-smoke -f tests/integration/compose.yaml \
    -f tests/integration/compose.p62.yaml -f tests/integration/compose.p63.yaml "$@"
}
p63_compose config --quiet
p63_compose up -d smart-grid
p63_compose exec -T smart-grid python /app/test_p62_express.py
p63_compose down --volumes
```

Use `down --volumes` exclusivamente no projeto descartável acima.
Na homologação persistente, siga o rollback do EasyPanel e preserve
SQLite, PostgreSQL, journal e IDs. Feche o ingresso e novos claims
antes de restaurar imagens e o workflow 04 compatível.

- [ ] Landing preservada, lead único, vínculo à confirmação da empresa.
      O smoke automatizado usa confirmação assinada de fixture e
      endpoints FastAPI. A interação visual do formulário entra na
      rodada operacional.
- [ ] Um UUID, uma palavra-chave, grade 3×3 e espaçamento de 1 km.
      Reenvio do mesmo UUID conserva a reserva e não duplica a fila.
- [ ] Um envio simulado, nove IDs de tarefa, callback idempotente,
      custo conferido, saldo reservado final zero.
- [ ] Timeout retém a reserva. Reconciliador reaplica somente provas
      positivas. Cancelar antes da autorização é idempotente.
- [ ] Worker publica PDF Basic de uma página. O titular obtém uma
      autorização com prazo, outro lead recebe 404, downloads
      repetidos usam o mesmo arquivo e revogação bloqueia novo uso.
- [ ] Rollback fecha o ingresso e preserva journal, claims, dados e
      PDFs. Nenhuma operação CRM ou WhatsApp real.

## P6.4 — Contrato a confirmar com o CRM T2S

O workflow 06 já usa o CRM Outbox com `event_key`, claim e
`X-Idempotency-Key`. O destino atual é o adaptador interno simulado.
Mantenha 06 inativo no smoke 01–04. A versão atual do mock aceita
replay idêntico, rejeita mudanças de conteúdo para a mesma chave e
não exige nenhum contrato real. Execute a prova local com
`python -m pytest -q tests/integration/test_p64_mock_adapter.py`.

| Operação futura | Dados mínimos e deduplicação |
| --- | --- |
| Criar ou atualizar contato | Identidade estável acordada com o CRM, nome e contato autorizado, origem Smart Grid, consentimento, campanha e UTMs disponíveis. |
| Associar empresa | Identidade própria da empresa e Place ID confirmado quando houver. Referência de concorrente em campo separado. |
| Associar diagnóstico | UUID, grade, palavra-chave, status e ARP, ATRP, SoLV e Presença quando disponíveis. Ausência de cálculo é campo ausente ou nulo, nunca zero artificial. |
| Registrar PDF pronto | ID do diagnóstico, tipo Basic, estado, data e versão. Chave estável `diagnostic_id:pdf_available:v1`. Sem token ativo no payload persistido. |
| Registrar envio e entrega | IDs do provedor e evidência assinada, com chave estável por evento recebido. |
| Criar tarefa comercial | Diagnóstico e modelo versionado de follow-up. Operação deduplicada por diagnóstico e tipo. |

Para ligar o adaptador real, solicite ao responsável CRM: URL de sandbox,
esquema versionado e exemplos de requisição/resposta, autenticação e
escopos, identificadores e precedência de deduplicação, formato de
consentimento/UTM, IDs de contato/empresa/tarefa, suporte e duração de
chaves idempotentes, rate limits e códigos de erro com regras de retry.
Confirme se o contato pode ser criado pela origem Smart Grid e se o CRM
faz upsert ou oferece operação de recuperação após recibo perdido.
Não marque sucesso antes de um recibo verificável. Quarentene conflito
de payload e preserve o claim até reconciliação.

## P6.5 e jornada alternativa

A cadeia proposta é PDF pronto, evento CRM aceito, WhatsApp autorizado
pelo consentimento e modelo aprovados, recibo assinado do provedor,
follow-up e convite para reunião. Um aceite de envio não prova entrega.
Valide webhook e deduplique eventos pela identidade do provedor antes
de atualizar o status. A mensagem futura aponta para uma tela de
autenticação do titular. A capacidade do PDF deve ir apenas no corpo
de uma troca autenticada, fora da URL, CRM, logs e analytics.
A identidade de entrega fora da sessão original e a verificação do
provedor são requisitos pendentes. Não há disparo nesta sprint.

Depois da estabilização da jornada principal, implemente a especificação
do PR #12 em branch própria. Diferencie ausência declarada, zero
candidatos e falha do provedor. Preserve a empresa e o lead assistido
do visitante, com um campo separado de referência competitiva. Exija
seleção explícita do concorrente e orçamento/autorização próprios antes
de qualquer consulta paga ligada à referência.

## Gate do canário real

GO apenas se o banco de homologação for identificado e validado, a
revisão do stack e o smoke combinado passarem, a fila exclusiva estiver
vazia, a entrada pública estiver fechada e o provedor oferecer preço
vinculante ou limite imposto que garanta **USD 0,01 no total**. Exija
autorização explícita para o UUID, estabelecimento, palavra-chave e
nove tarefas Standard Normal em grade 3×3, profundidade 20, **antes
do primeiro `task_post` pago**. Caso contrário, NO-GO.
