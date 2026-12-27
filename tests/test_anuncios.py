"""Las páginas de los anuncios (/set-de-3, /regalo) y la home que lleva a ellas."""

import copy
import json
import re

import pytest

import generar_productos as gp
from rutas import ANUNCIOS, CATALOGO, PUBLICO, TEXTOS

PAGINAS = {"set-de-3": "set-de-3", "regalo": "guayacan"}


def leer(ruta):
    return ruta.read_text(encoding="utf-8")


def texto(html):
    return " ".join(re.sub(r"<[^>]+>", " ", html).split())


@pytest.fixture
def catalogo():
    return {p["id"]: p for p in json.loads(leer(CATALOGO))}


def precio(catalogo, pid):
    return gp.dinero(gp.precio_num(catalogo[pid]["precio"]))


@pytest.mark.parametrize("slug, pid", PAGINAS.items())
def test_la_pagina_existe_con_el_precio_del_catalogo(catalogo, slug, pid):
    html = leer(PUBLICO / f"{slug}.html")
    assert f'<strong>{precio(catalogo, pid)}</strong> <span class="etiqueta-envio">Envío incluido</span>' in html
    assert len(re.findall(r"<h1[ >]", html)) == 1
    assert f"/{slug}</loc>" in leer(PUBLICO / "sitemap.xml")
    assert "Purchase" not in html
    assert "aggregateRating" not in html and '"review"' not in html


@pytest.mark.parametrize("slug, pid", PAGINAS.items())
def test_el_boton_principal_pide_lo_que_dice(slug, pid):
    html = leer(PUBLICO / f"{slug}.html")
    principales = re.findall(r"<button[^>]*\bdata-principal\b[^>]*>", html)
    assert len(principales) == 1
    assert f'data-pedir="{pid}"' in principales[0]
    pedidos = re.findall(r"<button[^>]*\bdata-pedir=[^>]*>", html)
    assert all(("data-regalo" in b) == (slug == "regalo") for b in pedidos)


def test_por_separado_es_la_suma(catalogo):
    suelto = sum(gp.precio_num(catalogo[p]["precio"]) for p in catalogo["set-de-3"]["piezas"])
    assert f"Por separado, {gp.dinero(suelto)}" in leer(PUBLICO / "set-de-3.html")


def test_la_pagina_se_va_cuando_no_hay_nada_que_vender(tmp_path, monkeypatch, catalogo):
    monkeypatch.setattr(gp, "PUBLICO", tmp_path)
    for slug in PAGINAS:
        (tmp_path / f"{slug}.html").write_text("vieja", encoding="utf-8")
    apagado = {pid: {**p, "activo": False} for pid, p in catalogo.items()}
    assert gp.generar_anuncios(apagado, {}) == ([], [])
    assert not list(tmp_path.glob("*.html"))


def test_sin_una_pieza_no_hay_set_ni_puerta(catalogo):
    apagado = copy.deepcopy(catalogo)
    apagado["gardenia"]["activo"] = False
    disponibles = set(gp.a_la_venta(apagado))
    datos = json.loads(leer(ANUNCIOS))["set-de-3"]
    assert gp.pagina_anuncio("set-de-3", datos, apagado, {}, disponibles) is None
    assert 'href="/regalo"' in gp.puertas_home(apagado, {})
    # La de regalo deja de ofrecer la Gardenia
    regalo = gp.pagina_anuncio("regalo", json.loads(leer(ANUNCIOS))["regalo"],
                               apagado, {}, disponibles)
    assert 'data-pedir="gardenia"' not in regalo


@pytest.mark.parametrize("pieza", ["azalea", None])
def test_sin_la_azalea_el_set_sale_del_catalogo_de_la_portada(tmp_path, monkeypatch, catalogo, pieza):
    (tmp_path / "index.html").write_text(leer(PUBLICO / "index.html"), encoding="utf-8")
    monkeypatch.setattr(gp, "PUBLICO", tmp_path)
    if pieza:
        catalogo[pieza]["activo"] = False
    publicado = {pid: p for pid, p in catalogo.items() if gp.esta_publicado(p, catalogo)}
    gp.escribir_catalogo_home(publicado, {"set-de-3": "/set-de-3"}, {})
    tarjetas = leer(tmp_path / "index.html").split("<!-- catalogo:inicio")[1].split("<!-- catalogo:fin -->")[0]
    assert ('href="/set-de-3"' in tarjetas) == (pieza is None)


def test_la_home_dice_los_precios_del_catalogo(catalogo):
    html = leer(PUBLICO / "index.html")
    desde = gp.dinero(min(gp.precio_num(catalogo[p]["precio"]) for p in gp.a_la_venta(catalogo)))
    huecos = re.findall(r'<span data-precio="([^"]+)">([^<]*)</span>', html)
    assert huecos
    for clave, valor in huecos:
        assert valor == (desde if clave == "desde" else precio(catalogo, clave)), clave
    # Ningún "desde $N" suelto, tampoco en las descripciones
    # (las puertas dicen desde cuánto sale lo suyo, y las escribe el generador)
    sin_puertas = re.sub(r"<!-- puertas:inicio -->.*?<!-- puertas:fin -->", "", html, flags=re.S)
    assert set(re.findall(r"[Dd]esde (\$\d+(?:,\d+)?)", texto(sin_puertas) + " ".join(
        re.findall(r"<meta [^>]*>", html)))) == {desde}
    # Y ningún precio escrito a mano fuera de los huecos, las tarjetas y el schema
    resto = re.sub(r"<span data-precio[^>]*>[^<]*</span>|<!-- (catalogo|puertas):inicio.*?fin -->"
                   r"|<script.*?</script>|<meta [^>]*>", "", html, flags=re.S)
    assert not re.findall(r"\$\d+", resto)


def test_la_home_no_tiene_lo_que_se_quito():
    html = leer(PUBLICO / "index.html")
    assert len(re.findall(r"<h1[ >]", html)) == 1
    for sobra in ('class="float"', "aggregateRating", '"review"', "Consultorio", "Andrés",
                  "Purchase"):
        assert sobra not in html, sobra


def test_la_garantia_sale_de_un_solo_sitio():
    textos = json.loads(leer(TEXTOS))
    larga, corta = textos["garantia"], textos["garantiaCorta"]
    fichas = [f"bonsais/{r.name}" for r in (PUBLICO / "bonsais").glob("*.html")]
    for pagina in ["index.html", "set-de-3.html", "regalo.html", *fichas]:
        visible = re.sub(r"<script\b.*?</script>", "", leer(PUBLICO / pagina), flags=re.S)
        assert visible.count(larga) == 1, pagina
        if pagina != "regalo.html":
            assert corta in visible, pagina
    for fuente in (ANUNCIOS, gp.PRODUCTOS, PUBLICO.parent / "plantillas" / "producto.html"):
        assert larga not in leer(fuente) and corta not in leer(fuente)


def test_la_azalea_tiene_ficha_y_tres_fotos(catalogo):
    assert catalogo["azalea"]["pagina"] == "/bonsais/azalea"
    html = leer(PUBLICO / "bonsais" / "azalea.html")
    fotos = sorted((PUBLICO / "Images" / "productos" / "azalea").glob("*.webp"))
    assert len(fotos) == 3
    for foto in fotos:
        assert foto.name in html


def test_la_apertura_y_el_regalo_siguen_al_catalogo(catalogo):
    CORTOS = {"juniperus-shakan": "Junípero Shakan"}
    home = leer(PUBLICO / "index.html")
    apagado = copy.deepcopy(catalogo)
    apagado["juniperus-shakan"]["activo"] = False
    sin = gp.rellenar_home(home, apagado, CORTOS)
    assert 'class="apertura-cual"' not in sin
    # Y vuelve cuando se enciende otra vez
    assert 'class="apertura-cual"' in gp.rellenar_home(sin, catalogo, CORTOS)
    # Sin nada que regalar no hay bloque; con la Gardenia apagada, va sin su foto
    apagado["guayacan"]["activo"] = apagado["gardenia"]["activo"] = False
    assert "Images/portada/gardenia.webp" not in gp.puertas_home(apagado, {})
    caro = copy.deepcopy(catalogo)
    caro["arbol-del-te"]["precio"] = caro["bonsai-mini-juniperus-horizontalis"]["precio"] = "$28"
    assert '<span data-precio="desde">$28</span>' in gp.rellenar_home(home, caro, CORTOS)


def test_la_portada_va_en_orden_y_sin_las_secciones_borradas():
    home = leer(PUBLICO / "index.html")
    orden = ['class="apertura"', 'id="catalogo"', 'class="resenas"', 'id="como-funciona"',
             'class="regalo"', 'id="test"', 'id="faq"', '<footer class="pie">']
    posiciones = [home.index(marca) for marca in orden]
    assert posiciones == sorted(posiciones)
    for fuera in ('class="trust"', "envio-regla", 'id="cierre"', 'class="eyebrow"', 'class="rv', 'id="por-cual-empiezo"', 'id="blog"', "#por-cual-empiezo", "filter-tab"):
        assert fuera not in home, fuera
    assert 'href="/blog"' in home and 'id="incluye"' in home


def test_sin_marcas_de_la_portada_el_generador_termina_con_error(catalogo):
    html = leer(PUBLICO / "index.html")
    sin_marca = html.replace("<!-- apertura:inicio -->", "")
    with pytest.raises(SystemExit):
        gp.rellenar_home(sin_marca, catalogo, {})


def test_no_queda_la_garantia_vieja():
    prohibidas = ("garantía de 30 días", "garantía de supervivencia", "no sobrevive a sus primeros")
    raiz = PUBLICO.parent
    for carpeta in (PUBLICO, raiz / "plantillas", raiz / "datos"):
        for ruta in carpeta.rglob("*"):
            if ruta.suffix not in {".html", ".json", ".js", ".xml", ".txt", ".md", ".css"}:
                continue
            limpio = re.sub(r"</?(?:strong|b|em|i|span|br)\b[^>]*>", " ", leer(ruta))
            limpio = " ".join(limpio.split()).casefold()
            for frase in prohibidas:
                assert frase not in limpio, f"{ruta.relative_to(raiz)}: {frase}"


def test_el_set_abre_con_sus_tres_arboles_en_una_mesa(catalogo):
    html = leer(PUBLICO / "set-de-3.html")
    hero = html.split('class="an-foto"')[1].split('class="an-texto"')[0]
    trio, real = hero.split('<figure class="foto an-real">')
    assert 'class="foto rincon trio es-recorte"' in trio
    assert re.search(r'aria-label="Bonsáis Junípero Shakan, Gardenia y Azalea[^"]*"', trio)
    for pieza in catalogo["set-de-3"]["piezas"]:
        assert catalogo[pieza]["recorte"] in trio
    # El pie es de la foto real, no del recorte
    assert "pie-foto" not in trio and "Base decorada no incluida" in real
    assert "Images/anuncios/set-de-3.webp" in real
    # Las tres sombras van dentro del HTML: que no engorden la página
    sombras = re.findall(r"--sombra:url\(&quot;(.*?)&quot;\)", trio)
    assert len(sombras) == 3 and sum(map(len, sombras)) < 5000


def test_regalo_abre_con_el_guayacan_en_su_rincon(catalogo):
    hero = leer(PUBLICO / "regalo.html").split('class="an-foto"')[1].split('class="an-texto"')[0]
    assert 'class="foto es-recorte rincon"' in hero and catalogo["guayacan"]["recorte"] in hero
    assert "Base decorada no incluida" in hero.split('<figure class="foto an-real">')[1]


def test_rincones_json_esta_al_dia(catalogo):
    publicado = {pid: p for pid, p in catalogo.items() if gp.esta_publicado(p, catalogo)}
    datos = json.loads(leer(PUBLICO / "data" / "rincones.json"))
    assert datos == gp.rincon_datos(publicado)
    assert set(datos) == {pid for pid, p in publicado.items() if p.get("recorte")}
    assert all("&quot;" not in d["style"] and "--sombra:url(" in d["style"] for d in datos.values())


def test_el_rincon_vive_en_una_sola_hoja():
    css = PUBLICO / "assets" / "css"
    assert ".rincon" in leer(css / "rincon.css")
    assert not re.search(r"^[^/\n]*\.rincon[^\n]*[,{]$", leer(css / "producto.css") + leer(css / "anuncio.css")
                         .replace(".an-marco:not(.rincon) img {", ""), flags=re.M)
    for pagina in ("set-de-3.html", "regalo.html", "bonsais/guayacan.html"):
        assert "assets/css/rincon.css" in leer(PUBLICO / pagina), pagina


@pytest.mark.parametrize("slug", PAGINAS)
def test_los_recortes_de_las_tarjetas_no_esperan(slug):
    """Con lazy se veía la sombra sin árbol."""
    rejilla = leer(PUBLICO / f"{slug}.html").split('<div class="an-rejilla">')[1]
    recortes = re.findall(r'<img[^>]*Images/recortes/[^>]*>', rejilla.split('class="an-blk')[0])
    assert recortes
    assert all('-480.webp" loading="eager" fetchpriority="low"' in r for r in recortes)


def test_el_inicio_del_test_abre_con_el_recorte_y_su_sombra(catalogo):
    html = leer(PUBLICO / "encuentra-tu-bonsai.html")
    recorte = catalogo["juniperus-shakan"]["recorte"]
    hero = html.split('id="tInicio"')[1].split('class="t-inicio-texto"')[0]
    assert 'class="t-inicio-foto es-recorte rincon"' in hero and "--sombra:url(" in hero
    assert f'src="{recorte}"' in hero
    assert f'<link rel="preload" as="image" href="{recorte}"' in html
    assert "assets/css/rincon.css" in html
    # La escribe el generador: volver a escribirla no cambia nada
    assert gp.rellenar_test(html, catalogo) == html


def test_sin_marcas_en_el_test_el_generador_termina_con_error(catalogo):
    with pytest.raises(SystemExit):
        gp.rellenar_test("<html></html>", catalogo)


def test_el_test_pide_los_rincones_como_opcionales():
    js = leer(PUBLICO / "assets" / "js" / "test.js")
    assert "leerJSON('/data/rincones.json', true)" in js


@pytest.mark.parametrize("slug", PAGINAS)
def test_las_tarjetas_de_los_anuncios_tienen_las_dos_copias(slug):
    rejilla = leer(PUBLICO / f"{slug}.html").split('<div class="an-rejilla">')[1]
    recortes = re.findall(r'<img[^>]*Images/recortes/[^>]*>', rejilla.split('class="an-blk')[0])
    assert all("-480.webp 480w, " in r and "1000w" in r and ' sizes="' in r for r in recortes)
    assert not any('loading="lazy"' in r for r in recortes)


def test_un_producto_apagado_no_sale_en_rincones(catalogo):
    apagado = {**catalogo["gardenia"], "activo": False}
    assert gp.rincon_datos({"gardenia": apagado}) == {}


def textos_de(valor):
    if isinstance(valor, str):
        yield valor
    elif isinstance(valor, (list, dict)):
        for v in valor.values() if isinstance(valor, dict) else valor:
            yield from textos_de(v)


def test_ningun_precio_va_escrito_a_mano_en_los_datos():
    """Los precios salen de catalog.json con {precio:id} y {suelto:id}: para
    cambiarlos basta con tocar el catálogo y regenerar."""
    a_mano = re.compile(r"\$\s*\d|\b\d+(?:[.,]\d+)?\s*(?:dólares|USD)\b", re.I)
    for fuente in (ANUNCIOS, gp.PRODUCTOS):
        for texto_suelto in textos_de(json.loads(leer(fuente))):
            assert not a_mano.search(texto_suelto), f"{fuente.name}: {texto_suelto}"


@pytest.mark.parametrize("marca", [
    "{precio:no-existe}", "{precios:guayacan}", "{precio: guayacan}", "{suelto:guayacan}", "{{PLAZO}}",
])
def test_una_marca_desconocida_detiene_la_generacion(catalogo, marca):
    with pytest.raises(SystemExit):
        gp.con_catalogo({"texto": f"Cuesta {marca}."}, catalogo, {}, set())

