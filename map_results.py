import pandas as pd
import geopandas as gpd
import pulp
import math
import folium
import sys

def normalize_route_name(name):
    if pd.isna(name):
        return ""
    return str(name).replace(' ', '').replace('-', '').upper()

def haversine(lat1, lon1, lat2, lon2):
    R = 6371.0 
    dLat = math.radians(lat2 - lat1)
    dLon = math.radians(lon2 - lon1)
    a = math.sin(dLat / 2)**2 + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dLon / 2)**2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return R * c

def main():
    print("Loading data...")
    depots_df = pd.read_csv('mta_bus_depots.csv')
    
    depot_original_routes = {}
    depot_capacities = {}
    depot_coords = {}
    route_home_depot = {}

    for _, row in depots_df.iterrows():
        depot_name = row['depot_name']
        routes_str = row['routes']
        if pd.isna(routes_str): continue
            
        routes = [normalize_route_name(r.strip()) for r in routes_str.split(',')]
        depot_original_routes[depot_name] = set(routes)
        for r in routes:
            route_home_depot[r] = depot_name

        depot_capacities[depot_name] = max(5, math.ceil(len(routes) * 1.5))
        depot_coords[depot_name] = (row['latitude'], row['longitude'])

    routes_gdf = gpd.read_file('routes_geometry.geojson')
    
    route_emissions = {}
    for _, row in routes_gdf.iterrows():
        r_name = normalize_route_name(row['route_short_name']) 
        route_emissions[r_name] = row['distance_m']

    all_valid_routes = set(route_emissions.keys()).intersection(route_home_depot.keys())
    
    for depot in depot_original_routes:
        depot_original_routes[depot] = depot_original_routes[depot].intersection(all_valid_routes)
    route_home_depot = {k: v for k, v in route_home_depot.items() if k in all_valid_routes}

    I = list(depot_capacities.keys())
    J = list(all_valid_routes)

    F = {i: 1000000 + 100000 * depot_capacities[i] for i in I}
    
    C = {}
    COST_PER_KM = 10000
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

    E = route_emissions
    total_distance = sum(E.values())
    TARGET = int(sys.argv[1]) if len(sys.argv) > 1 else 25  # % de la red a electrificar
    raw_m_env = TARGET / 100 * total_distance
    M_env = round(raw_m_env, -5)

    print(f"Solving MILP model ({TARGET}% target)...")
    model = pulp.LpProblem("Bus_Depot_Electrification", pulp.LpMinimize)
    y = pulp.LpVariable.dicts("y", I, cat='Binary')
    x = pulp.LpVariable.dicts("x", (I, J), cat='Binary')

    model += pulp.lpSum(F[i] * y[i] for i in I) + pulp.lpSum(C[i][j] * x[i][j] for i in I for j in J)
    model += pulp.lpSum(E[j] * x[i][j] for i in I for j in J) >= M_env
    for i in I: model += pulp.lpSum(x[i][j] for j in J) <= depot_capacities[i] * y[i]
    for j in J: model += pulp.lpSum(x[i][j] for i in I) <= 1

    model.solve(pulp.PULP_CBC_CMD(msg=False))
    
    if model.status != pulp.LpStatusOptimal:
        print("Model did not find optimal solution.")
        return

    remodeled_depots = [i for i in I if pulp.value(y[i]) > 0.5]
    electrified_routes = [(i, j) for i in I for j in J if pulp.value(x[i][j]) > 0.5]
    electrified_route_names = [j for i, j in electrified_routes]

    print("Generating Folium Map...")
    m = folium.Map(location=[40.730610, -73.935242], zoom_start=11, 
                   tiles='https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}',
                   attr='Tiles &copy; Esri &mdash; Esri, HERE, Garmin, &copy; OpenStreetMap contributors')

    # Color palette for depots
    colors = ['#e6194b', '#3cb44b', '#ffe119', '#4363d8', '#f58231', '#911eb4', '#46f0f0', '#f032e6']
    depot_colors = {depot: colors[idx % len(colors)] for idx, depot in enumerate(remodeled_depots)}

    # Plot all depots
    for depot in I:
        lat, lon = depot_coords[depot]
        if depot in remodeled_depots:
            # Remodeled: Large colored marker
            folium.Marker(
                location=[lat, lon],
                popup=f"<b>{depot}</b><br>Remodeled (Electric)<br>Capacity: {depot_capacities[depot]}",
                icon=folium.Icon(color='green', icon='bolt', prefix='fa')
            ).add_to(m)
            # Add a circle to highlight the catchment area
            folium.Circle(
                location=[lat, lon],
                radius=1500,
                color=depot_colors[depot],
                fill=True,
                fill_opacity=0.2
            ).add_to(m)
        else:
            # Not remodeled: Small gray circle marker
            folium.CircleMarker(
                location=[lat, lon],
                radius=4,
                popup=f"<b>{depot}</b><br>Conventional (Diesel)",
                color='gray',
                fill=True,
                fill_opacity=0.6
            ).add_to(m)

    # Plot routes
    for _, row in routes_gdf.iterrows():
        r_name = normalize_route_name(row['route_short_name'])
        geom = row['geometry']
        
        if geom is None: continue
        
        # Determine styling
        if r_name in electrified_route_names:
            # Find which depot it was assigned to
            assigned_depot = next(i for i, j in electrified_routes if j == r_name)
            color = depot_colors[assigned_depot]
            weight = 4
            opacity = 0.8
            is_reassigned = (assigned_depot != route_home_depot[r_name])
            popup_text = f"<b>Route {r_name}</b><br>Electrified<br>Assigned to: {assigned_depot}"
            if is_reassigned:
                popup_text += f"<br><i>(Moved from {route_home_depot[r_name]})</i>"
                weight = 5
                # Add dash array to show it was reassigned
                dash_array = '10, 10'
            else:
                dash_array = None
        else:
            # Not electrified
            color = '#808080'
            weight = 1
            opacity = 0.3
            dash_array = None
            popup_text = f"<b>Route {r_name}</b><br>Conventional (Diesel)"

        # Handle LineString or MultiLineString
        if geom.geom_type == 'LineString':
            locations = [(lat, lon) for lon, lat in geom.coords]
            folium.PolyLine(locations, color=color, weight=weight, opacity=opacity, popup=popup_text, dash_array=dash_array).add_to(m)
        elif geom.geom_type == 'MultiLineString':
            for line in geom.geoms:
                locations = [(lat, lon) for lon, lat in line.coords]
                folium.PolyLine(locations, color=color, weight=weight, opacity=opacity, popup=popup_text, dash_array=dash_array).add_to(m)

    output_file = f'mapas/electrified_network_map_{TARGET}.html'
    m.save(output_file)
    print(f"Map successfully saved to {output_file}")

if __name__ == '__main__':
    main()
