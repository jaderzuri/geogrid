# Fase 2A | Pesquisa Comercial 3×3 na página principal

Base homologada: `ec4707f6063c0314194be60a3e51f5ee7115a1c2`, branch `release/manual-commercial-3x3-v1`.

## Fluxo

O botão **Pesquisa Comercial 3×3** abre um painel na própria página principal. O painel serve a mesma interface administrativa em um iframe de mesma origem. O carregamento começa quando o operador abre o painel. A sessão, o cadastro por coordenadas, a seleção de empresa, as palavras-chave, a estimativa, o histórico, o heatmap e o PDF Basic usam os componentes e endpoints existentes. O iframe mantém o mapa principal disponível ao fechar o painel.

O acesso da página principal restringe a entrada a uma empresa, Standard Normal e grade 3×3. A API valida esse escopo no caminho identificado pelo cabeçalho `X-GeoGrid-Main: 1`, exige o modo comercial permanente ativo e conserva a sessão, a validação de origem e `X-GeoGrid-Manual`. O painel administrativo legado continua disponível com os modos já oferecidos. Sua política de framing permanece bloqueada. Apenas a rota da vista integrada permite uma página pai da mesma origem. Nenhuma credencial é armazenada pelo painel.

A prévia continua sem submissão. A confirmação envia o total que o servidor apresentou e a chave de idempotência. Se a conexão falhar antes da resposta, a sessão do navegador preserva o pedido aprovado e sua chave por operador e recupera o mesmo envio após uma recarga. A recuperação exige ação do operador. Em uma recusa de orçamento ou validação, a interface pede uma nova estimativa. Um resultado confirmado pode ser acompanhado no histórico sem recarregar o mapa principal. Uma nova pesquisa com os mesmos parâmetros requer nova estimativa e nova confirmação.

## Validação local

```bash
node --check app/static/phase-2a.js
node --check app/static/commercial-admin.js
python -m pytest -q -p no:cacheprovider \
  tests/test_phase_2a_main_page.py tests/test_manual_commercial_heatmap.py \
  tests/test_commercial_api.py tests/test_external_api.py \
  tests/test_n8n_queue_artifacts.py tests/test_ui_help_panel.py
bash scripts/p0-canary/test-local.sh tests/test_manual_commercial_postgresql.py
GEOGRID_TEST_MAPLIBRE_ASSETS="$MAPLIBRE_ASSETS" python -m pytest -q -p no:cacheprovider \
  tests/test_server_reports.py::test_chromium_report_with_offline_cartography
```

**61 testes passaram e nenhum reprovou na execução final:** 59 de integração e regressão, um cenário FastAPI/SQLite/PostgreSQL 16 descartável e um teste Chromium do gerador Basic com cartografia local. O navegador em viewport móvel verificou sessão, estimativa de nove pontos, duplo clique, timeout com recarga, reaproveitamento da chave, histórico, heatmap, link de PDF e sessão expirada. O cenário de banco verificou o contrato aprovado, teto diário, valor desatualizado, outro operador, grade 5×5 rejeitada na entrada integrada, falta de habilitação, falha de POST, journal e rollback com o worker restrito. O ensaio usa dados e respostas sintéticos. O n8n de produção não foi executado nem foi medida a disponibilidade real dos tiles Liberty na VPS.

## Publicação futura no EasyPanel

1. Após aprovação, confirme a imagem ou SHA atual e um ponto de rollback, o mount persistente `/data` e o estado saudável da Fase 1. Reconfirme o backup antes da janela. Esta fase não adiciona migração nem exige alteração de orçamento, credenciais ou configuração n8n.
2. Publique somente o build revisado do FastAPI no mesmo serviço, preservando variáveis, mounts e o volume `/data`. Não recrie o volume nem importe workflows.
3. Smoke sem cobrança: abra o mapa principal e a sessão administrativa legada. Em janela sem sessão, confira que o painel solicita login e que a API rejeita acesso. Em sessão autorizada, abra um histórico concluído, visualize o heatmap, abra o Basic e use **Calcular estimativa** para 3×3. Confira nove pontos por palavra-chave. Não confirme um lote no smoke. Compare fila e ledger antes e depois para confirmar ausência de nova autorização ou reserva.
4. Se houver regressão, restaure a imagem anterior no mesmo serviço e com o mesmo volume. Refaça o smoke de leitura. Preserve a fila e o ledger e não reenvie uma operação com recibo incerto.

A execução de pesquisa paga continua condicionada à aprovação operacional. Esta entrega é para revisão e publicação futura controlada.
