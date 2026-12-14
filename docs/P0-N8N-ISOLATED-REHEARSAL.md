# Ensaio Standard manual no n8n isolado

Base funcional do PR #16: `9774df3eaa6e14dd1a0f23bdac988edf8b5e9f69`. Este ensaio reutiliza a restrição SQL existente sem alterar a regra.

## Artefatos e reprodução

Forneça os exports ao operador localmente. Não os anexe ao PR. A referência do ensaio foi:

| Workflow | ID | Version ID | SHA-256 do export |
|---|---|---|---|
| 02 | `loc2fjlj6X4JSG8s` | `eaafcfc4-f535-4143-95cf-8ed6965fd49a` | `c6b8d82f793dead535746cfb67bc4b5c37a3ec2436c2fc5a71c380147e1bafa6` |
| 03 | `klP02zKE5nKZjn2S` | `5b109c8d-ef0b-43e9-b5bf-6df3bc65893a` | `a944990fc109ba0c53ccfde76bab808ba11806903c5eff6a321e8516e1a1ec54` |

Pré-requisitos locais: Python 3, Docker e imagens já disponíveis `postgres:16-alpine`, `python:3.12-slim` e `n8nio/n8n:1.123.21`. O runner não baixa imagens. Execute separadamente a partir do checkout:

```bash
bash scripts/p0-canary/n8n/run.sh normal "$EXPORT02" "$EXPORT03"
bash scripts/p0-canary/n8n/run.sh lost "$EXPORT02" "$EXPORT03"
bash scripts/p0-canary/n8n/run.sh journal "$EXPORT02" "$EXPORT03"
```

O runner cria uma rede Docker interna por cenário, não publica portas, desativa proxies no n8n, monta os simuladores HTTP e usa PostgreSQL realmente descartável. Os grafos mantêm conexões e lógica do export. O agendamento é substituído apenas pelo gatilho compatível com a CLI para execução determinística, e os destinos, cabeçalhos, credenciais e IDs são substituídos por valores de teste. O simulador FastAPI verifica os campos esperados e a ordem das chamadas. O contrato real FastAPI, a concorrência financeira e a rejeição de outro UUID já foram exercitados no teste de integração do SHA anterior. Nenhum export, execução de produção ou credencial real está versionado.

O primeiro ensaio encontrou duas limitações do ambiente local. A CLI exigia gatilho próprio e o proxy bloqueava o destino interno. Na falha de rede pré-submissão, a fila voltou a `queued`, com zero autorizações, zero IDs do provedor e reserva liberada. Esses ajustes são exclusivos do runner.

## Evidências de 14/12

- Caminho normal: PostgreSQL registrou `submitted|1|consumed|9` após o 02. Depois do reinício do contêiner n8n e do 03, o runner verificou `done|1|consumed|9`. O simulador registrou um POST, nove GETs, nove células e conclusão, com zero chamadas Places ou CRM. Uma segunda passagem dos grafos não gerou novo envio.
- Perda do recibo: o simulador aceitou o POST e fechou a conexão. PostgreSQL registrou `submission_uncertain|1|held_uncertain|0`. Após reinício e reexecução do 02 e do 03, a reserva de US$ 0,009 continuou retida, sem recibo salvo. Contadores finais: um POST, zero GETs, zero Places e zero CRM.
- Nos dois cenários acima, as asserções e os contadores finais passaram. O processo Bash anterior terminou com erro de parse **depois** das asserções porque seu arquivo foi editado em paralelo pelo agente. A versão publicada do runner foi conferida com `bash -n`. Essa falha do invólucro não equivale a um exit code zero para aqueles dois comandos.
- Teste local do método de backup SQLite: uma transação confirmada, ainda no WAL, apareceu na cópia obtida pela API Backup. A cópia passou em `integrity_check`. A preparação do comando não cria backup novo na VPS.
- SSH do ambiente Codex recusou TCP/22 antes da autenticação. A tabela de preço informada anteriormente indica US$ 0,0006 por bloco Maps Standard, com custo-base de US$ 0,0054 para nove tarefas. A tentativa de reler a tabela pública e os docs do fornecedor retornou 403. Confirme tarifa atual, adicionais e regra de cobrança da conta antes de autorizar a operação.

O ensaio usa o simulador HTTP para FastAPI. O teste anterior com FastAPI real em TestClient e PostgreSQL descartável continua sendo a evidência de validação de claim e UUID. Não houve envio pago, aplicação do SQL à VPS ou alteração de workflow ativo.

**Recuperação após perda de persistência do recibo:** PASS. Um trigger criado apenas no banco de teste rejeitou a primeira gravação de IDs após o POST. O journal continha uma resposta não recuperada e uma tentativa de recuperação com lease ativo. Reiniciar sem expirar o lease manteve o pedido em `submission_uncertain` e reteve o orçamento. Na repetição, a expiração foi simulada no banco descartável após remover a falha injetada. A execução do 02 após reinício marcou o journal recuperado e persistiu os nove IDs originais. O 03 concluiu `done|1|consumed|9`, com um POST, nove GETs e zero chamadas Places ou CRM. Na operação real, aguarde o lease vencer. Não antecipe manualmente o lease ou solte a reserva.

## Revalidação com a credencial restrita

O runner agora usa o login `p0_worker` nos dois workflows, sem direitos administrativos. O cenário normal completou nove células com 1 POST, 9 GETs e zero chamadas ao Places ou ao CRM. A execução do cenário journal com o pacote final reproduziu falha na primeira persistência dos IDs, encontrou uma tentativa de recuperação e um lease ativo, simulou sua expiração apenas no banco descartável, reiniciou o n8n, recuperou o journal e completou nove células. Contadores finais: 1 POST, 9 GETs, zero Places e zero CRM.

As verificações automatizadas rejeitaram alteração direta de orçamento, pedido ou tarefa, desativação da guarda, troca para modo de replicação e assunção da role executora. Um pedido de outro UUID, preparado no fixture com claim válido, nove pontos e reserva suficiente, chegou à função de autorização e foi rejeitado pela guarda. A preparação artificial foi revertida junto com a transação. O teste de compatibilidade da fila anterior verificou claim não manual, evento interno de status e limpeza de nove pontos após expirar o lease pré-submissão, sem enviar o evento pelo CRM. Esse teste cobre as operações de banco dessa transição. Uma execução integral da Landing com os workflows ativos permanece fora do ensaio.

O teste PostgreSQL do CI inclui agora a instalação e remoção da camada de roles no banco descartável. O teste de remoção confirmou que o esquema dedicado e os grants novos foram removidos com as funções financeiras originais preservadas. O [runbook da credencial operacional](P0-N8N-WORKER-CUTOVER.md) detalha inspeção, backup, troca, monitoração e rollback.
