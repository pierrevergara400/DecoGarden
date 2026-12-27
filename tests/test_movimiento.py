"""El pie, la barra de compra, la ventana del pedido y las animaciones: las
reglas que no se deben perder al tocar las hojas de estilo."""

import json
import re
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
PUBLIC = RAIZ / "public"
CSS = PUBLIC / "assets" / "css"
JS = PUBLIC / "assets" / "js"


def leer(ruta):
    return ruta.read_text(encoding="utf-8")


def test_el_pie_solo_deja_sitio_a_las_cookies_cuando_son_una_franja():
    marco = leer(CSS / "marco.css")
    assert re.search(r"\.pie \{\n\s*padding: 72px 0 32px;", marco)
    assert marco.count("var(--alto-cookies") == 1
    assert re.search(r"@media \(max-width: 620px\) \{\n\s*\.pie \{[^}]*--alto-cookies", marco)


def test_nada_agrega_relleno_debajo_del_pie_por_la_barra():
    for hoja in CSS.glob("*.css"):
        assert "dg-con-barra" not in leer(hoja), hoja.name
    assert "body.an" not in leer(CSS / "anuncio.css")
    assert "dg-con-barra" not in leer(JS / "pedido.js")


def test_la_barra_entra_y_sale_sin_display_y_no_existe_en_la_ficha_de_computadora():
    pedido = leer(CSS / "pedido.css")
    assert re.search(r"\.dg-barra\.fuera \{[^}]*transform: translateY\(100%\)", pedido)
    assert re.search(r"body:not\(\.an\) \.dg-barra \{\n\s*display: none;", pedido)
    assert "aria-hidden" in leer(JS / "pedido.js")


def test_la_ventana_del_pedido_mide_lo_que_su_contenido():
    panel = re.search(r"\n\.dg-panel \{(.*?)\}", leer(CSS / "pedido.css"), re.S).group(1)
    assert "max-height: 94dvh" in panel
    assert not re.search(r"(?<!max-)height:", panel)


def test_una_sola_curva():
    assert "--curva: cubic-bezier(.22, 1, .36, 1);" in leer(CSS / "tokens.css")


def test_las_tarjetas_no_se_repintan_enteras():
    app = leer(JS / "app.js")
    assert "grid.innerHTML = visibleItems" not in app
    assert "ponerTarjetas(html)" in app


def test_sin_javascript_nada_empieza_escondido():
    for pagina in PUBLIC.rglob("*.html"):
        assert "por-aparecer" not in leer(pagina), pagina.name


def test_reducir_movimiento_apaga_las_animaciones_de_js():
    assert "prefers-reduced-motion: reduce" in leer(JS / "app.js")


def test_la_tarjeta_de_cookies_va_a_la_derecha_para_no_tapar_el_pie():
    caja = re.search(r"\n\s*\.dg-cookies \{(.*?)\}", leer(CSS / "style.css"), re.S).group(1)
    assert "right: 24px;" in caja
    assert "left:" not in caja


def test_la_barra_de_la_ficha_usa_el_nombre_del_catalogo():
    catalogo = json.loads(leer(PUBLIC / "data" / "catalog.json"))
    paginas = json.loads(leer(PUBLIC / "data" / "paginas.json"))
    for item in catalogo:
        ficha = PUBLIC / paginas.get(item["id"], "no-hay")
        if not ficha.is_file():
            continue
        barra = re.search(r'<div class="dg-barra-texto">\s*<strong>(.*?)</strong>', leer(ficha))
        if barra:
            assert barra.group(1) == item["nombreCorto"], ficha.name


def test_un_recorte_sin_nada_en_el_piso_va_sin_sombra(tmp_path, monkeypatch):
    Image = pytest.importorskip("PIL.Image")
    import generar_productos as g

    Image.new("RGBA", (g.RECORTE_LADO, g.RECORTE_LADO), (0, 0, 0, 0)).save(tmp_path / "vacio.png")
    monkeypatch.setattr(g, "PUBLICO", tmp_path)
    assert g.piso_recorte("vacio.png") == ' style="--maceta:0"'
