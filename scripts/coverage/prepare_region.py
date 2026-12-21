#!/usr/bin/env python3
"""Готовит пакет региона для раздела «Покрытие клиентов».

Одна офлайн-карта на регион (например, Ставропольский край), города — точки на ней.

Результат (папка --out):
  boundary.geojson — граница региона
  tiles.pmtiles    — офлайн-карта региона (векторные тайлы OpenStreetMap / Protomaps)
  houses.ndjson    — дома с адресами (по одному GeoJSON Feature на строку)
  cities.json      — города и посёлки (центр, масштаб)
  region.json      — название, центр, границы

Импорт на сервере (папка лежит в томе uploads):
  docker compose exec backend python -m app.services.coverage_import /uploads/coverage/incoming/<папка>

Пример:
  python3 scripts/coverage/prepare_region.py --name "Ставропольский край" \
    --pbf north-caucasus-fed-district-latest.osm.pbf \
    --pmtiles-source https://build.protomaps.com/20261018.pmtiles --out ./stavropol

Нужно: pip install osmium shapely; CLI pmtiles (brew install pmtiles).
PBF региона: https://download.geofabrik.de/russia.html
Данные © участники OpenStreetMap, лицензия ODbL.
"""
import argparse
import json
import subprocess
from pathlib import Path

PLACE_ZOOM = {"city": 14, "town": 15}


def find_boundary(pbf: str, name: str):
    import osmium
    from shapely.geometry import MultiPolygon, Polygon
    from shapely.ops import unary_union

    fp = (
        osmium.FileProcessor(pbf)
        .with_areas(osmium.filter.KeyFilter("boundary"))
        .with_filter(osmium.filter.EntityFilter(osmium.osm.AREA))
    )
    for obj in fp:
        t = obj.tags
        if t.get("boundary") == "administrative" and t.get("name") == name and not obj.from_way():
            polys = []
            for outer in obj.outer_rings():
                shell = [(n.lon, n.lat) for n in outer]
                holes = [[(n.lon, n.lat) for n in inner] for inner in obj.inner_rings(outer)]
                polys.append(Polygon(shell, holes))
            return unary_union(MultiPolygon(polys)) if len(polys) > 1 else polys[0]
    raise SystemExit(f"Граница «{name}» не найдена в {pbf}")


def _population(t) -> int:
    raw = (t.get("population") or "").replace(" ", "")
    return int(raw) if raw.isdigit() else 0


def extract(pbf: str, region, houses_path: Path) -> tuple[int, list[dict]]:
    import osmium
    from shapely.geometry import Point
    from shapely.prepared import prep

    inside = prep(region)
    cities: list[dict] = []
    count = 0
    with houses_path.open("w", encoding="utf-8") as out:
        fp = osmium.FileProcessor(pbf).with_areas(osmium.filter.KeyFilter("building"))
        for obj in fp:
            if obj.is_node():
                t = obj.tags
                place = t.get("place")
                if place in PLACE_ZOOM and t.get("name") and obj.location.valid():
                    lon, lat = obj.location.lon, obj.location.lat
                    if inside.contains(Point(lon, lat)):
                        cities.append(
                            {
                                "name": t.get("name"),
                                "place": place,
                                "population": _population(t),
                                "lat": round(lat, 6),
                                "lng": round(lon, 6),
                                "zoom": PLACE_ZOOM[place],
                            }
                        )
                continue
            if not obj.is_area():
                continue
            t = obj.tags
            hn = t.get("addr:housenumber")
            if not hn or not t.get("building"):
                continue
            ring = None
            for outer in obj.outer_rings():
                ring = [[round(n.lon, 7), round(n.lat, 7)] for n in outer]
                break  # для карточки хватает внешнего контура
            if not ring or len(ring) < 4:
                continue
            lon = sum(p[0] for p in ring[:-1]) / (len(ring) - 1)
            lat = sum(p[1] for p in ring[:-1]) / (len(ring) - 1)
            if not inside.contains(Point(lon, lat)):
                continue
            feat = {
                "type": "Feature",
                "geometry": {"type": "Polygon", "coordinates": [ring]},
                "properties": {
                    "osm_id": f"{'way' if obj.from_way() else 'relation'}/{obj.orig_id()}",
                    "street": t.get("addr:street") or t.get("addr:place"),
                    "housenumber": hn,
                    "city": t.get("addr:city"),
                    "building": t.get("building"),
                    "levels": t.get("building:levels"),
                    "flats": t.get("building:flats") or t.get("addr:flats"),
                    "lat": round(lat, 7),
                    "lng": round(lon, 7),
                },
            }
            out.write(json.dumps(feat, ensure_ascii=False, separators=(",", ":")) + "\n")
            count += 1
    cities.sort(key=lambda c: (c["place"] != "city", -c["population"], c["name"]))
    return count, cities


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", required=True, help="название административной границы в OSM")
    ap.add_argument("--pbf", required=True)
    ap.add_argument("--pmtiles-source", help="URL или файл планетарной сборки .pmtiles")
    ap.add_argument("--maxzoom", type=int, default=15)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()

    from shapely.geometry import mapping

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    region = find_boundary(a.pbf, a.name)
    (out / "boundary.geojson").write_text(
        json.dumps({"type": "Feature", "properties": {"name": a.name}, "geometry": mapping(region)}),
        encoding="utf-8",
    )
    w, s, e, n = region.bounds

    if a.pmtiles_source:
        subprocess.run(
            [
                "pmtiles", "extract", a.pmtiles_source, str(out / "tiles.pmtiles"),
                f"--region={out / 'boundary.geojson'}", f"--maxzoom={a.maxzoom}",
            ],
            check=True,
        )

    count, cities = extract(a.pbf, region, out / "houses.ndjson")
    (out / "cities.json").write_text(json.dumps(cities, ensure_ascii=False, indent=1), encoding="utf-8")
    c = region.centroid
    (out / "region.json").write_text(
        json.dumps(
            {
                "name": a.name,
                "bbox": [round(w, 5), round(s, 5), round(e, 5), round(n, 5)],
                "center": [round(c.x, 5), round(c.y, 5)],
                "zoom": 8,
                "maxzoom": a.maxzoom,
                "source": "OpenStreetMap / Protomaps",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"{a.name}: домов с адресом {count}, городов/посёлков {len(cities)} → {out}")


if __name__ == "__main__":
    main()
