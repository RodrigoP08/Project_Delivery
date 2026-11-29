# Cassandra: CSV, las tablas son planas (una fila por evento), así que un CSV es ideal. 
# MongoDB: JSON, MongoDB ya utiliza este formato por lo que es forma facil de manipulación. 
# Dgraph: JSON, usaremos un JSON porque puede representar fácilmente las relaciones (objetos dentro de otros objetos) 

'''
La idea es que se tenga un archivo de los mencionados anteriormente en la carpeta data/ en la cual
se buscara la manera de extraer los datos de cada uno y realizar la poblacion de cada base de datos
'''
import csv, os, json, pydgraph 
from datetime import datetime, timedelta

from connect import log
from Cassandra import model_Cassandra
from Dgraph import model_Dgraph

#*********************************************************************************************
#DEBIDO A LOS FORMTAOS DE LAS FECHAS Y HORAS, se UTILIZO IA PARA PODER HACER HERRMAINETAS PARA PODER FORMATEAR
#EL TIPO DE DATO PARA QUE CUADRE

def to_TIMESTAMP(v): 
    #convertir a datetime
    return datetime.strptime(v, "%Y-%m-%d %H:%M:%S%z")
def to_DATE(v):      
    #convertir a date
    return datetime.strptime(v[:10], "%Y-%m-%d").date()

def leer_csv(nombre):
    with open(f"data/cassandra/{nombre}.csv", mode="r", encoding="utf-8") as archivo:
        return list(csv.DictReader(archivo))

def leer_json(nombre):
    with open(f"data/mongo/{nombre}.json", mode="r", encoding="utf-8") as archivo:
        return json.load(archivo)

def leer_json_dgraph(nombre):
    with open(f"data/dgraph/{nombre}.json", mode="r", encoding="utf-8") as archivo:
        return json.load(archivo)

def _fecha_local(v):
    return datetime.strptime(v["$date"], "%Y-%m-%dT%H:%M:%SZ") - timedelta(hours=6)

#-----------------------------------------------------------------------------------------------------    

def poblar_trips_by_user(session):
    stmt = session.prepare(model_Cassandra.INSERT_TRIPS_BY_USER)
    for f in leer_csv("trips_by_user"):
        session.execute(stmt, (
            f['user_id'], to_TIMESTAMP(f['start_time']), f['trip_id'], f['route_id'],
            f['start_station'], f['end_station'], to_TIMESTAMP(f['end_time'])
        ))
def poblar_trips_by_route(session):
    stmt = session.prepare(model_Cassandra.INSERT_TRIPS_BY_ROUTE)
    for f in leer_csv("trips_by_route"):
        session.execute(stmt, (
            f['route_id'], to_DATE(f['trip_date']), to_TIMESTAMP(f['start_time']), f['trip_id'],
            f['transport_id'], to_TIMESTAMP(f['end_time']), int(f['passenger_count'])
        ))
        
def poblar_stops_user_trip(session):
    stmt = session.prepare(model_Cassandra.INSERT_STOPS_USER_TRIP)
    for f in leer_csv("stops_user_trip"):
        session.execute(stmt, (
            f['user_id'], f['trip_id'], int(f['stop_sequence']),
            f['station_id'], f['station_name'], to_TIMESTAMP(f['arrival_time'])
        ))

def poblar_use_route_per_hour(session):
    stmt = session.prepare(model_Cassandra.INSERT_USE_ROUTE_PER_HOUR)
    for f in leer_csv("use_route_per_hour"):
        session.execute(stmt, (
            f['route_id'], to_DATE(f['usage_date']), to_TIMESTAMP(f['hour']).hour,
            int(f['passenger_count'])
        ))

def poblar_stops_user(session):
    stmt = session.prepare(model_Cassandra.INSERT_STOPS_USER)
    for f in leer_csv("stops_user"):
        session.execute(stmt, (
            f['user_id'], f['route_id'], to_TIMESTAMP(f['start_time']), f['trip_id'],
            f['start_station'], f['end_station']
        ))

def poblar_trips_transport_day(session):
    stmt = session.prepare(model_Cassandra.INSERT_TRIPS_TRANSPORT_DAY)
    for f in leer_csv("trips_transport_day"):
        session.execute(stmt, (
            f['transport_id'], to_DATE(f['service_date']), to_TIMESTAMP(f['departure_time']),
            f['trip_id'], f['route_id'], f['start_station'],
            to_TIMESTAMP(f['arrival_time']), int(f['passenger_count'])
        ))
        
def poblar_cassandra(session):
    poblar_trips_by_user(session)
    poblar_trips_by_route(session)
    poblar_stops_user_trip(session)
    poblar_trips_transport_day(session)
    poblar_use_route_per_hour(session)
    poblar_stops_user(session)
    log.info("Cassandra poblada")

#************************************************************************************************************

def poblar_routes(db):
    datos = leer_json("routes")
    for r in datos:
        r["estimated_duration"] = int(r["estimated_duration"])
        for s in r["stations"]:                       
            s["stop_sequence"] = s.pop("sequence")
    db.routes.delete_many({})
    db.routes.insert_many(datos)

def poblar_stations(db):
    datos = leer_json("stations")
    db.stations.delete_many({})
    db.stations.insert_many(datos)

def poblar_schedules(db):
    datos = leer_json("schedules")
    for h in datos:
        h["service_date"] = _fecha_local(h["service_date"])
        h["departure_time"] = _fecha_local(h["departure_time"])
        h["arrival_time"] = _fecha_local(h["arrival_time"])
    db.schedules.delete_many({})
    db.schedules.insert_many(datos, ordered=False)
    

def poblar_mongo(db):
    poblar_routes(db)
    poblar_stations(db)
    poblar_schedules(db)
    log.info("MongoDB poblada")

#************************************************************************************************************
# Dgraph

def poblar_esquema_dgraph(client):
    client.alter(pydgraph.Operation(schema=model_Dgraph.SCHEMA))

def _dgraph_ya_poblada(client):
    q = "{ n(func: type(Estacion)) { total: count(uid) } }"
    res = json.loads(client.txn(read_only=True).query(q).json)
    return bool(res["n"]) and res["n"][0]["total"] > 0

def poblar_grafo_dgraph(client):
    if _dgraph_ya_poblada(client):
        log.info("Dgraph: ya hay datos cargados, se omite (usa 'Eliminar todo' antes de repoblar)")
        return

    # El archivo viene como {"set": [...]}, set_obj necesita solo la lista de nodos
    nodos = leer_json_dgraph("dgraph_data")["set"]

    txn = client.txn()
    try:
        resp = txn.mutate(set_obj=nodos, commit_now=True)
        log.info(f"Dgraph: {len(resp.uids)} nodos creados")
    finally:
        txn.discard()

def poblar_dgraph(client):
    poblar_esquema_dgraph(client)
    poblar_grafo_dgraph(client)
    log.info("Dgraph poblada")

#************************************************************************************************************
#esto se puso para borrar la informacion en los contenedores y no tener que estar borrando y creando dockers
TABLAS_CASSANDRA = ["trips_by_user", "trips_by_route", "stops_user_trip", "trips_transport_day", "use_route_per_hour", "stops_user"]
COLECCIONES_MONGO = ["routes", "stations", "schedules"]

def borrar_cassandra(session):
    for t in TABLAS_CASSANDRA:
        session.execute(f"TRUNCATE {t}")
    log.info("Cassandra: tablas vaciadas")

def borrar_mongo(db):
    for c in COLECCIONES_MONGO:
        db[c].delete_many({})          
    log.info("MongoDB: colecciones vaciadas")

def borrar_dgraph(client):
    try:
        client.alter(pydgraph.Operation(drop_op=pydgraph.Operation.DATA))   # borra datos, conserva el esquema
    except Exception:
        client.alter(pydgraph.Operation(drop_all=True))                     # respaldo: borra todo (se recrea al poblar)
    log.info("Dgraph: datos eliminados")

def borrar_datos(cassandra_session, mongo_session, dgraph_client):
    borradores = [("Cassandra", borrar_cassandra, cassandra_session),
                  ("MongoDB", borrar_mongo, mongo_session),
                  ("Dgraph", borrar_dgraph, dgraph_client)]
    fallos = []
    for nombre, fn, conexion in borradores:
        try:
            fn(conexion)
        except Exception as e:
            log.error(f"Error borrando {nombre}: {e}")
            fallos.append(nombre)
    
    if not fallos:
        print("Datos eliminados en las 3 bases")
    else:
        print(f"Borrado terminado con errores en: {', '.join(fallos)}")
        
def poblar_datos(cassandra_session, mongo_session, dgraph_client):
    # Siempre se intentan poblar las tres bases; si una falla, se sigue con las demás
    pobladores = [
        ("Cassandra", poblar_cassandra, cassandra_session),
        ("MongoDB", poblar_mongo, mongo_session),
        ("Dgraph", poblar_dgraph, dgraph_client),
    ]
    fallos = []
    for nombre, fn, conexion in pobladores:
        try:
            fn(conexion)
        except Exception as e:
            log.error(f"Error poblando {nombre}: {e}")
            fallos.append(nombre)

    if fallos:
        print(f"Poblado terminado con errores en: {', '.join(fallos)}")
    else:
        print("Poblado de datos terminado.")