import os
import sys

ruta_raiz = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.append(ruta_raiz)
from connect import log
from Dgraph import model_Dgraph

def print_menu_dgraph():
    mm_options = {
        0: "EXIT",
        1: "Calcular camino más corto entre dos estaciones por medio de las distancias.",
        2: "Mostrar y consultar estaciones adyacentes a una estación.",
        3: "Identificar las estaciones con mayor número de pasajeros.",
        4: "Mostrar estaciones donde se puede transbordar a otra línea de transporte.",
        5: "Determinar la validez de un camino.",
        6: "Encontrar rutas alcanzables por una determinada cantidad de saltos dentro del grafo.",
        7: "Buscar rutas alternativas con un transbordo.",
        8: "Mostrar todas las estaciones relacionadas a una línea.",
    }
    for key in mm_options.keys():
        print(key, '--', mm_options[key])

def actions_dgraph(db):
    while(True):
        print("\n" + "="*50)
        print_menu_dgraph()
        try:
            option = int(input('\nEnter your choice: '))
        except ValueError:
            print("Please enter a valid number.")
            continue

        try:
            if option == 0:
                print(f"\nExiting...")
                break

            elif option == 1:
                print(f"\nQ1: Consulta el camino más corto entre dos estaciones por medio de las distancias.")
                model_Dgraph.query1(db)

            elif option == 2:
                print(f"\nQ2: Consulta de estaciones adyacentes a una estación.")
                model_Dgraph.query2(db)

            elif option == 3:
                print(f"\nQ3: Consulta de las estaciones con mayor número de pasajeros.")
                model_Dgraph.query3(db)

            elif option == 4:
                print(f"\nQ4: Consulta de estaciones donde se puede transbordar a otra línea de transporte.")
                model_Dgraph.query4(db)

            elif option == 5:
                print(f"\nQ5: Consulta de la validez de un camino.")
                model_Dgraph.query5(db)

            elif option == 6:
                print(f"\nQ6: Consulta de las rutas alcanzables por una determinada cantidad de saltos dentro del grafo.")
                model_Dgraph.query6(db)

            elif option == 7:
                print(f"\nQ7: Consulta de rutas alternativas con un transbordo.")
                model_Dgraph.query7(db)

            elif option == 8:
                print(f"\nQ8: Consulta de todas las estaciones relacionadas a una línea.")
                model_Dgraph.query8(db)

            else:
                print("Invalid option. Please try again.")
        except Exception as e:
            log.error("Error en consulta Dgraph (opcion %s): %s", option, e)
            print(f"Error al ejecutar la consulta: {e}")