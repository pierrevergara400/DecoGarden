"""Las correcciones de la crítica (entrega 4), para que no se deshagan."""

import json
import re
from urllib.parse import unquote

import generar_productos as gp
from rutas import ANUNCIOS, CATALOGO, PUBLICO, RAIZ


def leer(ruta):
    return ruta.read_text(encoding="utf-8")


def texto(html):
    return " ".join(re.sub(r"<[^>]+>", " ", html).split())


def test_los_anuncios_dicen_plazos_y_tres_garantias_bajo_el_boton():
    for slug in ("set-de-3", "regalo"):
        html = leer(PUBLICO / f"{slug}.html")
        arriba = texto(html.split('class="an-blk')[0].split("</head>")[1])
        assert f"Despachamos {gp.DIAS_DESPACHO}. {gp.PLAZOS}" in arriba
        for punto in ("Garantía de llegada sana", "30 días de ayuda por WhatsApp", "Foto antes del envío"):
            assert f"<li>{punto}</li>" in html
        assert "Base decorada no incluida" in arriba


def test_la_apertura_dice_una_frase_un_precio_y_una_accion():
    home = leer(PUBLICO / "index.html")
    apertura = home.split('<section class="apertura"')[1].split("</section>")[0]
    etiqueta = apertura.split('<a class="apertura-cual" href="/bonsais/junipero-shakan">')[1].split("</a>")[0]
    assert texto(etiqueta).startswith("Junípero Shakan ·") and 'data-precio="juniperus-shakan"' in etiqueta
    catalogo = {p["id"]: p for p in json.loads(leer(CATALOGO))}
    desde = gp.dinero(min(gp.precio_num(catalogo[p]["precio"]) for p in gp.a_la_venta(catalogo)))
    assert f"Desde {desde} , envío incluido." in texto(apertura)
    assert (f"A Ecuador continental: a domicilio en {gp.DOMICILIO_TXT}; "
            f"en otras ciudades, retiras en {gp.TRANSPORTISTA}.") in apertura
    assert apertura.count('class="btn-flecha ') == 1 and 'class="btn ' not in apertura
    assert re.findall(r'<a class="btn-flecha btn-flecha--claro" href="(/[^"]+)"', home) == ["/regalo"]
    assert f"Con una tarjeta y tu dedicatoria. Desde {catalogo['guayacan']['precio']}." in home
    assert re.search(r'href="/encuentra-tu-bonsai"><span class="btn-flecha-texto">Hacer el test</span>', home)


def test_no_quedan_apodos():
    """Fichas normales: nombre, frase, datos, precio y botón. Sin personajes."""
    apodos = re.compile(r"\bel (paciente|rebelde|tranquilo|terco)\b|\bla (elegante|intensa)\b|los tres juntos"
                        r"|class=\"[^\"]*\bapodo\b|\.apodo\b|\"apodo\"", re.I)
    rutas = [r for r in PUBLICO.rglob("*") if r.suffix in {".html", ".json", ".js"}]
    for ruta in [*rutas, *(RAIZ / "plantillas").rglob("*.html")]:
        hallado = apodos.search(leer(ruta))
        assert not hallado, f"{ruta.name}: {hallado.group(0) if hallado else ''}"


def test_solo_se_publica_la_edad_del_guayacan():
    catalogo = json.loads(leer(CATALOGO))
    assert [p["id"] for p in catalogo if p.get("edad")] == ["guayacan"]
    edad = re.compile(r"\b(\d+|tres|cinco|seis|ocho|nueve|diez) años\b", re.I)
    for ruta in PUBLICO.rglob("*"):
        if ruta.suffix in {".html", ".json", ".js", ".xml", ".txt"}:
            sobra = edad.findall(leer(ruta).replace("6 a 8 años", ""))
            assert not sobra, f"{ruta.name}: {sobra}"


def test_cada_tarjeta_dice_su_altura():
    home = leer(PUBLICO / "index.html")
    assert '<span class="altura">40 cm</span><span class="luz">' in home
    assert '<span class="altura">25 a 30 cm</span>' in home
    # La tarjeta no repite el latín, la descripción ni el envío
    for sobra in ('class="desc"', 'class="meta"', 'class="card-detalle"', 'class="chip"'):
        assert sobra not in home, sobra


FICHAS = sorted((PUBLICO / "bonsais").glob("*.html"))


def coordinada(ruta):
    catalogo = {p["id"]: p for p in json.loads(leer(CATALOGO))}
    paginas = json.loads(leer(PUBLICO / "data" / "paginas.json"))
    return any(catalogo[pid].get("entrega") == "coordinada" and archivo.split("/")[-1].removesuffix(".html") == ruta.stem
               for pid, archivo in paginas.items())


def test_la_ficha_dice_arriba_lo_que_decide_la_compra():
    """Sin franjas repetidas: precio, botón, envío, plazos, luz y garantía se ven
    sin abrir nada; lo demás va en acordeones."""
    for ruta in FICHAS:
        html = leer(ruta)
        assert "marquee" not in html and 'class="franja"' not in html, ruta.name
        arriba = html.split('class="product-hero"')[1].split("</section>")[0]
        assert 'class="etiqueta-envio"' in arriba and "Garantía de llegada sana" in arriba, ruta.name
        assert "<dt>Luz</dt>" in arriba and "data-principal" in arriba, ruta.name
        foto = ("Antes te mandamos la foto de tu bonsái" if coordinada(ruta)
                else "Te mandamos la foto de tu bonsái y el número de guía")
        assert foto in html, ruta.name
        if not coordinada(ruta):
            assert f'<p class="envio-nota">{gp.PLAZOS}</p>' in html, ruta.name
            assert ">Agregar al pedido</button>" in arriba, ruta.name


def test_envio_incluido_tiene_un_solo_estilo():
    for ruta in [*FICHAS, *(PUBLICO / n for n in ("set-de-3.html", "regalo.html"))]:
        html = leer(ruta)
        assert 'class="etiqueta-envio"' in html, ruta.name
        assert "ship-tag" not in html and "save-tag" not in html, ruta.name
    # La portada lo dice en una frase sobre el catálogo y junto a cada precio
    home = leer(PUBLICO / "index.html")
    assert "Con maceta, abono y envío incluido." in home
    catalogo = home.split("<!-- catalogo:inicio")[1].split("<!-- catalogo:fin -->")[0]
    assert catalogo.count("<span>envío incluido</span>") == catalogo.count("<article") == 6


def test_donde_la_foto_ensena_la_base_hay_pie():
    for pagina in ("guayacan", "bequia-pequena", "arbol-del-te", "junipero-cascada-mini"):
        html = leer(PUBLICO / "bonsais" / f"{pagina}.html")
        assert '<p class="pie-foto">Base decorada no incluida</p>' in html, pagina


def test_el_acceso_al_pedido_se_llama_igual_en_todas_las_paginas():
    paginas = [*FICHAS, *(PUBLICO / n for n in ("index.html", "set-de-3.html", "regalo.html",
                                                  "encuentra-tu-bonsai.html"))]
    for ruta in paginas:
        html = leer(ruta)
        assert 'aria-label="Ver mi pedido"' in html, ruta.name
        assert '<span class="dg-carrito-texto">Mi pedido</span>' in html, ruta.name


def test_el_pedido_avisa_el_set_arriba_y_deja_deshacer():
    ventana = leer(RAIZ / "plantillas" / "parciales" / "pedido.html")
    assert ventana.index('id="dgSugerencia"') < ventana.index('id="dgLineas"')
    assert ventana.index('id="dgVolver"') < ventana.index('class="dg-cuerpo"')
    assert "Aquí no pagas. Te mandamos los datos por WhatsApp." in ventana
    js = leer(PUBLICO / "assets" / "js" / "pedido.js")
    assert "Tu pedido está listo. Falta enviarlo por WhatsApp." in js
    assert "quitado = todo.length ? { todo } : null;" in js
    assert "313 6655" not in js


def test_lo_que_se_coordina_no_entra_al_pedido():
    catalogo = json.loads(leer(CATALOGO))
    tienda = json.loads(leer(PUBLICO / "data" / "tienda.json"))
    grandes = [p for p in catalogo if p.get("entrega") == "coordinada"]
    assert grandes
    for p in grandes:
        assert p["id"] not in {x["id"] for x in tienda["productos"]}
        dato = tienda["coordinados"][p["id"]]
        assert dato["aviso"] == "La Bequia Imperial se coordina por WhatsApp."
        assert unquote(dato["url"].split("?text=")[1]) == (
            f"Hola DecoGarden. Me interesa la Bequia Imperial ({p['precio']}, con envío incluido). "
            "¿Cómo coordinamos la entrega?")
    for ruta in PUBLICO.rglob("*.html"):
        assert 'data-agregar="bequia-imperial"' not in leer(ruta), ruta.name
        assert 'data-pedir="bequia-imperial"' not in leer(ruta), ruta.name


def test_la_ficha_coordinada_no_promete_plazos_ni_courier():
    grandes = [r for r in FICHAS if coordinada(r)]
    assert grandes
    for ruta in grandes:
        # La ventana del pedido es la misma en todas las páginas y aquí no se abre sola
        html = re.sub(r'<div class="dg-pedido" id="dgPedido".*?id="dgAnuncio"[^>]*></p>', "",
                      leer(ruta), flags=re.S)
        for frase in ("Urbano", "24 horas", "72 horas", "lunes", "Despach", "domicilio"):
            assert frase not in html, f"{ruta.name}: {frase}"
        assert "Es una pieza grande: coordinamos la entrega contigo antes del pago." in html
        assert "Coordinar por WhatsApp" in html
    assert "pieza grande" not in leer(RAIZ / "plantillas" / "parciales" / "pedido.html")


def test_con_una_sola_foto_no_hay_contador_ni_pronto():
    for ruta in FICHAS:
        html = leer(ruta)
        assert "more-slot" not in html and ">Pronto<" not in html, ruta.name
        assert ('class="contador"' in html) == (html.count('<figure class="foto') > 1), ruta.name


def test_la_edad_no_se_parte():
    assert "6\u00a0a\u00a08\u00a0años</span>" in leer(PUBLICO / "bonsais" / "guayacan.html")


def test_una_sola_cabecera_en_todo_el_sitio():
    """Sale de plantillas/parciales/cabecera.html: logo, "Mi pedido" y menú.
    Excepciones a propósito: la guía y el mensaje privados, el 404 y el archivo
    con el que Google verifica el dominio."""
    paginas = [*FICHAS, *(PUBLICO / "blog").glob("*.html"),
               *(PUBLICO / n for n in ("index.html", "set-de-3.html", "regalo.html", "blog.html",
                                       "privacidad.html", "terminos.html", "encuentra-tu-bonsai.html"))]
    assert {p.name for p in PUBLICO.rglob("*.html")} - {p.name for p in paginas} == {
        "404.html", "mensaje.html", "guia-9f3e1baa.html", "google63590f157f3d71e1.html"}
    cabeceras = set()
    for ruta in paginas:
        html = leer(ruta).replace('="/', '="')
        assert "menu.js?v=" in html and "marco.css?v=" in html, ruta.name
        # Con teclado: el botón va antes que el menú, así el Tab entra a los enlaces
        assert html.index('id="navToggle"') < html.index('id="mainNav"'), ruta.name
        cabeceras.add(re.search(r'<header class="cab">.*?</header>', html, re.S).group(0))
    assert len(cabeceras) == 1
