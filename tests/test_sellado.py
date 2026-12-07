"""sellado.py: rutas absolutas, huellas de los assets y cambio de dominio."""

import hashlib

import pytest

import sellado


def test_rutas_relativas_pasan_a_absolutas():
    html = '<img src="Images/a.webp"> <link href="assets/css/x.css"> {"imagen": "Images/b.webp"} url(Icons/i.svg)'
    assert sellado.rutas_absolutas(html) == (
        '<img src="/Images/a.webp"> <link href="/assets/css/x.css"> '
        '{"imagen": "/Images/b.webp"} url(/Icons/i.svg)'
    )


def test_rutas_absolutas_no_toca_urls_completas_ni_ya_absolutas():
    html = '<a href="https://ejemplo.com/Images/a.webp"> <img src="/Images/b.webp">'
    assert sellado.rutas_absolutas(html) == html


@pytest.fixture
def publico(tmp_path, monkeypatch):
    """Una carpeta public/ de juguete en lugar de la de verdad."""
    (tmp_path / "assets" / "js").mkdir(parents=True)
    monkeypatch.setattr(sellado, "PUBLICO", tmp_path)
    return tmp_path


def test_sella_con_la_huella_del_contenido(publico):
    (publico / "assets" / "js" / "app.js").write_bytes(b"uno\r\ndos\n")
    huella = hashlib.sha1(b"uno\ndos\n").hexdigest()[:8]  # CRLF y LF dan lo mismo
    html = '<script src="assets/js/app.js?v=00000000"></script>'
    assert sellado.sellar_assets(html) == f'<script src="assets/js/app.js?v={huella}"></script>'


def test_no_sella_lo_que_no_existe(publico):
    html = '<script src="assets/js/no-existe.js"></script>'
    assert sellado.sellar_assets(html) == html


def test_cambiar_dominio(publico, monkeypatch):
    monkeypatch.setattr(sellado, "SITIO", "https://decogarden.ec/")
    (publico / "index.html").write_text(
        '<link rel="canonical" href="https://decogarden.pages.dev/">', encoding="utf-8"
    )
    (publico / "robots.txt").write_text(
        "Sitemap: https://decogarden.pages.dev/sitemap.xml\n", encoding="utf-8"
    )
    (publico / "assets" / "js" / "mensaje.js").write_text(
        "x.fillText('decogarden.pages.dev')", encoding="utf-8"
    )

    tocados = sellado.cambiar_dominio()

    assert sorted(tocados) == ["assets/js/mensaje.js", "index.html", "robots.txt"]
    assert "https://decogarden.ec/" in (publico / "index.html").read_text(encoding="utf-8")
    assert "decogarden.ec/sitemap.xml" in (publico / "robots.txt").read_text(encoding="utf-8")
    assert "'decogarden.ec'" in (publico / "assets" / "js" / "mensaje.js").read_text(encoding="utf-8")
    # La segunda vez ya no hay nada que cambiar
    assert sellado.cambiar_dominio() == []
