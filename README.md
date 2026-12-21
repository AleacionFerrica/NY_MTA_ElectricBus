# Electrificación de la red de autobuses de Nueva York

Proyecto final de la asignatura de Supply Chain Optimization. La idea es decidir qué estaciones de la MTA conviene remodelar para operar autobuses eléctricos, planteándolo como un problema de localización de almacenes con capacidad (CWLP) y resolviéndolo con programación lineal entera mixta.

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

Los feeds GTFS se descargan de la [portal de datos abiertos de Nueva York](https://data.ny.gov/Transportation/MTA-General-Transit-Feed-Specification-GTFS-Static/fgm6-ccue/about_data) y deben dejarse en la raíz del proyecto. No se incluyen en el repositorio.

## Modelo

`MILP_bus.py` plantea el CWLP con PuLP (solver CBC):

- **Decisiones:** qué cocheras se remodelan (`y_i`) y a qué cochera se asigna cada ruta electrificada (`x_ij`).
- **Objetivo:** minimizar el coste de remodelación más el coste de mover rutas a una cochera distinta de la suya (proporcional a la distancia entre cocheras).
- **Restricciones:** capacidad de cada cochera, cada ruta asignada como mucho una vez y un objetivo mínimo de kilómetros electrificados (la longitud de la ruta se usa como aproximación de sus emisiones).

`map_results.py` resuelve el modelo y dibuja el resultado en un mapa de Folium.

## Resultados

Con 26 cocheras y 189 rutas, el modelo se resolvió para tres objetivos de electrificación (porcentaje de la distancia total de la red):

| | 25 % | 30 % | 35 % |
|---|---|---|---|
| Distancia objetivo (m) | 1.700.000 | 2.000.000 | 2.400.000 |
| Cocheras remodeladas | 2 | 2 | 3 |
| Rutas electrificadas | 35 | 41 | 52 |
| Rutas reasignadas | 15 | 21 | 23 |
| Coste total mínimo | 6.167.776 $ | 7.269.885 $ | 9.117.796 $ |

Hasta el 30 % sale más barato llenar dos cocheras y reasignarles rutas que remodelar una tercera. Al 35 % la capacidad ya no da para más y entra una tercera cochera, lo que dispara el coste.

En los mapas, las rutas en color están electrificadas y las discontinuas son las que cambian de cochera. Pulsa en cada imagen para abrir el mapa interactivo.

### Escenario 25 %

[![Escenario 25 %](img/electrified_network_map_25.png)](https://aleacionferrica.github.io/NY_MTA_ElectricBus/mapas/electrified_network_map_25.html)

Se remodelan **Fresh Pond** y **Jamaica**, ambas al límite de su capacidad (17 y 18 rutas). Las 15 rutas reasignadas vienen sobre todo de Grand Avenue y East New York (hacia Fresh Pond) y de Queens Village (hacia Jamaica).

### Escenario 30 %

[![Escenario 30 %](img/electrified_network_map_30.png)](https://aleacionferrica.github.io/NY_MTA_ElectricBus/mapas/electrified_network_map_30.html)

La solución cambia por completo: se remodelan **Manhattanville** (17 rutas) y **Queens Village** (24). Manhattanville recoge rutas de Manhattan y del Bronx (Mother Clara Hale, Tuskegee Airmen, Kingsbridge…) y Queens Village absorbe rutas de Jamaica y Casey Stengel. Se reasignan 21 rutas.

### Escenario 35 %

[![Escenario 35 %](img/electrified_network_map_35.png)](https://aleacionferrica.github.io/NY_MTA_ElectricBus/mapas/electrified_network_map_35.html)

Ya no basta con dos cocheras: se remodelan **Fresh Pond**, **Manhattanville** y **Jamaica**, todas llenas. Es básicamente la unión de las soluciones anteriores, con 23 rutas reasignadas y un salto de coste de casi 2 M$.

### Exploración de datos

Mapas de la fase de análisis: [red completa](https://aleacionferrica.github.io/NY_MTA_ElectricBus/mapas/map_multiple_routes.html) · [trazado de una ruta](https://aleacionferrica.github.io/NY_MTA_ElectricBus/mapas/map_route_alignment.html) · [cobertura de marquesinas](https://aleacionferrica.github.io/NY_MTA_ElectricBus/mapas/map_shelter_coverage.html)

## Uso

```bash
pip install -r requirements.txt
python scrape_mta_depots.py   # cocheras  -> mta_bus_depots.csv
python process_gtfs.py        # GTFS      -> routes_geometry.geojson
python MILP_bus.py 30         # resuelve el modelo con un objetivo del 30 %
python map_results.py 30      # genera mapas/electrified_network_map_30.html
```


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
