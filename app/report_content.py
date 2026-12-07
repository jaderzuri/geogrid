"""Executive and technical report content from persisted observations."""

import os
import re
from base64 import b64encode
from datetime import date
from html import escape
from pathlib import Path
from statistics import mean
from math import isfinite

from .config.branding import BRANDING
from .competitor_identity import is_target_business
from .utils.qrcode import generate_qrcode_svg_data_url


_LOGO = b64encode((Path(__file__).parent / "static/branding/zuri-smartech.png").read_bytes()).decode("ascii")


def _letterhead(subtitle: str) -> str:
    return f'<header><img alt="ZURI Smartech" src="data:image/png;base64,{_LOGO}"><span>{escape(subtitle)}</span></header>'


def _letterhead_footer(scan: dict) -> str:
    provider = scan.get("result_provider")
    source = {
        "dataforseo_live": "resultados do Google Maps via DataForSEO Live",
        "dataforseo_standard": "resultados do Google Maps via DataForSEO Standard",
    }.get(provider, "fonte registrada: " + str(provider) if provider and provider != "unknown" else "origem não registrada")
    try:
        research_date = date.fromisoformat(str(scan.get("created") or scan.get("finished"))[:10]).strftime("%d/%m/%Y")
    except ValueError:
        research_date = "—"
    return f"""<footer>
      <div class="report-source">Fonte: {escape(source)} | Pesquisa: {research_date}</div>
      <strong>Agência ZURI - Inteligência e Gestão de Comunicação, Marketing e Vendas</strong><br>
      ZURI COMUNICAÇÃO E MARKETING LTDA – CNPJ: 38.597.255/0001-56<br>
      <a href="{BRANDING.whatsapp_link}">{BRANDING.whatsapp}</a> |
      <a href="{BRANDING.phone_link}">{BRANDING.phone}</a> · São Paulo - SP<br>
      <a href="{BRANDING.website_url}">www.{BRANDING.website}</a> |
      <a href="mailto:contato@zurismartech.com.br">contato@zurismartech.com.br</a> |
      <a href="{BRANDING.instagram_url}">{BRANDING.instagram_handle}</a>
      </footer>"""


def _label(value: object, limit: int = 130) -> str:
    return escape(str(value)[:limit]) if value is not None and value != "" else "—"


def _metric(value: object, unit: str) -> str:
    if isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value):
        return f"{value:.2f}".rstrip("0").rstrip(".").replace(".", ",") + unit
    return "—"


def _cards(values) -> str:
    return '<div class="cards">' + "".join(
        f'<div class="card"><span>{name}</span><strong>{_metric(value, unit)}</strong><small>{definition}</small></div>'
        for name, value, unit, definition in values
    ) + "</div>"


def _contact() -> tuple[str, str]:
    url = os.environ.get("GEOGRID_REPORT_WHATSAPP_URL", BRANDING.whatsapp_link).strip()
    if not re.fullmatch(r"https://wa\.me/[1-9][0-9]{7,14}", url):
        return "", ""
    number = BRANDING.whatsapp if url == BRANDING.whatsapp_link else "+" + url.rsplit("/", 1)[-1]
    qr = f'<a class="qr" href="{url}"><img alt="QR Code do WhatsApp" src="{generate_qrcode_svg_data_url(url)}"></a>'
    link = f'<a class="whatsapp" href="{url}">WhatsApp {number}</a>'
    return qr, link


def _executive(points):
    valid = [p for p in points if p["status"] == "ok"]
    found = [p for p in valid if p["rank"] is not None]
    top = sum(p["rank"] <= 3 for p in found)
    context = f"A empresa apareceu em {len(found)} de {len(valid)} pontos com ranking válido"
    context += f" e alcançou o Top 3 em {top}." if valid else "."
    if len(valid) * 2 < len(points):
        return (
            "A cobertura de dados limita a conclusão. " + context,
            ("Verificar os pontos sem medição válida.", "Comparar os resultados pontuais com os pontos vizinhos.", "Reavaliar a mesma grade com dados comparáveis."),
        )
    if not found:
        return (
            "A empresa ficou fora das 20 primeiras posições nos pontos válidos. " + context,
            ("Conferir categorias e serviços do Perfil da Empresa.", "Revisar a consistência de endereço e informações públicas.", "Comparar o perfil com os concorrentes que apareceram na grade."),
        )
    if not top:
        return (
            context + " Há espaço para melhorar a presença e disputar as primeiras posições.",
            ("Priorizar os pontos onde a empresa já aparece.", "Comparar o perfil com os negócios que lideram nesses pontos.", "Acompanhar a evolução nos pontos onde a empresa ficou fora do Top 20." if len(found) < len(valid) else "Acompanhar a posição nos pontos mais distantes do centro."),
        )
    return (
        context + (" A presença foi consistente nos pontos válidos." if len(found) == len(valid) else " O desempenho varia entre as localidades."),
        ("Preservar o posicionamento nos pontos em que a empresa lidera.", "Comparar os pontos de melhor e pior desempenho.", "Medir a evolução em uma grade equivalente."),
    )


def report_section(scan: dict, index: int, mode: str, analysis: dict, comparison: dict | None) -> str:
    points = scan["points"]
    metrics = scan.get("metrics") or analysis.get("metrics", {})
    narrative, actions = _executive(points)
    title = "Diagnóstico de Presença no Google Maps" if mode == "basic" else "Diagnóstico Competitivo"
    cards = _cards([
        ("ARP", metrics.get("arp"), "", "Posição média onde aparece"),
        ("ATRP", metrics.get("atrp"), "", "Posição média com penalização"),
        ("SoLV", metrics.get("solv"), "%", "Participação no Top 3"),
        ("Presença", metrics.get("found_pct"), "%", "Pontos válidos em que aparece"),
    ])
    if scan.get("center_lat") is not None and scan.get("center_lng") is not None:
        region = f'{scan["center_lat"]:.4f}, {scan["center_lng"]:.4f}'
    else:
        region = f'{mean(p["lat"] for p in points):.4f}, {mean(p["lng"] for p in points):.4f}'
    if scan.get("business_address"):
        region = f'{_label(scan["business_address"], 95)} · {region}'
    priorities = "".join(f"<li>{escape(action)}</li>" for action in actions)
    qr, contact_link = _contact()
    cta = f"""<aside>{qr}<strong>Quer melhorar sua posição no Google Maps e conquistar mais oportunidades comerciais?</strong>
      <p>Converse com um especialista da ZURI e descubra quais ações podem aumentar sua visibilidade local.</p>{contact_link}</aside>"""
    return f"""<section class="sheet">{_letterhead("Smart Grid by ZURI")}
      <h1>{title}</h1><h2>{_label(scan["business_name"])}</h2>
      <p class="context">{_label(scan["keyword"])} · Região {region}<br>
      Grade {scan["grid_size"]}×{scan["grid_size"]} · Espaçamento {_metric(scan["spacing_km"], " km")}</p>
      {cards}<div class="map" id="map-{index}"></div>
      <p class="legend"><span>1–3 verde</span><span>4–10 amarelo</span><span>11–20 laranja</span>
      <span>20+ vermelho</span><span>Ø sem resultados</span><span>! falha</span><span>… pendente</span></p>
      <p class="credit"><a href="https://openfreemap.org/">OpenFreeMap</a> · © <a href="https://openmaptiles.org/">OpenMapTiles</a> · Dados © <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a></p>
      <div class="executive"><div><h3>Leitura executiva</h3><p>{narrative}</p></div>
      <div><h3>Três prioridades</h3><ol>{priorities}</ol></div></div>{cta if mode == "basic" else ""}
      {_letterhead_footer(scan)}
      </section>{_advanced(scan, analysis, comparison, cta) if mode == "advanced" else ""}"""


def _advanced(scan, analysis, comparison, cta):
    metrics = analysis.get("metrics", {})
    cards = _cards([
        ("IVL", metrics.get("ivl"), "%", "Índice de visibilidade local"),
        ("IDA*", analysis.get("ida_average"), "", "Dificuldade observada na grade"),
        ("ICM*", (analysis.get("icm") or {}).get("score"), "", "Força observada da marca"),
        ("ICP-B V2*", (analysis.get("icpb_v2") or {}).get("score"), "", "Pressão competitiva da busca"),
        ("IOP*", (analysis.get("iop") or {}).get("score"), "", "Oportunidade estimada por ponto"),
    ])
    rows = []
    for rival in (scan.get("competitors") or [])[:5]:
        occurrences = [
            result for point in scan["points"] if point["status"] == "ok"
            for result in (point.get("results") or []) if is_target_business(result, rival)["is_target"] is True
        ]
        info = []
        for key in ("category", "url", "phone"):
            first = next((result[key] for result in occurrences if result.get(key)), None)
            if first:
                info.append(f"<div>{_label(first, 75)}</div>")
        rows.append(f'<tr><td>{_label(rival.get("name"), 80)}</td><td>{_metric(rival.get("solv"), "%")}</td>'
                    f'<td>{_metric(rival.get("found_pct"), "%")}</td><td>{"".join(info) or "—"}</td></tr>')
    table = (
        '<table><colgroup><col class="rival-name"><col class="rival-metric"><col class="rival-metric"><col class="rival-contact"></colgroup><thead><tr><th>Empresa</th><th>SoLV</th><th>Presença</th><th>Categoria e contato observado</th></tr></thead>'
        f'<tbody>{"".join(rows)}</tbody></table>' if rows else '<p>Sem ranking competitivo disponível.</p>'
    )
    history = "Sem pesquisa anterior comparável."
    if comparison:
        history = "Variação ante a pesquisa anterior: " + " · ".join(
            f"{label} {_metric(comparison.get('metrics', {}).get(key), unit)}"
            for key, label, unit in (("arp", "ARP", ""), ("atrp", "ATRP", ""), ("solv", "SoLV", " p.p."), ("found_pct", "Presença", " p.p."))
        )
    opportunities = sorted(
        (p for p in (analysis.get("iop") or {}).get("points", []) if isinstance(p.get("score"), (int, float))),
        key=lambda p: p["score"], reverse=True,
    )[:3]
    areas = " · ".join(
        f'Linha {p["row"] + 1}, coluna {p["col"] + 1} (IOP {_metric(p["score"], "")})'
        for p in opportunities if isinstance(p.get("row"), int) and isinstance(p.get("col"), int)
    )
    interpretation = (analysis.get("interpretation") or {}).get("competition")
    return f"""<section class="sheet">{_letterhead("Análise competitiva · " + str(scan["keyword"])[:130])}
      <h2>Indicadores complementares</h2>{cards}<p>* Indicadores experimentais ou descritivos, sem garantia de resultado.</p>
      <h3>Principais concorrentes observados</h3>{table}
      <div class="next-steps"><div><h3>Evolução</h3><p>{history}</p>
      <h3>Oportunidades na grade</h3><p>{areas or "Sem estimativa por ponto disponível."}</p>
      <p>{_label(interpretation, 320)}</p>
      <h3>Plano de ação</h3><p>Revise as três prioridades da análise executiva, registre as mudanças no perfil e compare uma pesquisa futura com a mesma configuração.</p></div>
      {cta}</div>{_letterhead_footer(scan)}</section>"""
