"""Las oficinas salen de la web de Urbano: su texto no puede traer HTML."""

import json

import pytest

from actualizar_oficinas import ES_AGENTE, LOCAL_AJENO, completar, elegir, limpiar
from rutas import ENVIOS, TIENDA


def test_quita_etiquetas_y_espacios():
    assert limpiar("Av. Bolívar<br>  Local&nbsp;2 ") == "Av. Bolívar Local 2"


def test_las_etiquetas_codificadas_tampoco_pasan():
    texto = limpiar("Calle &lt;script&gt;alert(1)&lt;/script&gt; 5 &amp; 6")
    assert "<" not in texto and ">" not in texto
    assert texto.endswith("5 & 6")


CIUDADES = ["Ambato", "Otavalo", "Quito"]


def marcador(titulo, ficha="", mapa="1"):
    return {"map_id": mapa, "title": titulo, "lat": "0", "lng": "0",
            "description": ficha + f"<p>Calle de {titulo}</p><p>Horario de atención: 9 a 17</p>"}


def test_solo_la_matriz_o_la_oficina_propia_del_mapa_1():
    oficinas, _ = elegir([
        marcador("Ambato - Vieja", mapa="2"),
        marcador("Ambato - Centro"),
        marcador("Ambato - Tienda", "<h3>AGENTE AUTORIZADO TIENDA</h3>"),
        marcador("Otavalo", "<p>Av. Sucre. Local Super Geek</p>"),
        marcador("Quito - Sur"),
        marcador("Quito - Matriz"),
        marcador("Quito - Logística"),
    ], CIUDADES)
    assert {c: [o["nombre"] for o in v] for c, v in oficinas.items()} == {
        "Ambato": ["Ambato - Centro"], "Otavalo": [], "Quito": ["Quito - Matriz"]}


def test_con_dos_oficinas_propias_se_detiene():
    with pytest.raises(SystemExit, match="Ambato tiene más de una"):
        elegir([marcador("Ambato - Norte"), marcador("Ambato - Sur")], CIUDADES)


def test_local_en_minuscula_no_descarta_una_oficina_buena():
    assert not LOCAL_AJENO.search("Av. Sucre 12, local comercial 3")
    assert LOCAL_AJENO.search("Av. Sucre. LOCAL King Solutions")
    oficinas, _ = elegir([marcador("Ambato - Centro", "<p>Av. Cevallos, local comercial 2</p>")], CIUDADES)
    assert len(oficinas["Ambato"]) == 1


def test_una_ciudad_que_urbano_ya_no_lista_queda_por_confirmar():
    oficinas, faltan = completar({"Quito": [{"nombre": "Quito - Matriz"}]}, ["Otavalo", "Quito"])
    assert faltan == ["Otavalo"]
    assert oficinas == {"Otavalo": [], "Quito": [{"nombre": "Quito - Matriz"}]}


@pytest.mark.parametrize("ruta", [ENVIOS, TIENDA], ids=lambda r: r.name)
def test_una_oficina_por_ciudad_y_ninguna_de_agente(ruta):
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    oficinas = datos["oficinas"]
    assert sorted(oficinas) == sorted(datos["ciudades"])
    for ciudad, lista in oficinas.items():
        assert len(lista) == (0 if ciudad in {"La Concordia", "Otavalo"} else 1), ciudad
        for o in lista:
            texto = f"{o['nombre']} {o['direccion']}"
            assert not ES_AGENTE.search(texto) and not LOCAL_AJENO.search(texto), texto
    assert "Azucenas N44-131" in oficinas["Quito"][0]["direccion"]
    assert "Juan Tanca Marengo Km 4 1/2" in oficinas["Guayaquil"][0]["direccion"]
