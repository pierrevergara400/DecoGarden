"""La ficha de un bonsái: fotos a la vista, compra a un lado y el
recorte en su rincón blanco."""

import json
import re

import pytest

import generar_productos as gp
from rutas import CATALOGO, PUBLICO

FICHAS = sorted((PUBLICO / "bonsais").glob("*.html"))
CATALOGO_POR_ID = {p["id"]: p for p in json.loads(CATALOGO.read_text(encoding="utf-8"))}


def leer(ruta):
    return ruta.read_text(encoding="utf-8")


def primera_foto(galeria_html):
    return re.search(r'<img [^>]*src="([^"]+)"', galeria_html).group(1)


def test_la_ficha_publicada_va_en_el_rincon_blanco():
    for ruta in FICHAS:
        html = leer(ruta)
        assert html.count("<h1") == 1, ruta.name
        for viejo in ("gallery-thumb", "gallery-nav", "gallery-zoom", "related-card", "Sobre este árbol",
                      "es-pared", "otros-blanco", "Images/portada/"):
            assert viejo not in html.split('class="galeria"')[1], f"{ruta.name}: {viejo}"


def test_la_primera_foto_es_el_recorte_y_la_real_lleva_el_pie():
    item = CATALOGO_POR_ID["guayacan"]
    fotos = [{"src": "Images/productos/guayacan/1-principal.webp", "alt": "a"}]
    html = gp.bloque_galeria(item, fotos, "Base decorada no incluida")
    assert primera_foto(html) == item["recorte"]
    # La real va segunda y es la que lleva el pie
    assert html.index(fotos[0]["src"]) < html.index('class="pie-foto"')
    assert html.count('class="pie-foto"') == 1 and "<span>1</span>/2" in html
    assert html.count(" rincon") == 1


def test_sin_recorte_queda_su_foto():
    item = CATALOGO_POR_ID["bequia-imperial"]
    html = gp.bloque_galeria(item, [], "")
    assert primera_foto(html) == item["imagen"]
    assert html.count("<figure") == 1 and "contador" not in html and "rincon" not in html


def test_cada_recorte_apoya_su_maceta_y_solo_la_cascada_va_sobre_bloque():
    pytest.importorskip("PIL.Image")
    for item in CATALOGO_POR_ID.values():
        if "recorte" not in item:
            continue
        estilo = gp.piso_recorte(item["recorte"])
        for variable in ("--cx:", "--w:", "--alto:", "--bajo:", "--pie:", "--sombra:url(&quot;data:image/svg+xml,"):
            assert variable in estilo, (item["id"], variable)
        cascada = item["id"] == "bonsai-mini-juniperus-horizontalis"
        assert (item["recorte"] in gp.BLOQUE) == cascada, item["id"]
        # Van dentro de cada página: que no pesen
        assert len(estilo.split("data:")[1]) < (2560 if cascada else 1650), item["id"]


def test_cada_foto_se_puede_ampliar_con_teclado():
    for ruta in FICHAS:
        for tag in re.findall(r"<img [^>]*gallery-shot[^>]*>", leer(ruta)):
            assert 'tabindex="0"' in tag and 'role="button"' in tag, ruta.name


def test_otros_arboles_son_las_tarjetas_del_catalogo():
    tienda = json.loads(leer(PUBLICO / "data" / "tienda.json"))
    precios = {p["id"]: p["precio"] for p in tienda["productos"]}
    for ruta in FICHAS:
        otros = leer(ruta).split('class="otros">')[1].split("</section>")[0]
        assert otros.count('<article class="bonsai-card') == 3, ruta.name
        assert "Juniperus Shakan" not in otros, ruta.name
        for pid in re.findall(r'data-agregar="([^"]+)"', otros):
            assert pid in precios, f"{ruta.name}: {pid}"


def test_la_tarjeta_de_la_portada_no_cambia_con_el_rincon():
    item = CATALOGO_POR_ID["guayacan"]
    assert item["fotoTarjeta"] in gp.tarjeta_home(item, "/bonsais/guayacan")
    assert item["recorte"] in gp.tarjeta_home(item, "/bonsais/guayacan", rincon=True)
    home = leer(PUBLICO / "index.html")
    assert "tarjetas.css?v=" in home and "es-recorte" not in home


def test_agotado_no_ofrece_compra(tmp_path, monkeypatch):
    catalogo = {pid: dict(p) for pid, p in CATALOGO_POR_ID.items()}
    catalogo["guayacan"]["badgeTexto"] = "Agotado"
    datos = gp.leer_json(gp.PRODUCTOS)["guayacan"]
    (tmp_path / "bonsais").mkdir()
    monkeypatch.setattr(gp, "PUBLICO", tmp_path)
    monkeypatch.setattr(gp, "generar_og", lambda *a, **k: None)
    monkeypatch.setattr(gp, "piso_recorte", lambda src: "")
    monkeypatch.setattr(gp, "descubrir_galeria", lambda *a: [])
    gp.generar("guayacan", datos, catalogo, {"guayacan": "bonsais/guayacan.html"})
    html = leer(tmp_path / "bonsais" / "guayacan.html")
    assert "Este árbol ya no está disponible." in html
    assert "data-principal" not in html and 'class="dg-barra"' not in html
    assert 'data-pedir="guayacan"' not in html


def test_el_h1_es_el_nombre_corto_y_el_largo_queda_para_buscadores():
    paginas = json.loads(leer(PUBLICO / "data" / "paginas.json"))
    por_ficha = {ruta.rsplit("/", 1)[1]: pid for pid, ruta in paginas.items()}
    for ruta in FICHAS:
        html = leer(ruta)
        item = CATALOGO_POR_ID[por_ficha[ruta.stem]]
        h1 = re.search(r"<h1[^>]*>(.*?)</h1>", html, re.S).group(1)
        assert h1 == gp.esc(item["nombreCorto"]), ruta.name
        assert f'"name": "{item["nombre"]}"' in html, ruta.name
