#!/usr/bin/env python3
"""Сканирует .osm.pbf и выводит все границы admin_level=4 (субъекты РФ) как JSON.

Используется для получения точного списка --name для prepare_region.py —
имя должно побайтово совпадать с тегом name в OSM.

Пример:
  python3 scripts/coverage/list_admin_regions.py --pbf russia-latest.osm.pbf --out regions.json
"""
import argparse
import json


def main() -> None:
    import osmium

    ap = argparse.ArgumentParser()
    ap.add_argument("--pbf", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--admin-level", default="4")
    a = ap.parse_args()

    results = []
    fp = (
        osmium.FileProcessor(a.pbf)
        .with_areas(osmium.filter.KeyFilter("boundary"))
        .with_filter(osmium.filter.EntityFilter(osmium.osm.AREA))
    )
    for obj in fp:
        t = obj.tags
        if t.get("boundary") != "administrative":
            continue
        if t.get("admin_level") != a.admin_level:
            continue
        if obj.from_way():
            continue
        name = t.get("name")
        if not name:
            continue
        min_lon = min_lat = 1e9
        max_lon = max_lat = -1e9
        n_nodes = 0
        for outer in obj.outer_rings():
            for n in outer:
                min_lon = min(min_lon, n.lon)
                max_lon = max(max_lon, n.lon)
                min_lat = min(min_lat, n.lat)
                max_lat = max(max_lat, n.lat)
                n_nodes += 1
        if n_nodes == 0:
            continue
        results.append(
            {
                "name": name,
                "name_en": t.get("name:en"),
                "iso3166_2": t.get("ISO3166-2"),
                "wikidata": t.get("wikidata"),
                "osm_id": obj.orig_id(),
                "bbox": [round(min_lon, 5), round(min_lat, 5), round(max_lon, 5), round(max_lat, 5)],
            }
        )

    results.sort(key=lambda r: r["name"])
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=1)
    print(f"Найдено границ admin_level={a.admin_level}: {len(results)} → {a.out}")


if __name__ == "__main__":
    main()
