import pandas as pd
import geopandas as gpd
from shapely.geometry import LineString
import zipfile
import io
import os

def normalize_route_name(name):
    """
    Normaliza 'BX12 SBS' y 'Bx12-SBS' en 'BX12SBS'
    """
    if pd.isna(name):
        return ""
    return str(name).replace(' ', '').replace('-', '').upper()

def load_valid_routes(csv_path):
    """Carga las rutas del archivo de depots y las normaliza."""
    df = pd.read_csv(csv_path)
    valid_routes = set()
    for routes_str in df['routes'].dropna():
        routes = [r.strip() for r in routes_str.split(',')]
        for r in routes:
            valid_routes.add(normalize_route_name(r))
    return valid_routes

def process_gtfs_zip(zip_path, valid_routes):
    """Procesa un archivo ZIP GTFS y devuelve un GeoDataFrame con las rutas filtradas."""
    with zipfile.ZipFile(zip_path, 'r') as z:
        routes_df = pd.read_csv(io.BytesIO(z.read('routes.txt')), dtype=str)
        trips_df = pd.read_csv(io.BytesIO(z.read('trips.txt')), dtype=str)
        shapes_df = pd.read_csv(io.BytesIO(z.read('shapes.txt')), 
                                dtype={'shape_pt_sequence': int, 'shape_pt_lat': float, 'shape_pt_lon': float})
        
    # Normalizamos el nombre de la ruta y filtramos
    routes_df['norm_route'] = routes_df['route_short_name'].apply(normalize_route_name)
   # routes_df = routes_df[routes_df['norm_route']]#.isin(valid_routes)]
    
    if routes_df.empty:
        return gpd.GeoDataFrame()

    # Unimos trips con routes para tener el nombre de la ruta por cada trip
    trips_routes = trips_df.merge(routes_df[['route_id', 'route_short_name', 'norm_route']], on='route_id', how='inner')
    
    # Solo necesitamos shape_ids únicos asociados a su ruta
    shape_to_route = trips_routes[['shape_id', 'route_short_name', 'norm_route']].drop_duplicates()
    
    # Filtramos shapes.txt para no procesar geometrías que no necesitamos
    valid_shape_ids = shape_to_route['shape_id'].unique()
    shapes_df = shapes_df[shapes_df['shape_id'].isin(valid_shape_ids)]
    
    # Ordenamos los puntos de cada shape por su secuencia
    shapes_df = shapes_df.sort_values(['shape_id', 'shape_pt_sequence'])
    
    # Creamos las geometrías LineString
    lines = []
    for shape_id, group in shapes_df.groupby('shape_id'):
        if len(group) > 1:
            coords = list(zip(group['shape_pt_lon'], group['shape_pt_lat']))
            lines.append({'shape_id': shape_id, 'geometry': LineString(coords)})
            
    if not lines:
        return gpd.GeoDataFrame()
        
    gdf_shapes = gpd.GeoDataFrame(lines, crs="EPSG:4326")
    gdf_shapes = gdf_shapes.merge(shape_to_route, on='shape_id', how='inner')
    
    # Proyectamos a EPSG:2263 (Sistema de coordenadas de Nueva York) para medir distancia en metros
    gdf_shapes = gdf_shapes.to_crs("EPSG:2263")
    gdf_shapes['distance_m'] = gdf_shapes.geometry.length
    
    # Para cada ruta, nos quedamos con el shape más largo (representativo)
    idx_longest = gdf_shapes.groupby('norm_route')['distance_m'].idxmax()
    gdf_longest = gdf_shapes.loc[idx_longest].copy()
    
    # Volvemos a WGS84 (lat/lon) para guardarlo estándar
    gdf_longest = gdf_longest.to_crs("EPSG:4326")
    return gdf_longest

def main():
    depots_csv = 'mta_bus_depots.csv'
    valid_routes = load_valid_routes(depots_csv)
    print(f"Rutas válidas cargadas desde {depots_csv}: {len(valid_routes)}")
    
    zip_files = ['gtfs_m.zip', 'gtfs_b.zip', 'gtfs_bx.zip', 'gtfs_q.zip']
    gdfs = []
    
    for zf in zip_files:
        if os.path.exists(zf):
            print(f"Procesando {zf}...")
            gdf = process_gtfs_zip(zf, valid_routes)
            if not gdf.empty:
                gdfs.append(gdf)
                print(f" -> Encontradas {len(gdf)} rutas coincidentes en {zf}")
            else:
                print(f" -> No se encontraron rutas coincidentes en {zf}")
        else:
            print(f"Archivo {zf} no encontrado. Se omite.")
            
    if gdfs:
        final_gdf = pd.concat(gdfs, ignore_index=True)
        
        # En caso de que una misma ruta aparezca en más de un archivo zip (cruza boroughs),
        # nos quedamos con la versión más larga globalmente.
        idx = final_gdf.groupby('norm_route')['distance_m'].idxmax()
        final_gdf = final_gdf.loc[idx].copy()
        
        # Limpiamos las columnas para dejar el archivo de salida limpio
        final_gdf = final_gdf[['route_short_name', 'shape_id', 'distance_m', 'geometry']]
        
        output_file = 'routes_geometry.geojson'
        final_gdf.to_file(output_file, driver='GeoJSON')
       # print(f"\n¡Éxito! Se guardaron {len(final_gdf)} rutas representativas en {output_file}")
        print(final_gdf)
        
    else:
        print("\nNo se procesó ninguna ruta.")

if __name__ == '__main__':
    main()
