"""Las copias pequeñas de las fotos (scripts/fotos.py)."""

import json
import re

import pytest

import fotos
from rutas import PUBLICO

PAGINAS = sorted([*PUBLICO.glob("*.html"), *PUBLICO.glob("bonsais/*.html")])


def test_el_manifiesto_esta_al_dia():
    """Si cambias una foto y no generas, la web seguiría enseñando la vieja en pequeño."""
    manifiesto = fotos.leer_manifiesto()["fotos"]
    assert sorted(manifiesto) == fotos.originales(PUBLICO)
    for rel, foto in manifiesto.items():
        assert foto["sha1"] == fotos.huella(PUBLICO / rel), f"{rel}: ejecuta generar_productos.py"
        for ancho in foto["anchos"]:
            assert (PUBLICO / fotos.copia(rel, ancho)).is_file(), fotos.copia(rel, ancho)


def test_no_sobran_copias():
    manifiesto = fotos.leer_manifiesto()["fotos"]
    esperadas = {fotos.copia(rel, a) for rel, f in manifiesto.items() for a in f["anchos"]}
    assert {r.relative_to(PUBLICO).as_posix() for r in (PUBLICO / fotos.CARPETA).rglob("*.webp")} == esperadas


def test_las_fotos_publicadas_no_llevan_exif():
    Image = pytest.importorskip("PIL.Image")
    for rel in [*fotos.originales(PUBLICO), fotos.PORTADA_OG]:
        with Image.open(PUBLICO / rel) as im:
            assert not dict(im.getexif()), rel


def test_solo_rehace_lo_que_cambio(tmp_path):
    Image = pytest.importorskip("PIL.Image")
    carpeta = tmp_path / "Images" / "productos" / "x"
    carpeta.mkdir(parents=True)
    Image.new("RGB", (1000, 800), "green").save(carpeta / "1.webp")
    assert fotos.actualizar(tmp_path) == 1
    copia = tmp_path / "Images" / "w" / "productos" / "x" / "1-480.webp"
    with Image.open(copia) as im:
        assert im.size == (480, 384)
    copia.write_bytes(b"otra maquina")
    assert fotos.actualizar(tmp_path) == 0
    assert copia.read_bytes() == b"otra maquina"
    Image.new("RGB", (600, 600), "red").save(carpeta / "1.webp")
    assert fotos.actualizar(tmp_path) == 1
    assert not (copia.parent / "1-720.webp").exists()
    with Image.open(copia) as im:
        assert im.size == (480, 480)
    (carpeta / "1.webp").unlink()
    fotos.actualizar(tmp_path)
    assert not copia.exists()


@pytest.mark.parametrize("ruta", PAGINAS, ids=lambda r: r.relative_to(PUBLICO).as_posix())
def test_cada_foto_tiene_medidas(ruta):
    html = ruta.read_text(encoding="utf-8")
    manifiesto = fotos.leer_manifiesto()["fotos"]
    for tag in re.findall(r"<img\b[^>]*>", html):
        src = re.search(r'\ssrc="([^"]*)"', tag)
        if src and src.group(1).lstrip("/") in manifiesto:
            assert " width=" in tag and " height=" in tag, tag


def test_la_tienda_usa_miniaturas():
    tienda = json.loads((PUBLICO / "data" / "tienda.json").read_text(encoding="utf-8"))
    for p in tienda["productos"]:
        assert p["imagen"].endswith(("-160.webp", ".svg")), p["imagen"]
