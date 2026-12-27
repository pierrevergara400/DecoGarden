"""Comprobaciones sobre public/ tal como está, que es lo que se publica.

No generan nada: miran lo que hay en disco. Si fallan, casi siempre es que se
editó una plantilla, un .css o un .js y no se volvió a publicar.
"""

import hashlib
import re
from urllib.parse import urlsplit

import pytest

from rutas import PUBLICO, REDIRECCIONES, SITEMAP, SITIO
from sellado import rutas_absolutas

PAGINAS = sorted(PUBLICO.rglob("*.html"))


def existe(ruta_url):
    """¿Sirve Cloudflare algo en esta ruta? /foo es foo.html, / es index.html."""
    ruta = urlsplit(ruta_url).path.strip("/")
    if not ruta:
        return (PUBLICO / "index.html").is_file()
    return (PUBLICO / ruta).is_file() or (PUBLICO / f"{ruta}.html").is_file()


def nombre(ruta):
    return ruta.relative_to(PUBLICO).as_posix()


@pytest.mark.parametrize("pagina", PAGINAS, ids=nombre)
def test_sin_marcas_sin_rellenar(pagina):
    assert not re.findall(r"\{\{[A-Z_]+\}\}", pagina.read_text(encoding="utf-8"))


@pytest.mark.parametrize("pagina", PAGINAS, ids=nombre)
def test_sellos_al_dia(pagina):
    """Cada ?v= es la huella del archivo actual: si no, alguien ve la versión vieja."""
    viejos = []
    for archivo, sello in re.findall(r'(?:href|src)="/?([^"?:]+\.(?:css|js))\?v=([0-9a-f]+)"',
                                     pagina.read_text(encoding="utf-8")):
        datos = (PUBLICO / archivo).read_bytes().replace(b"\r\n", b"\n")
        if hashlib.sha1(datos).hexdigest()[:8] != sello:
            viejos.append(archivo)
    assert not viejos, f"sellos viejos: {viejos} (corre los generadores)"


@pytest.mark.parametrize("pagina", PAGINAS, ids=nombre)
def test_canonical_en_el_dominio(pagina):
    m = re.search(r'<link rel="canonical" href="([^"]+)"', pagina.read_text(encoding="utf-8"))
    if m:
        assert m.group(1).startswith(SITIO)
        assert existe(m.group(1)), f"el canonical {m.group(1)} no existe"


def test_sitemap_solo_con_paginas_que_existen():
    urls = re.findall(r"<loc>([^<]+)</loc>", SITEMAP.read_text(encoding="utf-8"))
    assert urls
    assert all(u.startswith(SITIO) for u in urls)
    assert [u for u in urls if not existe(u)] == []


def test_redirecciones_van_a_paginas_que_existen():
    rotas = []
    for linea in REDIRECCIONES.read_text(encoding="utf-8").splitlines():
        partes = linea.split()
        if len(partes) == 3 and not linea.startswith("#") and "*" not in partes[0]:
            if not existe(partes[1]):
                rotas.append(linea)
    assert rotas == []


@pytest.mark.parametrize("pagina", PAGINAS, ids=nombre)
def test_enlaces_internos(pagina):
    """Las rutas absolutas del propio sitio (/Images/..., /bonsais/...) existen."""
    html = pagina.read_text(encoding="utf-8")
    rotos = {
        destino for destino in re.findall(r'(?:href|src)="(/[^"#]*)"', html)
        if not destino.startswith("//") and urlsplit(destino).path not in ("/admin",)
        and not existe(destino)
    }
    assert not rotos, f"enlaces rotos: {sorted(rotos)}"


def test_un_solo_pie_en_todo_el_sitio():
    """El pie sale de plantillas/parciales/pie.html: si alguien lo edita a mano
    en una página, aquí se nota."""
    # Excepciones a propósito: la guía y el mensaje privados, y el 404
    paginas = ["index.html", "privacidad.html", "terminos.html", "blog.html", "set-de-3.html", "regalo.html",
               "encuentra-tu-bonsai.html",
               *(p.relative_to(PUBLICO).as_posix() for p in (PUBLICO / "bonsais").glob("*.html")),
               *(p.relative_to(PUBLICO).as_posix() for p in (PUBLICO / "blog").glob("*.html"))]
    # En el blog las rutas van absolutas (/Media/...): viven un nivel más abajo
    pies = {
        nombre: rutas_absolutas(re.search(
            r'<footer class="pie">.*?</footer>', (PUBLICO / nombre).read_text(encoding="utf-8"), re.S
        ).group(0))
        for nombre in paginas
    }
    assert len(set(pies.values())) == 1, f"pies distintos: {sorted(pies)}"
