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
    assert "Seu concorrente aparece no Google" in html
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
