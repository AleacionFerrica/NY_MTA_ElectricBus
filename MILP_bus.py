import pandas as pd
import geopandas as gpd
import pulp
import math
import sys

def normalize_route_name(name):
    if pd.isna(name):
        return ""
    return str(name).replace(' ', '').replace('-', '').upper()

def haversine(lat1, lon1, lat2, lon2):
    """Calcula la distancia en kilómetros entre dos puntos terrestres."""
    R = 6371.0 
    dLat = math.radians(lat2 - lat1)
    dLon = math.radians(lon2 - lon1)
    a = math.sin(dLat / 2)**2 + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dLon / 2)**2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return R * c

def main():

    depots_df = pd.read_csv('mta_bus_depots.csv')
    
    # calcular K_i capacidad del deposito i
    depot_original_routes = {}
    depot_capacities = {}
    depot_coords = {}
    route_home_depot = {}

    for _, row in depots_df.iterrows():
        depot_name = row['depot_name']
        routes_str = row['routes']
        if pd.isna(routes_str):
            continue
            
        routes = [normalize_route_name(r.strip()) for r in routes_str.split(',')]
        depot_original_routes[depot_name] = set(routes)
        
        for r in routes:
            route_home_depot[r] = depot_name

        # Capacidad = Rutas actuales + 50% de margen de expansión (mínimo 5 rutas)
        depot_capacities[depot_name] = max(5, math.ceil(len(routes) * 1.5))
        depot_coords[depot_name] = (row['latitude'], row['longitude'])

    # Cargar Rutas (E_j: Distancia/Emisiones)
    routes_gdf = gpd.read_file('routes_geometry.geojson')
    
    # Crear diccionario de distancias (E_j)
    route_emissions = {}
    for _, row in routes_gdf.iterrows():
        
        r_name = normalize_route_name(row['route_short_name']) 
        route_emissions[r_name] = row['distance_m']

    # Filtrar solo las rutas que pudimos procesar en el GTFS y existen en nuestros depósitos
    all_valid_routes = set(route_emissions.keys()).intersection(route_home_depot.keys())
    
    # Actualizar depósitos para que solo contengan rutas que existen en all_valid_routes
    for depot in depot_original_routes:
        depot_original_routes[depot] = depot_original_routes[depot].intersection(all_valid_routes)
    
    route_home_depot = {k: v for k, v in route_home_depot.items() if k in all_valid_routes}


    I = list(depot_capacities.keys()) #Conjunto de depósitos de autobuses candidatos a ser remodelados 
    J = list(all_valid_routes) # Conjunto de rutas de autobús operativas

    # Definir Parámetros del Modelo
    # F_i: Coste de remodelación. Coste base 1,000,000 + 100,000 por cada ruta de capacidad
    F = {i: 1000000 + 100000 * depot_capacities[i] for i in I}
    
            
    # C_ij: Coste operativo de asignar ruta j a depot i proporcional a la distancia entre depósitos
    C = {}
    COST_PER_KM = 10000  # Coste de penalización por cada kilómetro de desplazamiento
    for i in I:
        C[i] = {}
        lat_i, lon_i = depot_coords[i]
        for j in J:
            home_depot = route_home_depot[j]
            if i == home_depot:
                C[i][j] = 0
            else:
                lat_h, lon_h = depot_coords[home_depot]
                dist_km = haversine(lat_i, lon_i, lat_h, lon_h)
                C[i][j] = dist_km * COST_PER_KM

    # E_j: Emisiones (distancia de la ruta)
    E = route_emissions
    
    # M_env: Meta de sostenibilidad. Redondeada para ser un objetivo más elegante.
    total_distance = sum(E.values())
    TARGET = int(sys.argv[1]) / 100 if len(sys.argv) > 1 else 0.35
    raw_m_env = TARGET * total_distance
    # Redondeamos al múltiplo de 100,000 metros más cercano
    M_env = round(raw_m_env, -5)

    print(f"Total depots (I): {len(I)}")
    print(f"Total routes (J): {len(J)}")
    print(f"Total network distance: {total_distance:,.2f} m")
    print(f"Electrification target ({TARGET:.0%}): {M_env:,.2f} m\n")

    # Modelo MILP con PULP
    model = pulp.LpProblem("Bus_Depot_Electrification_CWLP", pulp.LpMinimize)

    #Variables de Decisión
    
    y = pulp.LpVariable.dicts("y", I, cat='Binary') # y_i: 1 si el depot i se remodela
    
    
    x = pulp.LpVariable.dicts("x", (I, J), cat='Binary') # x_ij: 1 si la ruta j se asigna al depot i

    # Función Objetivo
    model += (
        pulp.lpSum(F[i] * y[i] for i in I) + 
        pulp.lpSum(C[i][j] * x[i][j] for i in I for j in J),
        "Total_Cost"
    )

    # Restricciones
    # Meta de Sostenibilidad
    model += (
        pulp.lpSum(E[j] * x[i][j] for i in I for j in J) >= M_env,
        "Sustainability_Target"
    )

    # Capacidad de los depósitos
    for i in I:
        model += (
            pulp.lpSum(x[i][j] for j in J) <= depot_capacities[i] * y[i],
            f"Capacity_{i}"
        )

    #  Asignación Única ruta a depot
    for j in J:
        model += (
            pulp.lpSum(x[i][j] for i in I) <= 1,
            f"Single_Assignment_{j}"
        )

    #  Resolver
    print("Solving the MILP model with PuLP...")
    model.solve(pulp.PULP_CBC_CMD(msg=False))
    
    # Mostrar Resultados
    print(f"Solver Status: {pulp.LpStatus[model.status]}")
    if model.status == pulp.LpStatusOptimal:
        print(f"\nMinimum Total Cost: ${pulp.value(model.objective):,.2f}")
        
        remodeled_depots = []
        for i in I:
            if pulp.value(y[i]) > 0.5:
                remodeled_depots.append(i)
                
        print(f"\nDepots to remodel ({len(remodeled_depots)}):")
        for i in remodeled_depots:
            assigned_routes = [j for j in J if pulp.value(x[i][j]) > 0.5]
            print(f" - {i}: {len(assigned_routes)} routes assigned (Capacity: {depot_capacities[i]})")
            if assigned_routes:
                # Mostrar algunas rutas asignadas como ejemplo
                print(f"   Routes: {', '.join(assigned_routes[:5])}{'...' if len(assigned_routes)>5 else ''}")
                

        electrified_routes_count = sum(1 for i in I for j in J if pulp.value(x[i][j]) > 0.5)
        electrified_dist = sum(E[j] * pulp.value(x[i][j]) for i in I for j in J)

        print(f"\nElectrified routes: {electrified_routes_count} out of {len(J)}")
        print(f"Total electrified distance: {electrified_dist:,.2f} m")
        print(f"Percentage of network electrified: {(electrified_dist/total_distance)*100:.1f}%")

        # Comprobar rutas reasignadas a un depot diferente
        relocated_routes = []
        for i in remodeled_depots:
            for j in J:
                if pulp.value(x[i][j]) > 0.5 and i != route_home_depot[j]:
                    relocated_routes.append((j, route_home_depot[j], i))
                    
        if relocated_routes:
            print(f"\n--- Routes reassigned to a different depot ({len(relocated_routes)}) ---")
            for r, orig, dest in relocated_routes:
                print(f" - Route {r}: From {orig} --> to {dest}")
        else:
            print("\n--- Routes reassigned to a different depot (0) ---")
            print("No routes were moved from their original depot.")

if __name__ == '__main__':
    main()
