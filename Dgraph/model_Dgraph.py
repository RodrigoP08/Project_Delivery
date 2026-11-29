import json
import unicodedata
import pydgraph

from connect import log

RUTA_JSON = "data/dgraph/transporte.json"

SCHEMA = """
Id_Linea: int @index(int) .
Name_Linea: string @index(term, exact) .
Tipo_Transporte: string @index(exact) .

Id_Estacion: int @index(int) .
Name_Estacion: string @index(term, exact, trigram) .
location: geo @index(geo) .
Pasajeros_diarios: int @index(int) .

TIENE_ESTACION: [uid] @reverse .
PERTENECE_LINEA: [uid] @reverse .
CONECTA_CON: [uid] .

type LineaTransporte {
    Id_Linea
    Name_Linea
    Tipo_Transporte
    TIENE_ESTACION
}

type Estacion {
    Id_Estacion
    Name_Estacion
    location
    Pasajeros_diarios
    PERTENECE_LINEA
    CONECTA_CON
}
"""


# ------------------------------------------------------------------
# ESQUEMA Y CARGA
# ------------------------------------------------------------------
def create_schema(client):
    client.alter(pydgraph.Operation(schema=SCHEMA))
    log.info("Dgraph: esquema creado")


def load_data(client):
    res = _query(client, "{ n(func: type(Estacion)) { total: count(uid) } }")
    if res["n"] and res["n"][0]["total"] > 0:
        log.info("Dgraph: ya hay datos cargados, se omite la carga")
        return

    with open(RUTA_JSON, mode="r", encoding="utf-8") as f:
        nodos = json.load(f)["set"]

    txn = client.txn()
    try:
        resp = txn.mutate(set_obj=nodos, commit_now=True)
        log.info(f"Dgraph: {len(resp.uids)} nodos creados")
    finally:
        txn.discard()


# ------------------------------------------------------------------
# HELPERS
# ------------------------------------------------------------------
def _query(client, q, variables=None):
    res = client.txn(read_only=True).query(q, variables=variables)
    return json.loads(res.json)


def _norm(s):
    """Minúsculas y sin acentos, para que 'juarez' encuentre 'Juárez'."""
    s = unicodedata.normalize("NFD", s)
    return "".join(c for c in s if unicodedata.category(c) != "Mn").lower().strip()


def _catalogo(client):
    q = """
    {
      estaciones(func: type(Estacion), orderasc: Id_Estacion) {
        uid
        Id_Estacion
        Name_Estacion
        Pasajeros_diarios
      }
    }
    """
    return _query(client, q)["estaciones"]


def _resolver(cat, texto):
    """Busca una estación por nombre. Si hay varias coincidencias, selecciona elegir."""
    norm = _norm(texto)
    if not norm:
        return None
    coincidencias = ([e for e in cat if _norm(e["Name_Estacion"]) == norm]
                     or [e for e in cat if norm in _norm(e["Name_Estacion"])])
    if not coincidencias:
        print(f"  No se encontró la estación '{texto}'")
        return None
    if len(coincidencias) == 1:
        return coincidencias[0]
    print(f"  '{texto}' coincide con varias estaciones:")
    for i, e in enumerate(coincidencias, 1):
        print(f"    {i}. {e['Name_Estacion']}")
    try:
        return coincidencias[int(input("  Elige el número: ")) - 1]
    except (ValueError, IndexError):
        print("  Selección inválida")
        return None


def _pedir_estacion(cat, mensaje):
    return _resolver(cat, input(mensaje))


# ------------------------------------------------------------------
# Q1: camino más corto por distancia
# ------------------------------------------------------------------
def query1(client):
    cat = _catalogo(client)
    nombres = {e["uid"]: e["Name_Estacion"] for e in cat}
    origen = _pedir_estacion(cat, "Estación origen: ")
    destino = _pedir_estacion(cat, "Estación destino: ") if origen else None
    if not origen or not destino:
        return

    q = f"""
    {{
      path as shortest(from: {origen['uid']}, to: {destino['uid']}) {{
        CONECTA_CON @facets(distancia_km)
      }}
      ruta(func: uid(path)) {{ uid }}
    }}
    """
    data = _query(client, q)
    caminos = data.get("_path_", [])
    if not caminos:
        print("No existe camino entre esas estaciones")
        return

    nodo = caminos[0]
    km = nodo.get("_weight_")
    secuencia = []
    while nodo:
        secuencia.append(nombres.get(nodo["uid"], nodo["uid"]))
        sig = nodo.get("CONECTA_CON")
        nodo = sig[0] if isinstance(sig, list) else sig

    print(f"\nCamino más corto ({len(secuencia) - 1} tramos, {km:.2f} km):")
    print("  " + " -> ".join(secuencia))


# ------------------------------------------------------------------
# Q2: estaciones adyacentes
# ------------------------------------------------------------------
def query2(client):
    cat = _catalogo(client)
    est = _pedir_estacion(cat, "Nombre de la estación: ")
    if not est:
        return

    q = f"""
    {{
      est(func: uid({est['uid']})) {{
        Name_Estacion
        CONECTA_CON @facets(distancia_km, tiempo_min, tipo, linea) {{
          Name_Estacion
        }}
      }}
    }}
    """
    data = _query(client, q)["est"]
    vecinos = data[0].get("CONECTA_CON", []) if data else []
    print(f"\nEstaciones adyacentes a {est['Name_Estacion']}:")
    if not vecinos:
        print("  (ninguna)")
    for v in vecinos:
        print(f"  - {v['Name_Estacion']}: "
              f"{v.get('CONECTA_CON|distancia_km')} km, "
              f"{v.get('CONECTA_CON|tiempo_min')} min, "
              f"{v.get('CONECTA_CON|tipo')} ({v.get('CONECTA_CON|linea')})")


# ------------------------------------------------------------------
# Q3: estaciones con más pasajeros
# ------------------------------------------------------------------
def query3(client):
    n = int(input("¿Cuántas estaciones mostrar?: "))
    q = f"""
    {{
      top(func: type(Estacion), orderdesc: Pasajeros_diarios, first: {n}) {{
        Name_Estacion
        Pasajeros_diarios
        PERTENECE_LINEA {{ Name_Linea }}
      }}
    }}
    """
    print("\nEstaciones con mayor número de pasajeros diarios:")
    for i, e in enumerate(_query(client, q)["top"], 1):
        lineas = ", ".join(l["Name_Linea"] for l in e.get("PERTENECE_LINEA", []))
        print(f"  {i}. {e['Name_Estacion']}: {e['Pasajeros_diarios']} ({lineas})")


# ------------------------------------------------------------------
# Q4: estaciones con transbordo
# ------------------------------------------------------------------
def query4(client):
    # a) estaciones que pertenecen a 2 o más líneas
    q = """
    {
      var(func: type(Estacion)) { n as count(PERTENECE_LINEA) }
      transbordos(func: uid(n), orderdesc: val(n)) @filter(ge(val(n), 2)) {
        Name_Estacion
        PERTENECE_LINEA { Name_Linea }
      }
    }
    """
    print("\nEstaciones compartidas por varias líneas:")
    for e in _query(client, q)["transbordos"]:
        lineas = ", ".join(l["Name_Linea"] for l in e["PERTENECE_LINEA"])
        print(f"  - {e['Name_Estacion']}: {lineas}")

    # b) transbordos peatonales entre estaciones distintas
    q = """
    {
      est(func: type(Estacion)) {
        Name_Estacion
        CONECTA_CON @facets(tipo, distancia_km, tiempo_min, linea) { Name_Estacion }
      }
    }
    """
    print("\nTransbordos peatonales entre estaciones cercanas:")
    hubo = False
    for e in _query(client, q)["est"]:
        for v in e.get("CONECTA_CON", []):
            if v.get("CONECTA_CON|tipo") == "transbordo_peatonal":
                hubo = True
                print(f"  - {e['Name_Estacion']} <-> {v['Name_Estacion']} "
                      f"({v['CONECTA_CON|linea']}, {v['CONECTA_CON|distancia_km']} km, "
                      f"{v['CONECTA_CON|tiempo_min']} min)")
    if not hubo:
        print("  (ninguno)")


# ------------------------------------------------------------------
# Q5: validez de un camino
# ------------------------------------------------------------------
def query5(client):
    cat = _catalogo(client)
    texto = input("Estaciones del camino separadas por coma: ")
    estaciones = []
    for parte in texto.split(","):
        e = _resolver(cat, parte)
        if not e:
            return
        estaciones.append(e)
    if len(estaciones) < 2:
        print("Se necesitan al menos 2 estaciones")
        return

    total_km = total_min = 0.0
    for a, b in zip(estaciones, estaciones[1:]):
        q = f"""
        {{
          tramo(func: uid({a['uid']})) {{
            CONECTA_CON @filter(uid({b['uid']})) @facets(distancia_km, tiempo_min) {{ uid }}
          }}
        }}
        """
        r = _query(client, q)["tramo"]
        conexion = r[0].get("CONECTA_CON") if r else None
        if not conexion:
            print(f"\nCamino INVÁLIDO: {a['Name_Estacion']} no se conecta con {b['Name_Estacion']}")
            return
        total_km += conexion[0].get("CONECTA_CON|distancia_km", 0)
        total_min += conexion[0].get("CONECTA_CON|tiempo_min", 0)

    print(f"\nCamino VÁLIDO: {total_km:.2f} km, {total_min:.0f} min")


# ------------------------------------------------------------------
# Q6: alcanzables en N saltos (BFS, un query por nivel)
# ------------------------------------------------------------------
def query6(client):
    cat = _catalogo(client)
    nombres = {e["uid"]: e["Name_Estacion"] for e in cat}
    est = _pedir_estacion(cat, "Estación de partida: ")
    if not est:
        return
    saltos = int(input("Número de saltos: "))

    visitados = {est["uid"]: 0}
    frontera = [est["uid"]]
    for nivel in range(1, saltos + 1):
        if not frontera:
            break
        q = f"""
        {{
          f(func: uid({",".join(frontera)})) {{ CONECTA_CON {{ uid }} }}
        }}
        """
        nueva = []
        for nodo in _query(client, q)["f"]:
            for v in nodo.get("CONECTA_CON", []):
                if v["uid"] not in visitados:
                    visitados[v["uid"]] = nivel
                    nueva.append(v["uid"])
        frontera = nueva

    print(f"\nEstaciones alcanzables desde {est['Name_Estacion']} en hasta {saltos} salto(s):")
    for nivel in range(1, saltos + 1):
        grupo = [nombres[u] for u, n in visitados.items() if n == nivel]
        if grupo:
            print(f"  Salto {nivel}: {', '.join(sorted(grupo))}")


# ------------------------------------------------------------------
# Q7: rutas alternativas con un transbordo (CONECTA_CON encadenada)
# ------------------------------------------------------------------
def query7(client):
    cat = _catalogo(client)
    a = _pedir_estacion(cat, "Estación origen: ")
    b = _pedir_estacion(cat, "Estación destino: ") if a else None
    if not a or not b:
        return
    if a["uid"] == b["uid"]:
        print("El origen y el destino son la misma estación")
        return

    # Dos saltos encadenados: origen -> intermedia -> destino.
    # El filtro del segundo CONECTA_CON deja solo las intermedias que llegan al destino.
    q = f"""
    {{
      rutas(func: uid({a['uid']})) {{
        CONECTA_CON @facets(distancia_km, tiempo_min, linea) {{
          uid
          Name_Estacion
          CONECTA_CON @filter(uid({b['uid']})) @facets(distancia_km, tiempo_min, linea) {{
            uid
          }}
        }}
      }}
    }}
    """
    data = _query(client, q)["rutas"]
    intermedias = data[0].get("CONECTA_CON", []) if data else []

    opciones = []
    for m in intermedias:
        if m["uid"] == b["uid"]:
            continue
        for d in m.get("CONECTA_CON", []):          # solo las que sí llegan al destino
            km = m.get("CONECTA_CON|distancia_km", 0) + d.get("CONECTA_CON|distancia_km", 0)
            mins = m.get("CONECTA_CON|tiempo_min", 0) + d.get("CONECTA_CON|tiempo_min", 0)
            l1 = m.get("CONECTA_CON|linea")
            l2 = d.get("CONECTA_CON|linea")
            opciones.append((km, mins, m["Name_Estacion"], l1, l2))

    if not opciones:
        print(f"\nNo hay rutas con una sola estación intermedia entre "
              f"{a['Name_Estacion']} y {b['Name_Estacion']}")
        return

    opciones.sort()                                  # primero las de menor distancia
    print(f"\nRutas de {a['Name_Estacion']} a {b['Name_Estacion']} con una estación intermedia:")
    for i, (km, mins, medio, l1, l2) in enumerate(opciones, 1):
        cambio = " (cambio de línea)" if l1 != l2 else ""
        print(f"  {i}. {a['Name_Estacion']} -> {medio} -> {b['Name_Estacion']}  "
              f"[{l1} / {l2}]{cambio}: {km:.2f} km, {mins:.0f} min")

# ------------------------------------------------------------------
# Q8: estaciones de una línea
# ------------------------------------------------------------------
def query8(client):
    q = "{ l(func: type(LineaTransporte), orderasc: Id_Linea) { Id_Linea Name_Linea } }"
    for l in _query(client, q)["l"]:
        print(f"  {l['Id_Linea']}. {l['Name_Linea']}")
    id_linea = input("Id de la línea: ")

    q = """
    query q($id: int) {
      l(func: eq(Id_Linea, $id)) {
        Name_Linea
        Tipo_Transporte
        total: count(TIENE_ESTACION)
        TIENE_ESTACION { Id_Estacion Name_Estacion Pasajeros_diarios }
      }
    }
    """
    data = _query(client, q, variables={"$id": id_linea})["l"]
    if not data:
        print("Línea no encontrada")
        return
    l = data[0]
    print(f"\n{l['Name_Linea']} ({l['Tipo_Transporte']}), {l['total']} estaciones:")
    for e in sorted(l["TIENE_ESTACION"], key=lambda e: e["Id_Estacion"]):
        print(f"  - {e['Name_Estacion']} ({e['Pasajeros_diarios']} pasajeros/día)")


# ------------------------------------------------------------------
# BORRADO
# ------------------------------------------------------------------
def delete_all(client):
    client.alter(pydgraph.Operation(drop_all=True))
    log.info("Dgraph: grafo eliminado")