"""El motor de plantillas: escape automático y nada de huecos en blanco."""

import json

import jinja2
import pytest

import comun
from comun import html_seguro, json_en_html, renderizar


def test_una_variable_que_falta_para_la_publicacion():
    with pytest.raises(jinja2.UndefinedError):
        renderizar("blog.html", sitio="https://x/")  # faltan listado y schema


def test_los_textos_se_escapan_y_el_html_seguro_no():
    salida = renderizar(
        "blog.html",
        sitio="https://x/",
        listado=html_seguro('<div class="post-grid"></div>'),
        schema=html_seguro("{}"),
    )
    assert '<div class="post-grid"></div>' in salida

    # El entorno del proyecto escapa por defecto
    plantilla = comun._entorno().from_string("{{ t }} {{ h }}")
    assert plantilla.render(t="<b>", h=html_seguro("<i>")) == "&lt;b&gt; <i>"


def test_json_en_html_no_cierra_el_script():
    texto = json_en_html({"a": "</script><script>alert(1)</script>"})
    assert "</script>" not in texto
    assert json.loads(texto) == {"a": "</script><script>alert(1)</script>"}
