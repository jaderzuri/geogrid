# Renderização do PDF
O erro de concorrência vinha da rejeição imediata quando o renderizador estava ocupado. O servidor espera até cinco segundos pelo lock local compartilhado entre workers do contêiner. A requisição igual compartilha a renderização no mesmo processo. Até quatro trabalhos distintos por processo podem ficar em andamento ou em espera. Após o prazo, o servidor responde 503 com `Retry-After`. Um cliente que fecha o painel não interrompe o trabalho dos demais clientes.

O painel faz o download apenas quando recebe um PDF. Falhas aparecem em texto no painel e o operador pode repetir a ação. Autorização e duração máxima da renderização existentes continuam aplicadas.

Antes de liberar, validar Basic com dados sintéticos, mapa Liberty e 9 pontos, duas renderizações distintas, cliques repetidos, indisponibilidade do mapa e tempo de recuperação. O lock é local ao contêiner. Homologue topologia com mais de uma réplica separadamente.

## V2
O teste entre processos mantém o lock em um subprocesso e comprova o 503 temporário no outro, seguido de recuperação. A deduplicação do mesmo trabalho é suportada no contêiner com uma réplica e um worker Uvicorn, que é a topologia padrão do Dockerfile. Múltiplos workers do mesmo contêiner compartilham a exclusão pelo lock local, com deduplicação dentro de cada worker. Múltiplas réplicas precisam de coordenação adicional antes de homologação.

Na infraestrutura externa de homologação, execute `PYTHONPATH=. python scripts/gtm-hml/liberty.py /tmp/liberty-3x3.pdf`. O ensaio usa o renderizador real e permite somente os ativos cartográficos e do CDN já aceitos pelo aplicativo. Verifique uma página A4 com `pdfinfo /tmp/liberty-3x3.pdf` e inspecione o mapa, as fontes e os nove marcadores. A geração falha se não houver feições cartográficas ou se os marcadores estiverem fora do quadro. Nesta estação, o proxy recusou a conexão com HTTP 403. A aprovação sintética permanece separada.
