import urllib.request
import re
import csv
import json
from bs4 import BeautifulSoup

url = 'https://en.wikipedia.org/wiki/Bus_depots_of_MTA_Regional_Bus_Operations'
req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})

print("Fetching Wikipedia page...")
try:
    html = urllib.request.urlopen(req).read()
except Exception as e:
    print(f"Error fetching the webpage: {e}")
    exit(1)

soup = BeautifulSoup(html, 'html.parser')
print("Parsing page structure...")

# Target divisions to categorize by zone
DIVISIONS = {
    "Bronx Division": "Bronx",
    "Brooklyn Division": "Brooklyn",
    "Manhattan Division": "Manhattan",
    "Queens Division": "Queens",
    "Staten Island Division": "Staten Island"
}

depots_data = []

# Find all heading elements.
# Wikipedia Vector 2022 wraps headings in a div class="mw-heading mw-heading[234]".
# We only select the heading tags themselves to avoid duplicates, and then resolve their container.
headings = soup.find_all(['h2', 'h3', 'h4'])

current_zone = None
depots_by_zone = {}

# Regular expression to match MTA bus route patterns:
# e.g., Bx16, Bx12, Bx12 SBS, M15, Q60, SIM33c, B44, B44-SBS, BxM4, BM3, QM5, N6
route_regex = re.compile(
    r'\b(?:BxM|BM|QM|SIM|Bx|B|M|Q|S|N)\d+[a-zA-Z]?(?:\s+SBS)?\b',
    re.IGNORECASE
)

def clean_depot_name(text):
    text = re.sub(r'\[edit\]', '', text)
    text = re.sub(r'\s*\([^)]*\)', '', text)  # remove parentheses notes like (MTA Bus; CNG)
    return text.strip()

print("Scraping depots...")

for h in headings:
    tag_name = h.name
    text_content = h.get_text().strip()
    
    # 1. Update the active zone if we hit a division heading (h2)
    if tag_name == 'h2':
        clean_div = re.sub(r'\[edit\]', '', text_content).strip()
        if clean_div in DIVISIONS:
            current_zone = DIVISIONS[clean_div]
            print(f"\nEntering zone: {current_zone} ({clean_div})")
        else:
            # If we hit notes, references, former depots, etc., reset the zone
            if clean_div not in ["Contents", "History", "Central Maintenance Depots"]:
                current_zone = None
                
    # 2. Extract depot info if we hit a depot heading (h3) while inside a zone
    elif tag_name == 'h3' and current_zone is not None:
        depot_name = clean_depot_name(text_content)
        print(f" - Found Depot: {depot_name}")
        
        # Resolve the heading container to correctly crawl siblings.
        # If wrapped in a div.mw-heading3, crawl siblings of that div. Otherwise crawl siblings of h3 itself.
        heading_container = h
        if h.parent and h.parent.name == 'div' and any(c in ''.join(h.parent.get('class', [])) for c in ['mw-heading', 'mw-heading3']):
            heading_container = h.parent
            
        # Locate all sibling elements belonging to this depot section
        # We grab siblings until we hit the next h2 or h3 heading
        siblings = []
        curr_sibling = heading_container.find_next_sibling()
        while curr_sibling:
            is_next_heading = curr_sibling.name in ['h2', 'h3'] or (
                curr_sibling.name == 'div' and any(hc in ''.join(curr_sibling.get('class', [])) for hc in ['mw-heading2', 'mw-heading3'])
            )
            if is_next_heading:
                break
            siblings.append(curr_sibling)
            curr_sibling = curr_sibling.find_next_sibling()
            
        # 3. Extract coordinates from siblings (look for 'geo' class in inner spans)
        latitude = None
        longitude = None
        for sib in siblings:
            geo_tag = sib.find(class_='geo')
            if geo_tag:
                geo_text = geo_tag.get_text().strip()
                try:
                    lat_str, lon_str = geo_text.split('; ')
                    latitude = float(lat_str)
                    longitude = float(lon_str)
                    break
                except Exception as ex:
                    print(f"   Warning: Failed to parse coordinates from '{geo_text}': {ex}")
                    
        # 4. Extract routes from siblings
        # We look for a 'Routes' subheading (h4 or div.mw-heading4) or scan list elements directly
        routes_list = []
        routes_section_found = False
        
        for sib in siblings:
            # Check if this sibling is the 'Routes' subheading
            is_routes_header = (sib.name == 'h4' and 'Routes' in sib.get_text()) or (
                sib.name == 'div' and 'mw-heading4' in ''.join(sib.get('class', [])) and 'Routes' in sib.get_text()
            )
            if is_routes_header:
                routes_section_found = True
                continue
                
            # If we are inside the routes section or as a fallback, scan lists (ul/ol)
            if sib.name in ['ul', 'ol']:
                list_text = sib.get_text()
                found_routes = route_regex.findall(list_text)
                if found_routes:
                    # Clean up matching casing and remove duplicates
                    cleaned_routes = []
                    for r in found_routes:
                        r_clean = r.upper().replace('-SBS', ' SBS').strip()
                        if r_clean not in cleaned_routes:
                            cleaned_routes.append(r_clean)
                    
                    routes_list.extend(cleaned_routes)
                    
                # If we were explicitly looking for the routes section, stop searching lists after finding them
                if routes_section_found and found_routes:
                    break
                    
        # Clean duplicates in routes list (preserving order)
        final_routes = []
        for r in routes_list:
            if r not in final_routes:
                final_routes.append(r)
                
        # Append depot data
        depot_entry = {
            "zone": current_zone,
            "depot_name": depot_name,
            "latitude": latitude,
            "longitude": longitude,
            "routes": final_routes
        }
        depots_data.append(depot_entry)
        
        if current_zone not in depots_by_zone:
            depots_by_zone[current_zone] = []
        depots_by_zone[current_zone].append(depot_entry)

# Write results to CSV
csv_file = "mta_bus_depots.csv"
with open(csv_file, "w", newline="", encoding="utf-8") as f:
    writer = csv.writer(f)
    writer.writerow(["zone", "depot_name", "latitude", "longitude", "routes"])
    for entry in depots_data:
        routes_str = ", ".join(entry["routes"])
        writer.writerow([entry["zone"], entry["depot_name"], entry["latitude"], entry["longitude"], routes_str])

# Write results to JSON
json_file = "mta_bus_depots.json"
with open(json_file, "w", encoding="utf-8") as f:
    json.dump(depots_data, f, indent=4, ensure_ascii=False)

print(f"\nScraping finished!")
print(f"Total depots scraped: {len(depots_data)}")
print(f"Data saved to:")
print(f" - CSV file: {csv_file}")
print(f" - JSON file: {json_file}")

# Print summary table by zone
print("\nSummary by Zone:")
for zone, items in depots_by_zone.items():
    print(f"  * {zone}: {len(items)} depots")
    for d in items:
        coord_str = f"({d['latitude']}, {d['longitude']})" if d['latitude'] else "(No Coord)"
        print(f"    - {d['depot_name']} {coord_str} -> {len(d['routes'])} routes: {', '.join(d['routes'][:5])}...")
