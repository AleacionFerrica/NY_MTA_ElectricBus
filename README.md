# Electrificación de la red de autobuses de Nueva York

Proyecto final de la asignatura de Supply Chain Optimization. La idea es decidir qué cocheras de la MTA conviene remodelar para operar autobuses eléctricos, planteándolo como un problema de localización de almacenes con capacidad (CWLP) y resolviéndolo con programación lineal entera mixta.

Gran parte del trabajo está en conseguir y cruzar los datos, así que el README se centra en eso.

## Integración de datos

El modelo necesita saber qué rutas salen de cada cochera y cuánto mide cada ruta. No existe una fuente que dé las dos cosas, así que se combinan dos:

1. **Cocheras (Wikipedia).** `scrape_mta_depots.py` descarga la página *Bus depots of MTA Regional Bus Operations* y extrae, para cada cochera, su distrito, coordenadas y las rutas que tiene asignadas. El resultado se guarda en `mta_bus_depots.csv` y `mta_bus_depots.json`.

2. **Rutas (GTFS de la MTA).** `process_gtfs.py` lee directamente los ZIP del feed GTFS de cada distrito (`gtfs_m.zip`, `gtfs_b.zip`, `gtfs_bx.zip`, `gtfs_q.zip`) sin descomprimirlos:
   - Une `routes.txt` → `trips.txt` → `shapes.txt` para saber qué trazados (`shape_id`) pertenecen a cada ruta.
   - Ordena los puntos por `shape_pt_sequence` y construye un `LineString` por trazado.
   - Proyecta a EPSG:2263 (Long Island, en pies) para medir la longitud, y se queda con el trazado más largo de cada ruta como representativo.
   - Si una ruta aparece en varios distritos, conserva también la versión más larga.
   - Exporta todo a `routes_geometry.geojson` en WGS84.

3. **Cruce.** Los nombres de ruta no coinciden entre fuentes (`Bx12 SBS`, `BX12-SBS`, `BX12SBS`…), así que ambos lados se normalizan con `normalize_route_name` (sin espacios ni guiones, en mayúsculas). El modelo solo trabaja con las rutas que existen en las dos fuentes.

Los feeds GTFS se descargan de la [web de desarrolladores de la MTA](https://new.mta.info/developers) y deben dejarse en la raíz del proyecto. No se incluyen en el repositorio.

## Modelo

`MILP_bus.py` plantea el CWLP con PuLP (solver CBC):

- **Decisiones:** qué cocheras se remodelan (`y_i`) y a qué cochera se asigna cada ruta electrificada (`x_ij`).
- **Objetivo:** minimizar el coste de remodelación más el coste de mover rutas a una cochera distinta de la suya (proporcional a la distancia entre cocheras).
- **Restricciones:** capacidad de cada cochera, cada ruta asignada como mucho una vez y un objetivo mínimo de kilómetros electrificados (la longitud de la ruta se usa como aproximación de sus emisiones).

`map_results.py` resuelve el modelo y dibuja el resultado en un mapa de Folium. En `mapas/` e `img/` están los mapas para objetivos del 25 %, 30 % y 35 %.

## Uso

```bash
pip install -r requirements.txt
python scrape_mta_depots.py   # cocheras  -> mta_bus_depots.csv
python process_gtfs.py        # GTFS      -> routes_geometry.geojson
python MILP_bus.py            # resuelve el modelo
python map_results.py         # genera electrified_network_map.html
```

Los CSV y el GeoJSON ya generados están incluidos, así que se puede ir directamente a los dos últimos pasos.

## Estructura

```
scrape_mta_depots.py        scraping de cocheras
process_gtfs.py             importación y procesado del GTFS
MILP_bus.py                 modelo de optimización
map_results.py              visualización del resultado
*.ipynb                     exploración de los datos y mapas
mapas/, img/                mapas generados
latex/, SCO_final_proyect_report.pdf   memoria y presentación
```
