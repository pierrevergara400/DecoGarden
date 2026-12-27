"""Las fotos que salen del catálogo (recortes y portada): existen y pesan poco."""

import json

import pytest

import generar_productos as gp
from rutas import CATALOGO, PUBLICO

CAT = json.loads(CATALOGO.read_text(encoding="utf-8"))


def test_cada_recorte_tiene_su_copia_y_pesa_poco():
    for item in CAT:
        if "recorte" not in item:
            continue
        grande = PUBLICO / item["recorte"]
        chica = grande.with_name(grande.stem + "-480.webp")
        assert grande.stat().st_size <= 90 * 1024, grande.name
        assert chica.stat().st_size <= 35 * 1024, chica.name


def test_las_fotos_de_la_portada_pesan_poco():
    topes = {"apertura-telefono": 90, "apertura": 200}
    fotos = sorted((PUBLICO / "Images" / "portada").glob("*.webp"))
    assert {"apertura-telefono", "apertura"} <= {f.stem for f in fotos}
    for foto in fotos:
        assert foto.stat().st_size <= topes.get(foto.stem, 170) * 1024, foto.name


def test_las_tarjetas_son_4_por_5_y_no_sobra_ninguna():
    Image = pytest.importorskip("PIL.Image")
    usadas = {i["fotoTarjeta"] for i in CAT if "fotoTarjeta" in i}
    for foto in usadas:
        with Image.open(PUBLICO / foto) as im:
            assert abs(im.width / im.height - .8) < .002 and im.width <= 1080, foto
    hay = {r.relative_to(PUBLICO).as_posix() for r in (PUBLICO / "Images" / "portada").glob("*")}
    assert hay == usadas | {"Images/portada/apertura.webp", "Images/portada/apertura-telefono.webp"}


def test_no_hay_recortes_sin_uso():
    usados = set()
    for item in CAT:
        if "recorte" in item:
            usados |= {item["recorte"], item["recorte"].replace(".webp", "-480.webp")}
    hay = {r.relative_to(PUBLICO).as_posix() for r in (PUBLICO / "Images" / "recortes").glob("*")}
    assert hay == usados


def test_los_recortes_cumplen_la_norma():
    """En su lienzo de 1000 px: el árbol cabe en 820x780 y apoya en y=900, con
    3 px de tolerancia."""
    Image = pytest.importorskip("PIL.Image")
    # La Cascada es la excepción aprobada: la maceta termina en y=759 y el
    # follaje cuelga hasta y=960, que es lo que se puede medir en la silueta
    base = {"bonsai-mini-juniperus-horizontalis": 960}
    # La Bequia mide más de ancho por una ramita real que no se corta
    ancho = {"bequia-pequena": 843}
    for item in CAT:
        if "recorte" not in item:
            continue
        with Image.open(PUBLICO / item["recorte"]) as im:
            assert im.size == (1000, 1000), item["id"]
            x0, y0, x1, y1 = im.convert("RGBA").getchannel("A").point(lambda a: 255 if a > 12 else 0).getbbox()
        assert x1 - x0 <= ancho.get(item["id"], 823) and y1 - y0 <= 783, (item["id"], x1 - x0, y1 - y0)
        assert abs(y1 - base.get(item["id"], 900)) <= 3, (item["id"], y1)
