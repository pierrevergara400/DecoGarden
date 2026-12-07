"""El Markdown del blog: lo que se admite y, sobre todo, lo que no."""

import generar_blog as gb


def test_parrafo_con_negrita_cursiva_y_codigo():
    assert gb.md_a_html("Un **árbol** *pequeño* con `**literal**`") == (
        "      <p>Un <strong>árbol</strong> <em>pequeño</em> con <code>**literal**</code></p>"
    )


def test_el_cuerpo_empieza_en_h2():
    # El h1 es el título del artículo: un # en el cuerpo no puede competir con él
    assert gb.md_a_html("# Título") == "      <h2>Título</h2>"
    assert gb.md_a_html("### Sub") == "      <h3>Sub</h3>"


def test_listas():
    html = gb.md_a_html("- uno\n- dos\n\n1. a\n2. b")
    assert '<ul class="post-lista">' in html and "<li>dos</li>" in html
    assert '<ol class="post-lista">' in html and "<li>b</li>" in html


def test_el_html_se_escapa():
    html = gb.md_a_html('<script>alert(1)</script> & "comillas"')
    assert "<script>" not in html
    assert "&lt;script&gt;" in html and "&amp;" in html


def test_enlaces_permitidos():
    assert gb.md_a_html("[blog](/blog)") == '      <p><a href="/blog">blog</a></p>'
    externo = gb.md_a_html("[x](https://ejemplo.com)")
    assert 'target="_blank" rel="noopener"' in externo


def test_enlace_javascript_se_descarta():
    html = gb.md_a_html("[clic](javascript:alert(1))")
    assert "<a" not in html and "javascript:" not in html.split("clic")[0]


def test_imagen_con_ruta_peligrosa_se_descarta():
    assert gb.md_a_html("![x](javascript:alert)") == ""
    # Con paréntesis dentro ya no es una imagen: queda como texto, sin enlace
    raro = gb.md_a_html("![x](javascript:alert(1))")
    assert "<img" not in raro and "<a" not in raro
    assert "<img" in gb.md_a_html("![un bonsái](Images/blog/a.webp)")


def test_fecha_larga():
    assert gb.fecha_larga("2026-09-07") == "7 de septiembre de 2026"
    assert gb.fecha_larga("no es fecha") == "no es fecha"
