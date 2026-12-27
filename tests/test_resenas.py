"""Las reseñas son citas reales: salen de datos/resenas.json, tal cual."""

import generar_productos as gp
from rutas import PUBLICO


def leer(ruta):
    return ruta.read_text(encoding="utf-8")


DATOS = gp.leer_json(gp.RESENAS)
HOME = leer(PUBLICO / "index.html")


def test_la_home_lleva_las_resenas_de_los_datos_y_la_nota_de_google():
    for r in DATOS["resenas"]:
        assert (gp.esc(r["cita"]) in HOME) == ("home" in r["paginas"]), r["nombre"]
    assert [r["nombre"] for r in DATOS["resenas"] if "home" in r["paginas"]] == [
        "Harry Vinces", "Jorge Mera", "Monica Leon"]
    assert "resena-fotos" not in HOME and "testimonio-" not in HOME
    g = DATOS["google"]
    assert f"{g['nota']} en Google · {g['total']} reseñas" in HOME
    assert f'"hasMap": "{g["url"]}"' in HOME and "maps.app.goo.gl" not in HOME


def test_una_resena_fuera_de_google_va_sin_estrellas_y_con_permiso():
    """Las de WhatsApp (o sin estrellas) no se guardan ni salen sin permiso."""
    for r in DATOS["resenas"]:
        if r["fuente"] != "Reseña en Google" or not r["estrellas"]:
            assert r["estrellas"] == 0, r["nombre"]
            assert r.get("permiso") is True, r["nombre"]


def test_las_fichas_llevan_dos_y_los_anuncios_una():
    for ruta in sorted((PUBLICO / "bonsais").glob("*.html")):
        assert leer(ruta).count('class="card resena"') == 2, ruta.name
    for nombre in ("set-de-3.html", "regalo.html"):
        html = leer(PUBLICO / nombre)
        assert html.count('class="card resena"') == 1 and "Harry Vinces" in html, nombre


def test_las_estrellas_no_van_a_los_buscadores():
    for ruta in PUBLICO.rglob("*.html"):
        assert "aggregateRating" not in leer(ruta) and '"review"' not in leer(ruta), ruta.name
