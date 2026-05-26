"""
OSM POI Extractor — Extrai pontos de interesse de uma área retangular via Overpass API
Uso: python osm_poi_extractor.py

Saída:
  - pois.csv      → nome, tipo, lat, lon
  - pois.geojson  → GeoJSON para visualizar no QGIS, geojson.io, etc.
"""

import json
import csv
import math
import urllib.request
import urllib.parse
from pathlib import Path

# ─────────────────────────────────────────────────────────────────
# CONFIGURE AQUI: Bounding Box da sua área de interesse
# Obtenha as coordenadas em https://boundingbox.klokantech.com/
# ou selecione a área no mapa em https://overpass-turbo.eu/
# Formato: (lat_sul, lon_oeste, lat_norte, lon_leste)
# ─────────────────────────────────────────────────────────────────

-9.55276, -35.78408

-9.55623, -35.76661

BBOX = (
    -9.55623,  # lat sul
    -35.78408,  # lon oeste
    -9.55276,  # lat norte
    -35.76661,  # lon leste
    # Exemplo: campus UFAL Maceió
)

OUTPUT_CSV = "pois.csv"
OUTPUT_GEOJSON = "pois.geojson"

# ─────────────────────────────────────────────────────────────────
# Categorias de POI a buscar (tag OSM → rótulo amigável)
# Adicione ou remova conforme necessário
# ─────────────────────────────────────────────────────────────────

FILTERS = [
    # Edificações
    ("building", "*"),
    # Amenidades (bancos, restaurantes, bibliotecas, etc.)
    ("amenity", "*"),
    # Pontos de ônibus / transporte
    ("highway", "bus_stop"),
    ("public_transport", "stop_position"),
    ("public_transport", "platform"),
    # Estacionamentos
    ("amenity", "parking"),
    ("amenity", "parking_space"),
    # Comércio
    ("shop", "*"),
    # Turismo / pontos de interesse
    ("tourism", "*"),
    # Praças / espaços verdes
    ("leisure", "*"),
    # Escritórios
    ("office", "*"),
]


def build_overpass_query(bbox, filters):
    """Monta a query Overpass QL para nodes, ways e relations."""
    s, w, n, e = bbox
    bb = f"{s},{w},{n},{e}"

    parts = []
    for key, val in filters:
        tag = f'["{key}"]' if val == "*" else f'["{key}"="{val}"]'
        parts.append(f"node{tag}({bb});")
        parts.append(f"way{tag}({bb});")
        parts.append(f"relation{tag}({bb});")

    union = "\n  ".join(parts)
    query = f"""
[out:json][timeout:60];
(
  {union}
);
out center tags;
"""
    return query.strip()


def query_overpass(query, endpoint="https://overpass-api.de/api/interpreter"):
    """Executa a query na Overpass API e retorna o JSON."""
    data = urllib.parse.urlencode({"data": query}).encode()
    req = urllib.request.Request(endpoint, data=data, method="POST")
    req.add_header("User-Agent", "OSM-POI-Extractor/1.0")

    print("⏳ Consultando Overpass API...")
    with urllib.request.urlopen(req, timeout=90) as resp:
        raw = resp.read().decode("utf-8")

    return json.loads(raw)


def centroid_of_way(nodes_coords):
    """Calcula o centroide simples de uma lista de (lat, lon)."""
    if not nodes_coords:
        return None, None
    lats = [c[0] for c in nodes_coords]
    lons = [c[1] for c in nodes_coords]
    return sum(lats) / len(lats), sum(lons) / len(lons)


def extract_pois(osm_json):
    """Extrai lista de dicts {name, type, lat, lon, tags} dos elementos OSM."""
    pois = []

    for el in osm_json.get("elements", []):
        tags = el.get("tags", {})
        etype = el["type"]  # node | way | relation

        # Coordenada central
        if etype == "node":
            lat, lon = el.get("lat"), el.get("lon")
        elif etype in ("way", "relation"):
            # A query "out center" já devolve o centro calculado pelo OSM
            center = el.get("center", {})
            lat = center.get("lat")
            lon = center.get("lon")
        else:
            lat = lon = None

        if lat is None or lon is None:
            continue

        # Nome e tipo principal
        name = (
            tags.get("name")
            or tags.get("name:pt")
            or tags.get("short_name")
            or tags.get("official_name")
            or tags.get("brand")
            or ""
        )

        # Detecta o tipo principal do POI
        poi_type = (
            tags.get("amenity")
            or tags.get("building")
            or tags.get("shop")
            or tags.get("tourism")
            or tags.get("leisure")
            or tags.get("office")
            or tags.get("highway")
            or tags.get("public_transport")
            or "unknown"
        )
        if poi_type == "yes":
            poi_type = "building"

        pois.append(
            {
                "osm_id": f"{etype}/{el['id']}",
                "name": name,
                "type": poi_type,
                "lat": round(lat, 7),
                "lon": round(lon, 7),
                "tags": tags,
            }
        )

    return pois


def save_csv(pois, path):
    fieldnames = ["osm_id", "name", "type", "lat", "lon"]
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        for p in pois:
            w.writerow({k: p[k] for k in fieldnames})
    print(f"✅ CSV salvo: {path}  ({len(pois)} POIs)")


def save_geojson(pois, path):
    features = []
    for p in pois:
        feat = {
            "type": "Feature",
            "geometry": {
                "type": "Point",
                "coordinates": [p["lon"], p["lat"]],
            },
            "properties": {
                "osm_id": p["osm_id"],
                "name": p["name"],
                "type": p["type"],
                **p["tags"],
            },
        }
        features.append(feat)

    geojson = {"type": "FeatureCollection", "features": features}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(geojson, f, ensure_ascii=False, indent=2)
    print(f"✅ GeoJSON salvo: {path}")


def summarize(pois):
    from collections import Counter

    counts = Counter(p["type"] for p in pois)
    print("\n📊 Resumo por tipo:")
    for tipo, n in counts.most_common():
        print(f"   {tipo:<30} {n:>4}")


def main():
    print(f"📍 Bounding box: {BBOX}")
    query = build_overpass_query(BBOX, FILTERS)

    # Descomente para inspecionar a query antes de enviar:
    # print(query); return

    result = query_overpass(query)
    pois = extract_pois(result)

    print(f"🔎 {len(pois)} elementos encontrados\n")

    save_csv(pois, OUTPUT_CSV)
    save_geojson(pois, OUTPUT_GEOJSON)
    summarize(pois)

    print("\n💡 Dicas:")
    print("  • Abra pois.geojson em https://geojson.io para visualizar")
    print("  • No QGIS: Camada → Adicionar Camada → Adicionar Camada Vetorial")
    print("  • Edite BBOX no topo do script para outra área")


if __name__ == "__main__":
    main()
