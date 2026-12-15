# Renderização do PDF
O erro de concorrência vinha da rejeição imediata quando o renderizador estava ocupado. O servidor espera até cinco segundos pelo lock local compartilhado entre workers do contêiner. A requisição igual compartilha a renderização no mesmo processo. Até quatro trabalhos distintos por processo podem ficar em andamento ou em espera. Após o prazo, o servidor responde 503 com `Retry-After`. Um cliente que fecha o painel não interrompe o trabalho dos demais clientes.

O painel faz o download apenas quando recebe um PDF. Falhas aparecem em texto no painel e o operador pode repetir a ação. Autorização e duração máxima da renderização existentes continuam aplicadas.

Antes de liberar, validar Basic com dados sintéticos, mapa Liberty e 9 pontos, duas renderizações distintas, cliques repetidos, indisponibilidade do mapa e tempo de recuperação. O lock é local ao contêiner. Homologue topologia com mais de uma réplica separadamente.

## V2
O teste entre processos mantém o lock em um subprocesso e comprova o 503 temporário no outro, seguido de recuperação. A deduplicação do mesmo trabalho é suportada no contêiner com uma réplica e um worker Uvicorn, que é a topologia padrão do Dockerfile. Múltiplos workers do mesmo contêiner compartilham a exclusão pelo lock local, com deduplicação dentro de cada worker. Múltiplas réplicas precisam de coordenação adicional antes de homologação.
