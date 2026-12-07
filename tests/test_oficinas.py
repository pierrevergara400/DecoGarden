"""Las oficinas salen de la web de Urbano: su texto no puede traer HTML."""

from actualizar_oficinas import limpiar


def test_quita_etiquetas_y_espacios():
    assert limpiar("Av. Bolívar<br>  Local&nbsp;2 ") == "Av. Bolívar Local 2"


def test_las_etiquetas_codificadas_tampoco_pasan():
    texto = limpiar("Calle &lt;script&gt;alert(1)&lt;/script&gt; 5 &amp; 6")
    assert "<" not in texto and ">" not in texto
    assert texto.endswith("5 & 6")
