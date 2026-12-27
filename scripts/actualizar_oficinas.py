#!/usr/bin/env python3
"""
Baja el listado de oficinas de Urbano Express y lo deja en envios.json.

Uso:
    python scripts/actualizar_oficinas.py

Urbano publica sus agencias en un mapa de su web, y ese mapa se alimenta de un
endpoint público con la dirección, el horario y las coordenadas de cada una.
Leerlo de ahí en vez de copiar las direcciones a mano significa que, cuando
abran o cierren una oficina, actualizar el sitio es volver a ejecutar esto.

Lo que este script NO hace es decidir a qué ciudades envías tú: eso lo manda
`ciudades` en envios.json, que se conserva entre ejecuciones. Aquí solo se
refresca el listado de oficinas y se avisa de lo que cambió.

Revisa siempre lo que sale antes de publicarlo. Es la dirección a la que va a
ir un cliente a recoger un árbol: si Urbano la tiene desactualizada en su web,
la tendrás tú también.
"""

import json
import re
import sys
import unicodedata
import urllib.error
import urllib.request
from html import unescape

from rutas import ENVIOS as DESTINO

FUENTE = "https://www.urbano.com.ec/wp-json/wpgmza/v1/markers"
AGENCIAS = "https://www.urbano.com.ec/agencias-2/"

# Sin cabecera de navegador el servidor responde con un 403.
CABECERAS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36",
    "Accept": "application/json",
}

# Urbano publica varios mapas con el mismo endpoint. El de la página de agencias
# es el 1; los otros son viejos o internos y repiten oficinas con otras
# direcciones.
MAPA = "1"

# Puntos que no son mostrador de atención al público: bodegas y centros de
# clasificación. Se mira solo el título: la matriz de Guayaquil nombra una bodega
# en su dirección.
NO_PUBLICAS = re.compile(r"log[ií]stica|bodega\s|postal|stodom", re.I)

# Urbano mezcla en el mismo mapa sus oficinas y los negocios que operan como
# punto autorizado (una papelería, una heladería, un local de informática). A un
# cliente no le aceptaron el retiro en uno, así que no se ofrecen. La ficha de
# los agentes lo dice; los que no, se reconocen porque la dirección es un local
# ajeno.
ES_AGENTE = re.compile(r"agente\s+autorizado", re.I)
LOCAL_AJENO = re.compile(
    r"\blocal[\s:]+(?-i:[A-ZÁÉÍÓÚÑ])"  # "Local King Solutions", no "local comercial"
    r"|helader|librer|papeler|farmacia|bazar|minimarket|cyber|internet"
    r"|import(?:adora)?\b|inform[áa]tica|pesolimpio|mundo\s+express",
    re.I,
)


# Urbano lo escribe así en su web; en la nuestra va como se escribe el nombre
MAYUSCULAS = {"Lago agrio": "Lago Agrio"}


def sin_tildes(texto):
    return "".join(
        c for c in unicodedata.normalize("NFD", texto) if not unicodedata.combining(c)
    )


def limpiar(texto):
    """Quita etiquetas y deja el texto en una sola línea.

    Primero se decodifican las entidades y después se quitan las etiquetas: al
    revés, un "&lt;b&gt;" de la web de Urbano sobreviviría como "<b>" de
    verdad. Y lo que quede con < o > (un "<" suelto) se va también: en una
    dirección no tiene nada que hacer, y este texto acaba en la ficha.
    """
    texto = unescape(texto or "").replace("\xa0", " ")
    texto = re.sub(r"<[^>]*>", " ", texto)
    texto = texto.replace("<", " ").replace(">", " ")
    return re.sub(r"\s+", " ", texto).strip()


def bajar(url, cabeceras=None):
    peticion = urllib.request.Request(url, headers=cabeceras or CABECERAS)
    with urllib.request.urlopen(peticion, timeout=30) as respuesta:
        return respuesta.read().decode("utf-8", errors="replace")


def ciudades_oficiales():
    """Las ciudades del desplegable de la página de agencias.

    Es la lista que Urbano considera que tiene oficina, y sirve para agrupar:
    el título de cada marcador empieza por el nombre de su ciudad.
    """
    html = bajar(AGENCIAS, {**CABECERAS, "Accept": "text/html"})
    bloque = re.search(r"<select[^>]*>(.*?)</select>", html, re.S)
    if not bloque:
        sys.exit("No encontré el desplegable de ciudades: la página cambió.")
    valores = re.findall(r"<option[^>]*>(.*?)</option>", bloque.group(1), re.S)
    return [v for v in (limpiar(x) for x in valores) if v and "elige" not in v.lower()]


def trocear(descripcion):
    """De la ficha HTML de un marcador saca dirección y horario."""
    partes = [limpiar(p) for p in re.findall(r"<p[^>]*>(.*?)</p>", descripcion, re.S)]
    partes = [p for p in partes if p]
    horario = next((p for p in partes if re.search(r"horario", p, re.I)), "")
    direccion = next((p for p in partes if not re.search(r"horario", p, re.I)), "")
    horario = re.sub(r"^.*?horario de atenci[oó]n:?\s*", "", horario, flags=re.I)
    return direccion, horario.strip()


def ciudad_de(titulo, ciudades):
    """A qué ciudad pertenece un marcador, por el principio de su título."""
    t = sin_tildes(titulo).lower()
    coincidencias = [c for c in ciudades if t.startswith(sin_tildes(c).lower())]
    # La más larga gana: "La Libertad" antes que "Libertad".
    return max(coincidencias, key=len) if coincidencias else None


def elegir(marcadores, ciudades):
    """Una oficina de Urbano por ciudad: la matriz o, si no hay, la propia.

    Una ciudad donde solo hay agentes queda con la lista vacía: se sigue
    enviando y la oficina se confirma por WhatsApp. Si una ciudad sin matriz
    tiene más de una oficina propia, se detiene: hay que decidir a mano.
    """
    propias = {}
    descartadas = 0
    for m in marcadores:
        if str(m.get("map_id")) != MAPA:
            continue
        titulo = limpiar(m.get("title"))
        ciudad = ciudad_de(titulo, ciudades)
        if not ciudad:
            continue
        lista = propias.setdefault(ciudad, [])
        ficha = m.get("description") or ""
        direccion, horario = trocear(ficha)
        if (not direccion or NO_PUBLICAS.search(titulo) or ES_AGENTE.search(limpiar(ficha))
                or LOCAL_AJENO.search(titulo) or LOCAL_AJENO.search(direccion)):
            descartadas += 1
            continue
        lista.append({
            "nombre": MAYUSCULAS.get(titulo, titulo),
            "direccion": direccion,
            "horario": horario,
            "lat": round(float(m["lat"]), 6),
            "lng": round(float(m["lng"]), 6),
        })

    limpio = {}
    for ciudad, lista in sorted(propias.items()):
        matriz = [o for o in lista if "matriz" in o["nombre"].lower()]
        lista = matriz or lista
        if len(lista) > 1:
            nombres = "; ".join(f"{o['nombre']} ({o['direccion']})" for o in lista)
            sys.exit(f"{ciudad} tiene más de una oficina propia: {nombres}. "
                     "No escribí nada: decide cuál es la principal.")
        limpio[MAYUSCULAS.get(ciudad, ciudad)] = lista
    return limpio, descartadas


def completar(oficinas, ciudades):
    """Una ciudad a la que envías y que Urbano ya no lista no desaparece: queda
    sin oficina (por confirmar) y se devuelve para avisar."""
    faltan = [c for c in ciudades if c not in oficinas]
    return dict(sorted({**oficinas, **{c: [] for c in faltan}}.items())), faltan


def recoger():
    return elegir(json.loads(bajar(FUENTE)), ciudades_oficiales())


def main():
    try:
        oficinas, descartadas = recoger()
    except (urllib.error.URLError, json.JSONDecodeError, TimeoutError) as e:
        sys.exit(f"No pude leer las agencias de Urbano: {e}")

    previo = {}
    if DESTINO.exists():
        previo = json.loads(DESTINO.read_text(encoding="utf-8"))

    oficinas, faltan = completar(oficinas, previo.get("ciudades", []))
    antes = previo.get("oficinas", {})
    nuevas = [c for c in oficinas if c not in antes]
    idas = [c for c in antes if c not in oficinas]
    for ciudad in faltan:
        print(f"  POR CONFIRMAR  {ciudad}: no aparece en Urbano, revisa si sigues enviando ahí")

    datos = dict(previo)
    datos["_comentario"] = (
        "Oficinas de Urbano Express, bajadas de su web con scripts/actualizar_oficinas.py. "
        "No las edites a mano: se sobrescriben. Lo que sí es tuyo es 'ciudades', "
        "que decide a dónde envías, y 'entrega', que es lo que promete el sitio. "
        "Va una oficina propia de Urbano por ciudad; lista vacía = la oficina se "
        "confirma por WhatsApp."
    )
    datos["fuente"] = AGENCIAS
    datos["oficinas"] = oficinas
    datos.setdefault("ciudades", sorted(oficinas))

    DESTINO.write_text(
        json.dumps(datos, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    con = sum(1 for v in oficinas.values() if v)
    print(f"{len(oficinas)} ciudades, {con} con oficina de Urbano.")
    for ciudad, lista in oficinas.items():
        if not lista:
            print(f"  SIN OFICINA PROPIA  {ciudad}: se confirma por WhatsApp")
    if descartadas:
        print(f"  ({descartadas} puntos descartados: agentes, locales ajenos, bodegas)")
    for ciudad in nuevas:
        print(f"  NUEVA   {ciudad}")
    for ciudad in idas:
        print(f"  YA NO   {ciudad} — revisa si sigues enviando ahí")
    print(f"\nEscrito en {DESTINO.name}. Revísalo antes de publicar.")


if __name__ == "__main__":
    main()
