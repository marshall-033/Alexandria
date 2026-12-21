"""Покрытие клиентов: офлайн-карта региона (PMTiles), города на ней и карточки домов."""
import gzip
import io
import json
import os
import re
import tempfile
import threading
import uuid
from datetime import date, datetime
from typing import Any, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, ConfigDict, field_validator
from sqlalchemy import func, or_
from sqlalchemy.orm import Session, selectinload

from app.core.auth import Perm, CurrentUser, visible_project_ids
from app.core.permissions import has_perm
from app.core.database import get_db
from app.core.filesafe import safe_join
from app.models.coverage import (
    HOUSE_KINDS,
    HOUSE_STATUSES,
    CoverageCity,
    CoverageDocument,
    CoverageEstimateItem,
    CoverageHouse,
    CoverageRegion,
)
from app.models.models import Project
from app.services.coverage_import import (
    clean_geometry,
    coverage_root,
    create_region,
    iter_features,
    make_address,
    parse_geometry,
)

router = APIRouter(prefix="/coverage", tags=["coverage"])

MAX_DOC_BYTES = 50 * 1024 * 1024
MAX_HOUSES_IN_VIEW = 6000


def _docs_path(filename: str):
    base = coverage_root() / "docs"
    base.mkdir(exist_ok=True)
    return safe_join(base, filename)


# ---------- схемы ----------


class CityOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    region_id: int
    name: str
    place: Optional[str] = None
    population: int = 0
    lat: float
    lng: float
    zoom: int


class RegionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    slug: str
    min_lng: float
    min_lat: float
    max_lng: float
    max_lat: float
    center_lng: float
    center_lat: float
    zoom: int
    max_zoom: int
    created_at: datetime
    cities: list[CityOut] = []
    houses_total: int = 0
    status_counts: dict[str, int] = {}


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    title: str
    kind: str
    original_name: Optional[str] = None
    content_type: Optional[str] = None
    size: int
    created_at: datetime
    uploader_name: Optional[str] = None


class EstimateItemIn(BaseModel):
    name: str
    unit: str = "шт"
    quantity: float = 1
    price: float = 0


class EstimateItemOut(EstimateItemIn):
    model_config = ConfigDict(from_attributes=True)
    id: int


class HouseUpdate(BaseModel):
    name: Optional[str] = None
    kind: Optional[str] = None
    street: Optional[str] = None
    housenumber: Optional[str] = None
    address: Optional[str] = None
    status: Optional[str] = None
    floors: Optional[int] = None
    entrances: Optional[int] = None
    flats: Optional[int] = None
    contact_name: Optional[str] = None
    contact_phone: Optional[str] = None
    notes: Optional[str] = None
    work_date: Optional[date] = None
    project_id: Optional[int] = None
    geometry: Optional[dict[str, Any]] = None  # нарисованный контур: Polygon / MultiPolygon


class HouseCreate(HouseUpdate):
    lat: Optional[float] = None
    lng: Optional[float] = None


class HouseShort(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    region_id: int
    address: str
    name: Optional[str] = None
    kind: Optional[str] = None
    locality: Optional[str] = None
    status: str
    lat: float
    lng: float


class HouseOut(HouseShort):
    osm_id: Optional[str] = None
    street: Optional[str] = None
    housenumber: Optional[str] = None
    building: Optional[str] = None
    floors: Optional[int] = None
    entrances: Optional[int] = None
    flats: Optional[int] = None
    contact_name: Optional[str] = None
    contact_phone: Optional[str] = None
    notes: Optional[str] = None
    work_date: Optional[date] = None
    project_id: Optional[int] = None
    project_name: str = ""
    project_discipline: str = ""  # power | network — направление объекта Александрии
    created_at: datetime
    updated_at: datetime
    geometry: Optional[dict[str, Any]] = None
    region_name: str = ""
    city_name: str = ""  # ближайший город из списка региона
    documents: list[DocumentOut] = []
    estimate_items: list[EstimateItemOut] = []
    estimate_total: float = 0

    @field_validator("geometry", mode="before")
    @classmethod
    def _parse_geometry(cls, v):
        return parse_geometry(v) if isinstance(v, str) else v


# ---------- helpers ----------


def _get_region(db: Session, region_id: int) -> CoverageRegion:
    region = db.get(CoverageRegion, region_id)
    if not region:
        raise HTTPException(404, "Регион не найден")
    return region


def _scope(db: Session, user) -> list[int] | None:
    """Объекты Александрии, чьи дома видит пользователь; None — все дома."""
    if has_perm(user, "coverage.view_all"):
        return None
    return visible_project_ids(db, user) or []


def _check_house(db: Session, user, house: CoverageHouse) -> None:
    scope = _scope(db, user)
    if scope is not None and house.project_id not in scope:
        raise HTTPException(403, "Этот дом не относится к вашим объектам")


def _get_house(db: Session, house_id: int) -> CoverageHouse:
    house = (
        db.query(CoverageHouse)
        .options(selectinload(CoverageHouse.documents), selectinload(CoverageHouse.estimate_items))
        .filter(CoverageHouse.id == house_id)
        .first()
    )
    if not house:
        raise HTTPException(404, "Дом не найден")
    return house


def _house_out(house: CoverageHouse) -> HouseOut:
    out = HouseOut.model_validate(house)
    out.region_name = house.region.name if house.region else ""
    if house.region and house.region.cities:
        # ~0,15° ≈ 15 км: дальше — дом не в черте города из списка
        best = min(house.region.cities, key=lambda c: (c.lat - house.lat) ** 2 + ((c.lng - house.lng) * 0.7) ** 2)
        if (best.lat - house.lat) ** 2 + ((best.lng - house.lng) * 0.7) ** 2 < 0.15**2:
            out.city_name = best.name
    if house.project:
        out.project_name = house.project.name
        out.project_discipline = house.project.discipline or "power"
    for d_out, d in zip(out.documents, house.documents):
        if d.uploader:
            d_out.uploader_name = d.uploader.full_name or d.uploader.username
    out.estimate_total = round(sum(i.quantity * i.price for i in house.estimate_items), 2)
    return out


def _region_out(db: Session, region: CoverageRegion, counts: dict[str, int] | None = None) -> RegionOut:
    item = RegionOut.model_validate(region)
    if counts is None:
        rows = (
            db.query(CoverageHouse.status, func.count())
            .filter(CoverageHouse.region_id == region.id)
            .group_by(CoverageHouse.status)
            .all()
        )
        counts = {s: n for s, n in rows}
    item.status_counts = counts
    item.houses_total = sum(counts.values())
    return item


def _feature(hid, address, name, kind, status, lat, lng, geom, discipline=None) -> dict:
    g = parse_geometry(geom) or {"type": "Point", "coordinates": [lng, lat]}
    props = {
        "id": hid, "address": address, "status": status, "name": name or "", "kind": kind or "",
        "discipline": discipline or "",
    }
    return {"type": "Feature", "id": hid, "geometry": g, "properties": props}


def _check_choice(payload: dict) -> None:
    if payload.get("status") is not None and payload["status"] not in HOUSE_STATUSES:
        raise HTTPException(400, "Неизвестный статус")
    if payload.get("kind") and payload["kind"] not in HOUSE_KINDS:
        raise HTTPException(400, "Неизвестный тип здания")


_readers: dict[str, object] = {}
_readers_lock = threading.Lock()


def _tile_reader(path: str):
    from pmtiles.reader import MmapSource, Reader

    with _readers_lock:
        r = _readers.get(path)
        if r is None:
            f = open(path, "rb")  # держим открытым: тайлы читаются через mmap
            r = Reader(MmapSource(f))
            _readers[path] = r
        return r


def _gzip_json(payload) -> Response:
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()
    return Response(
        gzip.compress(raw, 5),
        media_type="application/json",
        headers={"Content-Encoding": "gzip", "Cache-Control": "no-cache"},
    )


def _remove_files(paths: list) -> None:
    for p in paths:
        try:
            os.remove(p)
        except (OSError, ValueError):
            pass


# ---------- регионы и города ----------


@router.get("/regions", response_model=list[RegionOut])
def list_regions(user: CurrentUser, db: Session = Depends(get_db)):
    regions = (
        db.query(CoverageRegion).options(selectinload(CoverageRegion.cities)).order_by(CoverageRegion.name).all()
    )
    rows = (
        db.query(CoverageHouse.region_id, CoverageHouse.status, func.count())
        .group_by(CoverageHouse.region_id, CoverageHouse.status)
        .all()
    )
    counts: dict[int, dict[str, int]] = {}
    for region_id, status, n in rows:
        counts.setdefault(region_id, {})[status] = n
    return [_region_out(db, r, counts.get(r.id, {})) for r in regions]


@router.get("/regions/{region_id}", response_model=RegionOut)
def get_region(region_id: int, user: CurrentUser, db: Session = Depends(get_db)):
    return _region_out(db, _get_region(db, region_id))


@router.post("/regions", response_model=RegionOut, status_code=201)
async def upload_region(
    _: Perm("coverage.regions"),
    name: str = Form(...),
    tiles: UploadFile = File(...),
    houses: Optional[UploadFile] = File(None),
    cities: Optional[UploadFile] = File(None),
    region_json: Optional[UploadFile] = File(None),
    db: Session = Depends(get_db),
):
    """Пакет региона из scripts/coverage/prepare_region.py через браузер (для небольших регионов).

    Край целиком лучше импортировать на сервере: python -m app.services.coverage_import <папка>.
    """
    fd, tmp = tempfile.mkstemp(suffix=".pmtiles", dir=coverage_root())
    try:
        with os.fdopen(fd, "wb") as f:
            while chunk := await tiles.read(1024 * 1024):
                f.write(chunk)
        try:
            meta = json.loads((await region_json.read()).decode("utf-8")) if region_json else {}
            city_list = json.loads((await cities.read()).decode("utf-8")) if cities else []
        except ValueError:
            raise HTTPException(400, "region.json или cities.json не читается") from None
        features = None
        if houses is not None:
            features = iter_features(io.TextIOWrapper(houses.file, encoding="utf-8"))
        try:
            region = create_region(
                db,
                name=name.strip() or meta.get("name") or "Регион",
                tiles_src=tmp,
                move_tiles=True,
                meta=meta,
                cities=city_list,
                features=features,
            )
        except ValueError as e:
            db.rollback()
            raise HTTPException(400, str(e)) from None
    finally:
        _remove_files([tmp])
    return _region_out(db, region)


@router.delete("/regions/{region_id}", status_code=204)
def delete_region(region_id: int, _: Perm("coverage.regions"), db: Session = Depends(get_db)):
    region = _get_region(db, region_id)
    doc_files = [
        d.filename
        for d in db.query(CoverageDocument).join(CoverageHouse).filter(CoverageHouse.region_id == region_id).all()
    ]
    tiles_file = region.tiles_file
    db.delete(region)
    db.commit()
    with _readers_lock:
        _readers.pop(tiles_file, None)
    _remove_files([_docs_path(fn) for fn in doc_files] + [tiles_file])
    try:
        os.rmdir(os.path.dirname(tiles_file))
    except OSError:
        pass


class CityIn(BaseModel):
    name: str
    lat: float
    lng: float
    zoom: int = 13


@router.post("/regions/{region_id}/cities", response_model=CityOut, status_code=201)
def add_city(region_id: int, data: CityIn, _: Perm("coverage.regions"), db: Session = Depends(get_db)):
    """Свой город/посёлок: текущая точка карты становится пунктом списка."""
    _get_region(db, region_id)
    last = db.query(func.max(CoverageCity.sort_order)).filter(CoverageCity.region_id == region_id).scalar() or 0
    city = CoverageCity(region_id=region_id, sort_order=last + 1, **data.model_dump())
    db.add(city)
    db.commit()
    db.refresh(city)
    return city


@router.delete("/cities/{city_id}", status_code=204)
def delete_city(city_id: int, _: Perm("coverage.regions"), db: Session = Depends(get_db)):
    city = db.get(CoverageCity, city_id)
    if not city:
        raise HTTPException(404, "Город не найден")
    db.delete(city)
    db.commit()


# ---------- карта ----------


@router.get("/regions/{region_id}/tiles/{z}/{x}/{y}.mvt")
def get_tile(region_id: int, z: int, x: int, y: int, user: CurrentUser, db: Session = Depends(get_db)):
    region = _get_region(db, region_id)
    if not os.path.exists(region.tiles_file):
        raise HTTPException(404, "Файл карты не найден на сервере")
    data = _tile_reader(region.tiles_file).get(z, x, y)
    if not data:
        return Response(status_code=204)
    headers = {"Cache-Control": "private, max-age=86400"}
    if data[:2] == b"\x1f\x8b":
        headers["Content-Encoding"] = "gzip"
    return Response(data, media_type="application/vnd.mapbox-vector-tile", headers=headers)


@router.get("/regions/{region_id}/houses.geojson")
def houses_in_view(region_id: int, bbox: str, user: CurrentUser, db: Session = Depends(get_db)):
    """Дома в видимой области карты: bbox=west,south,east,north."""
    try:
        w, s, e, n = (float(v) for v in bbox.split(","))
    except ValueError:
        raise HTTPException(400, "bbox: west,south,east,north") from None
    rows = (
        db.query(
            CoverageHouse.id,
            CoverageHouse.address,
            CoverageHouse.name,
            CoverageHouse.kind,
            CoverageHouse.status,
            CoverageHouse.lat,
            CoverageHouse.lng,
            CoverageHouse.geometry,
            Project.discipline,
        )
        .outerjoin(Project, Project.id == CoverageHouse.project_id)
        .filter(
            CoverageHouse.region_id == region_id,
            CoverageHouse.lat.between(s, n),
            CoverageHouse.lng.between(w, e),
        )
        # нарисованные вручную — в конце, чтобы на карте лежали поверх зданий OSM
        .order_by(CoverageHouse.osm_id.is_(None))
        .limit(MAX_HOUSES_IN_VIEW + 1)
        .all()
    )
    truncated = len(rows) > MAX_HOUSES_IN_VIEW
    rows = rows[:MAX_HOUSES_IN_VIEW]
    scope = _scope(db, user)
    if scope is not None:
        own = {
            hid for (hid,) in db.query(CoverageHouse.id).filter(
                CoverageHouse.id.in_([r[0] for r in rows]), CoverageHouse.project_id.in_(scope or [-1])
            )
        }
        # чужие дома — только контур и адрес, без статуса и названия
        rows = [r if r[0] in own else (r[0], r[1], None, r[3], "none", r[5], r[6], r[7], None) for r in rows]
    features = [_feature(*r) for r in rows]
    return _gzip_json({"type": "FeatureCollection", "features": features, "truncated": truncated})


@router.get("/regions/{region_id}/status-points.geojson")
def status_points(region_id: int, user: CurrentUser, db: Session = Depends(get_db)):
    """Объекты со статусом, названием или добавленные вручную — точками для мелкого масштаба."""
    rows = (
        db.query(
            CoverageHouse.id,
            CoverageHouse.address,
            CoverageHouse.name,
            CoverageHouse.kind,
            CoverageHouse.status,
            CoverageHouse.lat,
            CoverageHouse.lng,
            Project.discipline,
        )
        .outerjoin(Project, Project.id == CoverageHouse.project_id)
        .filter(
            CoverageHouse.region_id == region_id,
            CoverageHouse.project_id.in_(_scope(db, user) or [-1]) if _scope(db, user) is not None else True,
            or_(
                CoverageHouse.status != "none",
                func.coalesce(CoverageHouse.name, "") != "",
                CoverageHouse.osm_id.is_(None),
            ),
        )
        .all()
    )
    return _gzip_json(
        {"type": "FeatureCollection", "features": [_feature(*r[:7], None, r[7]) for r in rows]}
    )


@router.get("/regions/{region_id}/houses", response_model=list[HouseShort])
def search_houses(
    region_id: int,
    user: CurrentUser,
    q: str = "",
    status: str = "",
    near: str = "",
    limit: int = 30,
    db: Session = Depends(get_db),
):
    """Поиск по адресу/контакту; near=lat,lng — сначала ближайшие к текущему месту карты."""
    query = db.query(CoverageHouse).filter(CoverageHouse.region_id == region_id)
    scope = _scope(db, user)
    if scope is not None:
        query = query.filter(CoverageHouse.project_id.in_(scope or [-1]))
    if status:
        query = query.filter(CoverageHouse.status == status)
    for word in q.split()[:5]:
        like = f"%{word}%"
        query = query.filter(
            or_(
                CoverageHouse.address.ilike(like),
                CoverageHouse.name.ilike(like),
                CoverageHouse.locality.ilike(like),
                CoverageHouse.contact_name.ilike(like),
            )
        )
    m = re.fullmatch(r"\s*(-?\d+(?:\.\d+)?),\s*(-?\d+(?:\.\d+)?)\s*", near)
    if m:
        lat, lng = float(m.group(1)), float(m.group(2))
        # грубая дистанция в градусах: на широте края градус долготы ≈ 0,7 градуса широты
        query = query.order_by(
            (CoverageHouse.lat - lat) * (CoverageHouse.lat - lat)
            + (CoverageHouse.lng - lng) * (CoverageHouse.lng - lng) * 0.5
        )
    else:
        query = query.order_by(CoverageHouse.address)
    return query.limit(min(max(limit, 1), 200)).all()


class AddressHit(BaseModel):
    id: int
    region_id: int
    address: str
    name: Optional[str] = None
    city_name: str = ""
    lat: float
    lng: float
    project_id: Optional[int] = None


@router.get("/addresses", response_model=list[AddressHit])
def search_addresses(user: CurrentUser, q: str = "", limit: int = 10, db: Session = Depends(get_db)):
    """Подсказки адреса для формы нового объекта: «пятигорск гагарина 141», «гагарина 141»."""
    words = [w for w in re.split(r"[\s,]+", q.lower()) if w]
    if not words:
        return []
    cities = db.query(CoverageCity).all()
    city = None
    rest = []
    for w in words:
        hit = None
        if len(w) >= 4 and city is None:
            hit = next((c for c in cities if c.name.lower().startswith(w)), None)
        if hit:
            city = hit
        else:
            rest.append(w)
    if not rest:
        return []
    query = db.query(CoverageHouse)
    scope = None if has_perm(user, "projects.create") else _scope(db, user)
    if scope is not None:
        query = query.filter(CoverageHouse.project_id.in_(scope or [-1]))
    for w in rest[:5]:
        query = query.filter(or_(CoverageHouse.address.ilike(f"%{w}%"), CoverageHouse.name.ilike(f"%{w}%")))
    if city:
        d = 0.12  # ≈ 10–13 км вокруг центра города
        query = query.filter(
            CoverageHouse.region_id == city.region_id,
            CoverageHouse.lat.between(city.lat - d, city.lat + d),
            CoverageHouse.lng.between(city.lng - d * 1.4, city.lng + d * 1.4),
        )
    number = next((w for w in reversed(rest) if re.match(r"^\d", w)), None)
    order = [CoverageHouse.address]
    if city:
        order.insert(0, (CoverageHouse.lat - city.lat) * (CoverageHouse.lat - city.lat)
                     + (CoverageHouse.lng - city.lng) * (CoverageHouse.lng - city.lng) * 0.5)
    if number:
        # точное совпадение номера дома — выше («141» раньше «1410»)
        order.insert(0, func.lower(CoverageHouse.housenumber) != number)
    houses = query.order_by(*order).limit(min(max(limit, 1), 30)).all()
    by_region: dict[int, list[CoverageCity]] = {}
    for c in cities:
        by_region.setdefault(c.region_id, []).append(c)
    out = []
    for h in houses:
        near = min(
            by_region.get(h.region_id, []),
            key=lambda c: (c.lat - h.lat) ** 2 + ((c.lng - h.lng) * 0.7) ** 2,
            default=None,
        )
        city_name = ""
        if near and (near.lat - h.lat) ** 2 + ((near.lng - h.lng) * 0.7) ** 2 < 0.15**2:
            city_name = near.name
        out.append(
            AddressHit(
                id=h.id,
                region_id=h.region_id,
                address=h.address,
                name=h.name,
                city_name=h.locality or city_name,
                lat=h.lat,
                lng=h.lng,
                project_id=h.project_id,
            )
        )
    return out


@router.post("/regions/{region_id}/houses", response_model=HouseOut, status_code=201)
def create_house(region_id: int, data: HouseCreate, _: Perm("coverage.edit"), db: Session = Depends(get_db)):
    _get_region(db, region_id)
    payload = data.model_dump(exclude_none=True)
    _check_choice(payload)
    if data.geometry:
        try:
            payload["geometry"], payload["lat"], payload["lng"] = clean_geometry(data.geometry)
        except (ValueError, TypeError) as e:
            raise HTTPException(400, str(e) if isinstance(e, ValueError) else "Неверный контур") from None
    elif data.lat is None or data.lng is None:
        raise HTTPException(400, "Нужны координаты или контур дома")
    payload["address"] = payload.get("address") or make_address(data.street, data.housenumber)
    house = CoverageHouse(region_id=region_id, **payload)
    db.add(house)
    db.commit()
    return _house_out(_get_house(db, house.id))


# ---------- дом ----------


@router.get("/houses/{house_id}", response_model=HouseOut)
def get_house(house_id: int, user: CurrentUser, db: Session = Depends(get_db)):
    house = _get_house(db, house_id)
    _check_house(db, user, house)
    return _house_out(house)


@router.patch("/houses/{house_id}", response_model=HouseOut)
def update_house(house_id: int, data: HouseUpdate, user: Perm("coverage.edit"), db: Session = Depends(get_db)):
    house = _get_house(db, house_id)
    _check_house(db, user, house)
    payload = data.model_dump(exclude_unset=True)
    _check_choice(payload)
    if "status" in payload and payload["status"] is None:
        payload.pop("status")
    if "geometry" in payload:
        geom = payload.pop("geometry")
        if geom:
            try:
                house.geometry, house.lat, house.lng = clean_geometry(geom)
            except (ValueError, TypeError) as e:
                raise HTTPException(400, str(e) if isinstance(e, ValueError) else "Неверный контур") from None
        else:
            house.geometry = None  # контур удалён — дом остаётся точкой
    for k, v in payload.items():
        setattr(house, k, v)
    if ("street" in payload or "housenumber" in payload) and "address" not in payload:
        house.address = make_address(house.street, house.housenumber)
    db.commit()
    return _house_out(_get_house(db, house_id))


@router.delete("/houses/{house_id}", status_code=204)
def delete_house(house_id: int, user: Perm("coverage.delete"), db: Session = Depends(get_db)):
    house = _get_house(db, house_id)
    _check_house(db, user, house)
    files = [_docs_path(d.filename) for d in house.documents]
    db.delete(house)
    db.commit()
    _remove_files(files)


@router.put("/houses/{house_id}/estimate", response_model=HouseOut)
def replace_estimate(house_id: int, items: list[EstimateItemIn], user: Perm("coverage.edit"), db: Session = Depends(get_db)):
    house = _get_house(db, house_id)
    _check_house(db, user, house)
    house.estimate_items.clear()
    db.flush()
    for i, it in enumerate(items):
        if not it.name.strip():
            continue
        house.estimate_items.append(
            CoverageEstimateItem(
                name=it.name.strip(), unit=it.unit or "шт", quantity=it.quantity, price=it.price, sort_order=i
            )
        )
    db.commit()
    db.expire_all()
    return _house_out(_get_house(db, house_id))


# ---------- документы дома ----------


@router.post("/houses/{house_id}/documents", response_model=DocumentOut, status_code=201)
async def upload_document(
    house_id: int,
    user: Perm("coverage.edit"),
    file: UploadFile = File(...),
    title: str = Form(""),
    kind: str = Form("other"),
    db: Session = Depends(get_db),
):
    _check_house(db, user, _get_house(db, house_id))
    ext = os.path.splitext(file.filename or "")[1].lower()
    if not re.fullmatch(r"\.[a-z0-9]{1,9}", ext):
        ext = ""
    filename = f"{house_id}_{uuid.uuid4().hex}{ext}"
    path = _docs_path(filename)
    size = 0
    with open(path, "wb") as f:
        while chunk := await file.read(1024 * 1024):
            size += len(chunk)
            if size > MAX_DOC_BYTES:
                break
            f.write(chunk)
    if size > MAX_DOC_BYTES:
        _remove_files([path])
        raise HTTPException(413, "Файл больше 50 МБ")
    doc = CoverageDocument(
        house_id=house_id,
        title=title.strip() or (file.filename or "Документ"),
        kind=kind or "other",
        filename=filename,
        original_name=file.filename,
        content_type=file.content_type,
        size=size,
        uploaded_by=user.id,
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)
    return doc


@router.get("/documents/{doc_id}/file")
def download_document(doc_id: int, user: CurrentUser, db: Session = Depends(get_db)):
    doc = db.get(CoverageDocument, doc_id)
    if not doc:
        raise HTTPException(404, "Документ не найден")
    _check_house(db, user, doc.house)
    try:
        path = _docs_path(doc.filename)
    except ValueError:
        raise HTTPException(400, "Недопустимое имя файла") from None
    if not path.exists():
        raise HTTPException(404, "Файл не найден")
    return FileResponse(
        path,
        media_type=doc.content_type or "application/octet-stream",
        filename=doc.original_name or doc.filename,
    )


# ---------- документы из основного списка объектов Александрии ----------

_DOC_KIND_FROM_TYPE = {
    "estimate": "estimate",
    "proposal": "estimate",
    "contract": "contract",
    "act": "act",
    "invoice": "other",
    "panel_scheme": "scheme",
    "panel_scheme_weak": "scheme",
    "junction_scheme": "scheme",
    "cable_journal": "scheme",
}


class AlexandriaDoc(BaseModel):
    id: int
    title: str
    type: str
    created_at: datetime


class AlexandriaProject(BaseModel):
    id: int
    name: str
    address: Optional[str] = None
    client_name: Optional[str] = None
    documents: list[AlexandriaDoc] = []


@router.get("/alexandria/projects", response_model=list[AlexandriaProject])
def alexandria_projects(_: Perm("coverage.edit"), q: str = "", db: Session = Depends(get_db)):
    """Объекты Александрии с готовыми документами (сметы, схемы, договоры) — чтобы прикрепить к дому."""
    from app.models.models import Document, Project

    query = db.query(Project).options(selectinload(Project.documents), selectinload(Project.client))
    for word in q.split()[:5]:
        like = f"%{word}%"
        query = query.filter(or_(Project.name.ilike(like), Project.address.ilike(like)))
    out = []
    for p in query.order_by(Project.updated_at.desc()).limit(30).all():
        docs = sorted(
            (d for d in p.documents if d.file_path and os.path.exists(d.file_path)),
            key=lambda d: d.created_at or datetime.min,
            reverse=True,
        )
        out.append(
            AlexandriaProject(
                id=p.id,
                name=p.name,
                address=p.address,
                client_name=p.client.name if p.client else None,
                documents=[
                    AlexandriaDoc(id=d.id, title=d.title, type=d.type.value, created_at=d.created_at) for d in docs
                ],
            )
        )
    return out


class AttachIn(BaseModel):
    document_ids: list[int] = []
    project_id: Optional[int] = None


@router.post("/houses/{house_id}/attach", response_model=HouseOut)
def attach_from_alexandria(house_id: int, data: AttachIn, user: Perm("coverage.edit"), db: Session = Depends(get_db)):
    """Копирует выбранные документы объекта Александрии в файлы дома и связывает дом с объектом."""
    import shutil

    from app.models.models import Document, Project

    house = _get_house(db, house_id)
    _check_house(db, user, house)
    if data.project_id and not db.get(Project, data.project_id):
        raise HTTPException(404, "Объект Александрии не найден")
    project_id = data.project_id
    for doc_id in data.document_ids[:50]:
        doc = db.get(Document, doc_id)
        if not doc or not doc.file_path or not os.path.exists(doc.file_path):
            continue
        project_id = project_id or doc.project_id
        ext = os.path.splitext(doc.file_path)[1].lower() or ".pdf"
        filename = f"{house_id}_{uuid.uuid4().hex}{ext}"
        dest = _docs_path(filename)
        shutil.copyfile(doc.file_path, dest)
        db.add(
            CoverageDocument(
                house_id=house_id,
                title=doc.title,
                kind=_DOC_KIND_FROM_TYPE.get(doc.type.value, "other"),
                filename=filename,
                original_name=f"{doc.title}{ext}",
                content_type="application/pdf" if ext == ".pdf" else None,
                size=os.path.getsize(dest),
                uploaded_by=user.id,
            )
        )
    if project_id and not house.project_id:
        house.project_id = project_id
    db.commit()
    db.expire_all()
    return _house_out(_get_house(db, house_id))


@router.delete("/documents/{doc_id}", status_code=204)
def delete_document(doc_id: int, user: Perm("coverage.edit"), db: Session = Depends(get_db)):
    doc = db.get(CoverageDocument, doc_id)
    if not doc:
        raise HTTPException(404, "Документ не найден")
    _check_house(db, user, doc.house)
    fn = doc.filename
    db.delete(doc)
    db.commit()
    _remove_files([_docs_path(fn)])
