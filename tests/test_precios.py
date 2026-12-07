"""Los precios se escriben como en WhatsApp ("$30,99") y se leen para el
schema y la pasarela."""

import pytest

import generar_productos as gp


@pytest.mark.parametrize("texto, numero", [
    ("$30,99", 30.99),
    ("$30.99", 30.99),
    ("$70", 70.0),
    ("Desde $25", 25.0),
    ("", 0.0),
    (None, 0.0),
    ("consultar", 0.0),
])
def test_precio_num(texto, numero):
    assert gp.precio_num(texto) == numero


def test_dinero_ida_y_vuelta():
    assert gp.dinero(70) == "$70"
    assert gp.dinero(30.99) == "$30,99"
    assert gp.precio_num(gp.dinero(30.5)) == 30.5


def test_precio_schema_usa_punto():
    assert gp.precio_schema("$30,99") == "30.99"
    assert gp.precio_schema("$70") == "70"


def test_lista_natural():
    assert gp.lista_natural([]) == ""
    assert gp.lista_natural(["Quito"]) == "Quito"
    assert gp.lista_natural(["Quito", "Ibarra", "Cuenca"]) == "Quito, Ibarra y Cuenca"


def test_esta_publicado():
    assert gp.esta_publicado({"id": "a"})            # sin el campo: publicado
    assert gp.esta_publicado({"activo": True})
    assert not gp.esta_publicado({"activo": False})


def test_marcas_de_plazos_en_los_textos():
    datos = {"faq": [{"r": "Sale {{DIAS_DESPACHO}} antes de las {{HORA_CORTE}}"}], "n": 3}
    rellenos = gp.con_plazos(datos)
    assert "{{" not in rellenos["faq"][0]["r"]
    assert gp.DIAS_DESPACHO in rellenos["faq"][0]["r"]
    assert rellenos["n"] == 3
