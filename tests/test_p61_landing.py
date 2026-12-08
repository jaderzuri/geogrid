"""P6.1 landing regressions: public capture UI must retain protected journey."""
from pathlib import Path


STATIC = Path(__file__).resolve().parents[1] / "app" / "static"


def test_p61_landing_keeps_existing_backend_contract():
    html = (STATIC / "landing.html").read_text(encoding="utf-8")
    js = (STATIC / "commercial.js").read_text(encoding="utf-8")
    assert 'id="search-form"' in html
    assert 'id="candidate-section"' in html
    assert 'id="lead-form"' in html
    assert 'id="progress-section"' in html
    assert 'name="privacy_acknowledged"' in html
    assert 'name="marketing_consent"' in html
    assert 'name="website"' in html
    assert "/api/business-finder/search" in js
    assert "/api/business-finder/confirm" in js
    assert "/api/commercial/leads" in js
    assert "/api/commercial/diagnostics" in js
    assert "/api/commercial/config" in js
    assert "/api/landing/config" in js
    assert 'commercial.real_express_enabled' in js
    assert 'status_token' in js
    assert 'crypto.randomUUID()' in js
    assert 'JSON.stringify(body)' in js


def test_p61_does_not_claim_public_pdf_delivery():
    html = (STATIC / "landing.html").read_text(encoding="utf-8")
    assert "Você ou seu concorrente?" in html
    assert "/static/branding/zuri-smartech.png" in html
    assert "envio automático pelo CRM será integrado" in html
    assert "Nenhuma consulta paga" not in html  # real mode may be enabled by gate
    assert "Não garantimos posições no Google." in html


def test_p61_html_has_safe_privacy_and_accessible_feedback():
    html = (STATIC / "landing.html").read_text(encoding="utf-8")
    assert 'role="alert"' in html
    assert 'aria-live="polite"' in html
    assert 'rel="noopener noreferrer"' in html
    assert 'type="checkbox" required' in html

def test_p61_conversion_story_has_form_in_first_viewport():
    html = (STATIC / "landing.html").read_text(encoding="utf-8")
    css = (STATIC / "landing.css").read_text(encoding="utf-8")
    hero = html.index('id="hero-title"')
    conversion = html.index('id="diagnostico"')
    search_form = html.index('id="search-form"')
    example = html.index('id="exemplos"')
    assert hero < search_form < conversion < example
    assert 'href="#diagnostico"' in html
    assert 'id="conversion-title"' in html
    assert 'min-height:min(710px,calc(100svh - 66px))' in css
    assert 'grid-column:1 !important; grid-row:1 !important' in css
    assert 'grid-column:2 !important; grid-row:1 !important' in css
    assert 'class="hero landing-hero"' in html
    assert 'class="form-shell landing-hero-form"' in html
    assert '/static/landing.css?v=p61-ux-desktop-20261208b' in html
    assert 'display:flex; flex-direction:column; align-items:stretch;' in css
    assert 'class="advanced-fields wide"' in html
    assert 'class="heatmap-showcase"' in html


def test_p61_heatmap_report_and_brand_are_labeled_honestly():
    html = (STATIC / "landing.html").read_text(encoding="utf-8")
    assert 'class="mini-heatmap"' in html
    assert 'class="report-mock"' in html
    assert 'Exemplo ilustrativo' in html
    assert 'Modelo demonstrativo' in html
    assert 'não representam resultados de um cliente específico' in html
    assert 'Não basta aparecer.' in html
    assert 'Seja desejado. Seja escolhido. Seja rentável.' in html
    assert 'Visibilidade, Credibilidade e Rentabilidade' in html
    assert 'Comunicação, Marketing, Tecnologia e Vendas' in html

def test_p61_uses_official_zuri_contact_details_from_reference():
    html = (STATIC / "landing.html").read_text(encoding="utf-8")
    assert "38.597.255/0001-56" in html
    assert "Av. Engenheiro Luís Carlos Berrini, 1681" in html
    assert "04571-011" in html
    assert "5511996919411" in html
    assert "Seus dados são tratados conforme a LGPD." in html
