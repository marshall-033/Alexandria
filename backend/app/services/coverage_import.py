"""Импорт пакета региона (scripts/coverage/prepare_region.py) в «Покрытие клиентов».

Большой регион (край целиком) удобнее импортировать на сервере, минуя загрузку через браузер:
  docker compose exec backend python -m app.services.coverage_import /uploads/coverage/incoming/stavropol
"""
import json
import os
import re
import shutil
import sys
import uuid
from pathlib import Path
from typing import IO, Iterator

from sqlalchemy import insert
from psycopg2.extras import execute_values
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.coverage import CoverageCity, CoverageHouse, CoverageRegion

BATCH = 5000

_TRANSLIT = dict(
    zip(
        "абвгдеёжзийклмнопрстуфхцчшщыэюя",
        "a b v g d e e zh z i y k l m n o p r s t u f kh ts ch sh shch y e yu ya".split(),
    ),
    ъ="",
    ь="",
)


def slugify(name: str) -> str:
    s = "".join(_TRANSLIT.get(ch, ch) for ch in name.lower())
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s or "region"


_COMMERCIAL = {
    "commercial", "retail", "office", "industrial", "warehouse", "supermarket", "kiosk", "hotel",
    "service", "garages", "garage", "manufacture", "public", "civic", "hospital", "school",
    "kindergarten", "university", "college", "train_station", "church", "mosque", "sports_hall",
}
_PRIVATE = {"house", "detached", "semidetached_house", "bungalow", "farm", "cabin", "terrace", "hut"}


def building_kind(building: str | None) -> str | None:
    """Тип здания по тегу OSM building."""
    if not building:
        return None
    if building in _PRIVATE:
        return "private"
    if building in ("apartments", "residential", "dormitory"):
        return "apartment"
    if building in _COMMERCIAL:
        return "commercial"
    return None


def migrate_coverage(engine) -> None:
    """Колонки, добавленные после первой версии раздела."""
    from sqlalchemy import text

    stmts = [
        "ALTER TABLE coverage_houses ADD COLUMN IF NOT EXISTS name VARCHAR(255)",
        "ALTER TABLE coverage_houses ADD COLUMN IF NOT EXISTS kind VARCHAR(20)",
        "ALTER TABLE coverage_houses ADD COLUMN IF NOT EXISTS work_date DATE",
        "ALTER TABLE coverage_houses ADD COLUMN IF NOT EXISTS project_id INTEGER REFERENCES projects(id) ON DELETE SET NULL",
        "CREATE INDEX IF NOT EXISTS ix_coverage_houses_kind ON coverage_houses (kind)",
        "UPDATE coverage_houses SET kind = 'private' WHERE kind IS NULL AND building IN ("
        + ",".join(f"'{b}'" for b in sorted(_PRIVATE)) + ")",
        "UPDATE coverage_houses SET kind = 'apartment' WHERE kind IS NULL AND building IN ('apartments','residential','dormitory')",
        "UPDATE coverage_houses SET kind = 'commercial' WHERE kind IS NULL AND building IN ("
        + ",".join(f"'{b}'" for b in sorted(_COMMERCIAL)) + ")",
        "ALTER TABLE coverage_regions ADD COLUMN IF NOT EXISTS catalog_region_id INTEGER",
        "ALTER TABLE coverage_regions ADD COLUMN IF NOT EXISTS catalog_package_version INTEGER",
    ]
    with engine.begin() as conn:
        for s in stmts:
            conn.execute(text(s))


def make_address(street: str | None, housenumber: str | None) -> str:
    return ", ".join(p for p in (street, housenumber) if p) or "Без адреса"


def _int_or_none(v) -> int | None:
    try:
        return int(str(v).strip().split(";")[0]) if v not in (None, "") else None
    except ValueError:
        return None


MAX_VERTICES = 5000


def parse_geometry(text: str | None) -> dict | None:
    """Контур дома: GeoJSON Polygon/MultiPolygon; ранние записи — голые координаты полигона."""
    if not text:
        return None
    data = json.loads(text)
    if isinstance(data, dict):
        return data
    return {"type": "Polygon", "coordinates": data}


def clean_geometry(geom: dict) -> tuple[str, float, float]:
    """Проверяет нарисованный контур и возвращает (json, lat, lng центра)."""
    kind = geom.get("type")
    coords = geom.get("coordinates")
    if kind == "Polygon":
        polygons = [coords]
    elif kind == "MultiPolygon":
        polygons = coords
    else:
        raise ValueError("Контур должен быть многоугольником")
    if not isinstance(polygons, list) or not polygons:
        raise ValueError("Пустой контур")
    clean: list = []
    total = 0
    outer_pts: list[tuple[float, float]] = []
    for poly in polygons:
        rings = []
        for ri, ring in enumerate(poly or []):
            pts = [(round(float(x), 7), round(float(y), 7)) for x, y in ring]
            if pts and pts[0] != pts[-1]:
                pts.append(pts[0])
            if len(pts) < 4:
                raise ValueError("В каждой части контура нужно минимум 3 точки")
            if not all(-180 <= x <= 180 and -90 <= y <= 90 for x, y in pts):
                raise ValueError("Координаты вне карты")
            total += len(pts)
            if ri == 0:
                outer_pts.extend(pts[:-1])
            rings.append([list(p) for p in pts])
        if rings:
            clean.append(rings)
    if not clean:
        raise ValueError("Пустой контур")
    if total > MAX_VERTICES:
        raise ValueError("Слишком много точек в контуре")
    lng = sum(p[0] for p in outer_pts) / len(outer_pts)
    lat = sum(p[1] for p in outer_pts) / len(outer_pts)
    out = {"type": "Polygon", "coordinates": clean[0]} if len(clean) == 1 else {"type": "MultiPolygon", "coordinates": clean}
    return json.dumps(out, separators=(",", ":")), lat, lng


def coverage_root() -> Path:
    root = Path(settings.upload_dir) / "coverage"
    root.mkdir(parents=True, exist_ok=True)
    return root


def read_pmtiles_header(path: str) -> dict:
    from pmtiles.reader import MmapSource, Reader

    with open(path, "rb") as f:
        return Reader(MmapSource(f)).header()


def iter_features(fh: IO[str]) -> Iterator[dict]:
    """NDJSON (по Feature на строку, читается потоком) или GeoJSON FeatureCollection."""
    first = fh.readline()
    try:
        obj = json.loads(first)
    except ValueError:
        obj = None
    if isinstance(obj, dict) and obj.get("type") == "Feature":
        yield obj
        for line in fh:
            line = line.strip()
            if line:
                yield json.loads(line)
        return
    yield from json.loads(first + fh.read()).get("features", [])


def _house_row(region_id: int, feat: dict) -> dict | None:
    p = feat.get("properties") or {}
    if p.get("lat") is None or p.get("lng") is None:
        return None
    geom = feat.get("geometry")
    return {
        "region_id": region_id,
        "osm_id": p.get("osm_id"),
        "locality": p.get("city"),
        "street": p.get("street"),
        "housenumber": p.get("housenumber"),
        "address": make_address(p.get("street"), p.get("housenumber")),
        "lat": float(p["lat"]),
        "lng": float(p["lng"]),
        "geometry": json.dumps(geom, separators=(",", ":"))
        if geom and geom.get("type") in ("Polygon", "MultiPolygon")
        else None,
        "building": p.get("building"),
        "kind": building_kind(p.get("building")),
        "floors": _int_or_none(p.get("levels")),
        "flats": _int_or_none(p.get("flats")),
        "status": "none",
    }


def create_region(
    db: Session,
    *,
    name: str,
    tiles_src: str,
    move_tiles: bool,
    meta: dict,
    cities: list[dict],
    features: Iterator[dict] | None,
    catalog_region_id: int | None = None,
    catalog_package_version: int | None = None,
) -> CoverageRegion:
    """Создаёт регион: кладёт карту в uploads/coverage, города и дома — в БД."""
    try:
        header = read_pmtiles_header(tiles_src)
    except Exception as e:
        raise ValueError("Файл карты не похож на .pmtiles") from e

    region_dir = coverage_root() / f"region-{uuid.uuid4().hex[:12]}"
    region_dir.mkdir(parents=True)
    tiles_path = region_dir / "tiles.pmtiles"
    (shutil.move if move_tiles else shutil.copyfile)(tiles_src, tiles_path)

    slug_base = slugify(name)
    slug, n = slug_base, 2
    while db.query(CoverageRegion).filter(CoverageRegion.slug == slug).first():
        slug, n = f"{slug_base}-{n}", n + 1

    w, s, e, nn = meta.get("bbox") or [
        header["min_lon_e7"] / 1e7,
        header["min_lat_e7"] / 1e7,
        header["max_lon_e7"] / 1e7,
        header["max_lat_e7"] / 1e7,
    ]
    center = meta.get("center") or [(w + e) / 2, (s + nn) / 2]
    region = CoverageRegion(
        name=name,
        slug=slug,
        min_lng=w,
        min_lat=s,
        max_lng=e,
        max_lat=nn,
        center_lng=center[0],
        center_lat=center[1],
        zoom=int(meta.get("zoom") or 8),
        max_zoom=int(header.get("max_zoom") or 15),
        tiles_file=str(tiles_path),
        catalog_region_id=catalog_region_id,
        catalog_package_version=catalog_package_version,
    )
    db.add(region)
    db.flush()

    for i, c in enumerate(cities):
        db.add(
            CoverageCity(
                region_id=region.id,
                name=c["name"],
                place=c.get("place"),
                population=int(c.get("population") or 0),
                lat=float(c["lat"]),
                lng=float(c["lng"]),
                zoom=int(c.get("zoom") or 13),
                sort_order=i,
            )
        )

    if features is not None:
        batch: list[dict] = []
        for feat in features:
            row = _house_row(region.id, feat)
            if row:
                batch.append(row)
            if len(batch) >= BATCH:
                db.execute(insert(CoverageHouse), batch)
                batch = []
        if batch:
            db.execute(insert(CoverageHouse), batch)
    db.commit()
    db.refresh(region)
    return region


_HOUSE_CASTS = {"lat": "float8", "lng": "float8", "floors": "int", "flats": "int"}


def _bulk_update_houses(db: Session, rows: list[dict], fields: tuple[str, ...]) -> None:
    """Один UPDATE … FROM (VALUES …) на пачку: psycopg2.executemany шлёт строки по одной."""
    cols = ("id",) + fields
    template = "(" + ", ".join(
        "%s::int" if c == "id" else f"%s::{_HOUSE_CASTS.get(c, 'text')}" for c in cols
    ) + ")"
    sets = ", ".join(f"{c} = v.{c}" for c in fields)
    sql = (
        f"UPDATE coverage_houses AS h SET {sets}, updated_at = now() "
        f"FROM (VALUES %s) AS v({', '.join(cols)}) WHERE h.id = v.id"
    )
    cur = db.connection().connection.cursor()
    try:
        execute_values(cur, sql, [tuple(r[c] for c in cols) for r in rows], template=template, page_size=len(rows))
    finally:
        cur.close()


def update_region_from_dir(db: Session, region: CoverageRegion, folder: str, *, package_version: int | None) -> CoverageRegion:
    """Обновляет регион свежим пакетом из каталога: карта и справочники заменяются,
    но статус/контакты/документы/сметы по уже заведённым домам не теряются —
    строки обновляются по osm_id, а не пересоздаются.
    """
    d = Path(folder)
    meta = json.loads((d / "region.json").read_text("utf-8")) if (d / "region.json").exists() else {}
    cities = json.loads((d / "cities.json").read_text("utf-8")) if (d / "cities.json").exists() else []
    houses_path = d / "houses.ndjson" if (d / "houses.ndjson").exists() else d / "houses.geojson"

    new_tiles = d / "tiles.pmtiles"
    if new_tiles.exists():
        try:
            header = read_pmtiles_header(str(new_tiles))
        except Exception as e:
            raise ValueError("Файл карты не похож на .pmtiles") from e
        old_tiles = Path(region.tiles_file)
        shutil.move(str(new_tiles), str(old_tiles))
    else:
        header = {}

    w, s, e, nn = meta.get("bbox") or [region.min_lng, region.min_lat, region.max_lng, region.max_lat]
    center = meta.get("center") or [(w + e) / 2, (s + nn) / 2]
    region.min_lng, region.min_lat, region.max_lng, region.max_lat = w, s, e, nn
    region.center_lng, region.center_lat = center[0], center[1]
    region.zoom = int(meta.get("zoom") or region.zoom)
    if header.get("max_zoom") is not None:
        region.max_zoom = int(header["max_zoom"])
    if meta.get("name"):
        region.name = meta["name"]
    region.catalog_package_version = package_version

    db.query(CoverageCity).filter(CoverageCity.region_id == region.id).delete()
    for i, c in enumerate(cities):
        db.add(
            CoverageCity(
                region_id=region.id,
                name=c["name"],
                place=c.get("place"),
                population=int(c.get("population") or 0),
                lat=float(c["lat"]),
                lng=float(c["lng"]),
                zoom=int(c.get("zoom") or 13),
                sort_order=i,
            )
        )

    if houses_path.exists():
        existing_ids = {
            osm_id: house_id
            for house_id, osm_id in db.query(CoverageHouse.id, CoverageHouse.osm_id)
            .filter(CoverageHouse.region_id == region.id)
            .all()
            if osm_id
        }
        # Пакетами по BATCH: построчные UPDATE на ~300 тыс. домов шли десятки минут.
        # Поля работы (status/contact/notes/work_date/project_id) не трогаем —
        # только геометрия/адрес из свежего OSM-экстракта.
        upd_fields = (
            "locality", "street", "housenumber", "address", "lat", "lng",
            "geometry", "building", "kind", "floors", "flats",
        )
        to_update: list[dict] = []
        to_insert: list[dict] = []

        def flush() -> None:
            if to_update:
                _bulk_update_houses(db, to_update, upd_fields)
                to_update.clear()
            if to_insert:
                db.execute(insert(CoverageHouse), to_insert)
                to_insert.clear()

        with houses_path.open("r", encoding="utf-8") as fh:
            for feat in iter_features(fh):
                row = _house_row(region.id, feat)
                if not row:
                    continue
                existing_id = existing_ids.get(row["osm_id"])
                if existing_id is not None:
                    to_update.append({"id": existing_id, **{k: row[k] for k in upd_fields}})
                else:
                    to_insert.append(row)
                if len(to_update) + len(to_insert) >= BATCH:
                    flush()
        flush()
    db.commit()
    db.refresh(region)
    return region


def import_dir(
    db: Session,
    folder: str,
    name: str | None = None,
    move_tiles: bool = False,
    *,
    catalog_region_id: int | None = None,
    catalog_package_version: int | None = None,
) -> CoverageRegion:
    d = Path(folder)
    meta = json.loads((d / "region.json").read_text("utf-8")) if (d / "region.json").exists() else {}
    cities = json.loads((d / "cities.json").read_text("utf-8")) if (d / "cities.json").exists() else []
    houses = d / "houses.ndjson" if (d / "houses.ndjson").exists() else d / "houses.geojson"
    if houses.exists():
        with houses.open("r", encoding="utf-8") as fh:
            return create_region(
                db,
                name=name or meta.get("name") or d.name,
                tiles_src=str(d / "tiles.pmtiles"),
                move_tiles=move_tiles,
                meta=meta,
                cities=cities,
                features=iter_features(fh),
                catalog_region_id=catalog_region_id,
                catalog_package_version=catalog_package_version,
            )
    return create_region(
        db,
        name=name or meta.get("name") or d.name,
        tiles_src=str(d / "tiles.pmtiles"),
        move_tiles=move_tiles,
        meta=meta,
        cities=cities,
        features=None,
        catalog_region_id=catalog_region_id,
        catalog_package_version=catalog_package_version,
    )


def main(argv: list[str]) -> None:
    import argparse

    from app.core.database import Base, SessionLocal, engine
    from app.models import models  # noqa: F401 — users и прочие таблицы для внешних ключей

    ap = argparse.ArgumentParser(description="Импорт пакета региона в «Покрытие клиентов»")
    ap.add_argument("folder")
    ap.add_argument("--name")
    ap.add_argument("--move", action="store_true", help="перенести карту, а не копировать")
    a = ap.parse_args(argv)
    Base.metadata.create_all(bind=engine)
    migrate_coverage(engine)
    db = SessionLocal()
    try:
        r = import_dir(db, a.folder, a.name, a.move)
        houses = db.query(CoverageHouse).filter(CoverageHouse.region_id == r.id).count()
        print(f"Готово: «{r.name}» (id {r.id}), городов {len(r.cities)}, домов {houses}")
    finally:
        db.close()


if __name__ == "__main__":
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    main(sys.argv[1:])
