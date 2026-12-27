"""El pedido: sus reglas (con Node), los datos que genera y lo que la web no
puede decir."""

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

import generar_productos as gp
from rutas import CATALOGO, ENVIOS, PUBLICO, TIENDA

RAIZ = Path(__file__).resolve().parent.parent
HTML = sorted(PUBLICO.rglob("*.html"))
JS = sorted((PUBLICO / "assets" / "js").glob("*.js"))


def leer(ruta):
    return ruta.read_text(encoding="utf-8")


@pytest.mark.parametrize("prueba", ["pedido-motor", "medicion", "test-bonsai"])
def test_reglas_en_node(prueba):
    node = shutil.which("node")
    if not node:
        # En GitHub tiene que estar: saltarse las reglas allí sería no probarlas
        assert os.environ.get("CI") != "true", "falta Node en CI"
        pytest.skip("Node no está instalado")
    r = subprocess.run(
        [node, "--test", f"tests/js/{prueba}.test.cjs"],
        cwd=RAIZ, capture_output=True, text=True, encoding="utf-8",
    )
    assert r.returncode == 0, r.stdout + r.stderr


def test_tienda_cuadra_con_el_catalogo():
    catalogo = {p["id"]: p for p in json.loads(leer(CATALOGO))}
    tienda = json.loads(leer(TIENDA))
    esperados = [
        pid for pid, p in catalogo.items()
        if gp.esta_publicado(p, catalogo) and not gp.esta_vendido(p, catalogo)
        and gp.precio_num(p["precio"]) > 0 and not gp.es_coordinada(p)
    ]
    assert [p["id"] for p in tienda["productos"]] == esperados
    for p in tienda["productos"]:
        assert p["precio"] == gp.precio_num(catalogo[p["id"]]["precio"])
        assert (PUBLICO / p["imagen"].lstrip("/")).is_file(), p["imagen"]
        assert p["url"] is None or (PUBLICO / f"{p['url'].lstrip('/')}.html").is_file()
        assert p.get("piezas") == catalogo[p["id"]].get("piezas")
    assert tienda["ciudades"] == sorted(tienda["oficinas"])
    assert tienda["entrega"]["reglaDespacho"]


def test_el_set_cuesta_menos_que_sus_piezas_sueltas():
    catalogo = {p["id"]: p for p in json.loads(leer(CATALOGO))}
    precios = {p["id"]: p for p in json.loads(leer(TIENDA))["productos"]}
    juego = precios["set-de-3"]
    assert juego["precio"] == gp.precio_num(catalogo["set-de-3"]["precio"])
    assert juego["detalle"] == "Junípero Shakan, Gardenia y Azalea"
    suelto = sum(gp.precio_num(catalogo[x]["precio"]) for x in catalogo["set-de-3"]["piezas"])
    assert sum(precios[x]["precio"] for x in juego["piezas"]) == pytest.approx(suelto)
    assert juego["precio"] < suelto
    # Y la página del Set dice esa suma, con sus centavos
    assert f"Por separado, {gp.dinero(suelto)}" in leer(PUBLICO / "set-de-3.html")


def test_el_set_se_oculta_si_se_apaga_una_pieza():
    catalogo = {p["id"]: p for p in json.loads(leer(CATALOGO))}
    juego = catalogo["set-de-3"]
    assert gp.esta_publicado(juego, catalogo)
    catalogo["gardenia"] = {**catalogo["gardenia"], "activo": False}
    assert not gp.esta_publicado(juego, catalogo)
    del catalogo["gardenia"]
    assert not gp.esta_publicado(juego, catalogo)


def test_el_enlace_a_la_pagina_propia_espera_a_que_exista(tmp_path, monkeypatch):
    monkeypatch.setattr(gp, "PUBLICO", tmp_path)
    catalogo = {"set-de-3": {"pagina": "/set-de-3"}}
    assert gp.enlaces_de_conjuntos(catalogo) == {}
    (tmp_path / "set-de-3.html").write_text("x", encoding="utf-8")
    assert gp.enlaces_de_conjuntos(catalogo) == {"set-de-3": "/set-de-3"}


def test_la_ventana_del_pedido_es_igual_en_todas_las_paginas():
    paginas = [PUBLICO / "index.html", PUBLICO / "encuentra-tu-bonsai.html",
               PUBLICO / "set-de-3.html", PUBLICO / "regalo.html",
               PUBLICO / "privacidad.html", PUBLICO / "terminos.html", PUBLICO / "blog.html",
               *sorted((PUBLICO / "blog").glob("*.html")),
               *sorted((PUBLICO / "bonsais").glob("*.html"))]
    ventanas = set()
    for pagina in paginas:
        html = leer(pagina)
        m = re.search(r'<div class="dg-pedido" id="dgPedido".*?id="dgAnuncio"[^>]*></p>', html, re.S)
        assert m, f"{pagina.name} no tiene la ventana del pedido"
        ventanas.add(m.group(0))
        for pieza in ("pedido.css", "pedido-motor.js", "pedido.js", "dg-carrito"):
            assert pieza in html, f"a {pagina.name} le falta {pieza}"
    assert len(ventanas) == 1


# Frases que la web no usa
PROHIBIDO = [
    r"bajo pedido", r"sobre pedido", r"contra ?entrega", r"última pieza", r"últimas unidades",
    r"te lo aparto", r"te lo separo", r"te lo reservo", r"sale ese mismo día", r"antes de las 12:00",
    r"<strong>12:00</strong>", r"HORA_CORTE", r"horaCorte",
    r"\ben stock\b", r"50/50", r"antes \$", r"<s>", r"<del[ >]",
    r"sale hoy", r"pago al recibir", r"quedan pocos", r"a tu puerta", r"(?<!no )tenemos local",
    r"(?<![-\w])oferta\b", r"lámpara led",
    r"availability", r"schema\.org/(InStock|OutOfStock|MadeToOrder|PreOrder|BackOrder|LimitedAvailability)",
    r"consultorio", r'"_comentario"',
    r"lo preparamos", r"preparamos tu",
]

# Todo lo que se publica y se puede leer, no solo las páginas
TEXTOS_PUBLICOS = sorted(
    r for r in PUBLICO.rglob("*")
    if r.is_file() and (r.suffix in {".html", ".js", ".json", ".css", ".txt", ".xml", ".svg"}
                        or r.name in {"_headers", "_redirects"})
)


@pytest.mark.parametrize(
    "ruta", TEXTOS_PUBLICOS,
    ids=lambda r: r.relative_to(PUBLICO).as_posix(),
)
def test_nada_que_un_cliente_no_pueda_leer(ruta):
    texto = leer(ruta)
    hallados = [p for p in PROHIBIDO if re.search(p, texto, re.I)]
    assert not hallados, f"{ruta.name}: {hallados}"


@pytest.mark.parametrize("ruta", JS, ids=lambda r: r.name)
def test_la_web_nunca_cuenta_una_compra(ruta):
    """La venta se paga después, en el chat."""
    assert not re.search(r"""['"`]Purchase['"`]""", leer(ruta))


@pytest.mark.parametrize("ruta", [PUBLICO / "blog.html", *sorted((PUBLICO / "blog").glob("*.html"))],
                         ids=lambda r: r.name)
def test_el_blog_mide_igual_que_las_fichas(ruta):
    """El píxel (que trae el aviso de cookies) y la marca del anuncio."""
    cabeza = leer(ruta).split("</head>")[0]
    assert "assets/js/pixel.js?v=" in cabeza and "assets/js/origen.js?v=" in cabeza


def test_la_regla_de_despacho_es_una_sola():
    """Donde se escribe a mano tiene que ser la misma frase de envios.json."""
    regla = json.loads(leer(ENVIOS))["entrega"]["reglaDespacho"]
    for ruta in HTML:
        texto = " ".join(re.sub(r"<[^>]+>", " ", leer(ruta)).split())
        assert texto.count("de miércoles a sábado") == texto.count(regla), ruta.name


def test_lo_retirado_se_puede_nombrar():
    tienda = json.loads(leer(TIENDA))
    ids = {p["id"] for p in tienda["productos"]}
    catalogo = {p["id"]: p for p in json.loads(leer(CATALOGO))}
    publicados = {pid for pid, p in catalogo.items() if gp.esta_publicado(p, catalogo)}
    assert set(tienda["retirados"]) == publicados - ids
    assert all(tienda["retirados"].values())


def test_ningun_producto_sin_publicar_llega_a_la_tienda():
    catalogo = {p["id"]: p for p in json.loads(leer(CATALOGO))}
    ocultos = {pid for pid, p in catalogo.items() if not gp.esta_publicado(p, catalogo)}
    assert ocultos, "sin productos ocultos esta prueba no comprueba nada"
    for tienda in (json.loads(leer(TIENDA)), gp.datos_tienda(catalogo, {}, {})):
        assert not ocultos & {p["id"] for p in tienda["productos"]}
        assert not ocultos & set(tienda["retirados"])


def test_toda_clave_que_se_guarda_esta_en_la_privacidad():
    privacidad = leer(PUBLICO / "privacidad.html")
    claves = set()
    for ruta in sorted((PUBLICO / "assets" / "js").glob("*.js")):
        codigo = leer(ruta)
        nombres = dict(re.findall(r"\b(?:const|let|var)\s+(\w+)\s*=\s*'(dg[_-][\w-]*)'", codigo))
        claves.update(nombres.values())
        for arg in re.findall(r"(?:localStorage|sessionStorage)\.setItem\(\s*([^,]+),", codigo):
            if arg.startswith("'"):
                claves.add(arg.strip("'"))
            else:  # "clave" es el parámetro de las funciones de guia.js
                assert arg in nombres or arg == "clave", f"{ruta.name}: clave sin reconocer: {arg}"
    assert {"dg_pedido", "dg_pedido_lead", "dg_origen", "dg_consent"} <= claves
    for clave in claves:
        assert f"<code>{clave}" in privacidad, f"falta {clave} en privacidad.html"


def test_no_se_publican_huecos_de_fotos():
    for ruta in HTML:
        texto = leer(ruta)
        assert "(pendiente)" not in texto and "foto — " not in texto, ruta.name
