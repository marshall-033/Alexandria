"""Поставщики, офферы и сверка цен."""
import logging, re, threading, types
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.auth import Perm
from app.core.database import SessionLocal, get_db
from app.core.secretbox import encrypt
from app.models.models import CompanySettings, Material, MaterialOffer, PriceHistory, Supplier
from app.services.price_sync import check_offer, crawl_catalog, login, run_sync, sync_lock

router = APIRouter(tags=["suppliers"])
logger = logging.getLogger(__name__)
URL_ERROR = "Адрес должен начинаться с http:// или https://"

class SupplierFields(BaseModel):
    site_url: str | None = None; search_url: str | None = None; enabled: bool = True
    fetch_mode: Literal["http", "browser"] = "http"
    auth_type: Literal["none", "form", "cookies"] = "none"
    login_url: str | None = None; login_user: str | None = None
    password: str | None = None; clear_password: bool = False
    cookies: str | None = None; clear_cookies: bool = False
    user_selector: str | None = None; pass_selector: str | None = None
    submit_selector: str | None = None; price_selector: str | None = None
    price_regex: str | None = None
    brands: str | None = Field(default=None, max_length=500)
    catalog_urls: str | None = Field(default=None, max_length=5000)
    priority: int = Field(default=100, ge=0, le=1000)

class SupplierCreate(SupplierFields):
    name: str = Field(min_length=1, max_length=120)

class SupplierUpdate(SupplierFields):
    name: str | None = Field(default=None, max_length=120)

class SyncIn(BaseModel):
    supplier_ids: list[int] | None = None; material_ids: list[int] | None = None

class TestIn(BaseModel):
    article: str = Field(min_length=1, max_length=120)

class OfferUpdate(BaseModel):
    article: str | None = None; url: str | None = None
    pack_qty: float | None = Field(default=None, gt=0, le=100000)  # единиц материала в позиции поставщика

class SettingsUpdate(BaseModel):
    price_auto_update: bool | None = None
    price_update_days: int | None = Field(default=None, ge=1, le=90)
    price_policy: Literal["min", "priority"] | None = None

def _supplier(db: Session, supplier_id: int) -> Supplier:
    row = db.get(Supplier, supplier_id)
    if not row:
        raise HTTPException(404, "Поставщик не найден")
    return row

def _validate(payload: dict) -> None:
    for key in ("site_url", "search_url", "login_url"):
        value = payload.get(key)
        if value and not value.startswith(("http://", "https://")): raise HTTPException(400, URL_ERROR)
    for line in (payload.get("catalog_urls") or "").splitlines():
        if line.strip() and not line.strip().startswith(("http://", "https://")):
            raise HTTPException(400, "Страницы каталога: каждая строка — адрес http(s)://")
    search_url = payload.get("search_url")
    if search_url and "{q}" not in search_url:
        raise HTTPException(400, "В адресе поиска нужен {q} — место для артикула")
    regex = payload.get("price_regex")
    if regex:
        try:
            re.compile(regex)
        except re.error as exc:
            raise HTTPException(400, f"Некорректное регулярное выражение: {exc}") from exc
    if "name" in payload:
        name = (payload["name"] or "").strip()
        if not name: raise HTTPException(400, "Укажите название поставщика")
        payload["name"] = name[:120]

def _apply(row: Supplier, payload: dict) -> None:
    password = payload.pop("password", None); clear_password = payload.pop("clear_password", False)
    cookies = payload.pop("cookies", None); clear_cookies = payload.pop("clear_cookies", False)
    _validate(payload)
    for key, value in payload.items():
        setattr(row, key, value)
    if clear_password: row.login_secret = None
    elif password: row.login_secret = encrypt(password)
    if clear_cookies: row.cookies_secret = None
    elif cookies: row.cookies_secret = encrypt(cookies)

def _counts(db: Session, supplier_ids: list[int]) -> dict[int, dict[str, int]]:
    if not supplier_ids:
        return {}
    rows = (db.query(MaterialOffer.supplier_id, MaterialOffer.status, func.count(MaterialOffer.id))
            .filter(MaterialOffer.supplier_id.in_(supplier_ids))
            .group_by(MaterialOffer.supplier_id, MaterialOffer.status).all())
    out: dict[int, dict[str, int]] = {}
    for supplier_id, status, count in rows:
        out.setdefault(supplier_id, {})[status or ""] = int(count)
    return out

def _out(row: Supplier, counts: dict[str, int]) -> dict:
    return {"id": row.id, "name": row.name, "site_url": row.site_url, "search_url": row.search_url,
            "enabled": bool(row.enabled), "fetch_mode": row.fetch_mode or "http",
            "auth_type": row.auth_type or "none", "login_url": row.login_url, "login_user": row.login_user,
            "has_password": bool(row.login_secret), "has_cookies": bool(row.cookies_secret),
            "user_selector": row.user_selector, "pass_selector": row.pass_selector,
            "submit_selector": row.submit_selector, "price_selector": row.price_selector,
            "price_regex": row.price_regex, "brands": row.brands, "catalog_urls": row.catalog_urls, "priority": row.priority if row.priority is not None else 100,
            "last_run_at": row.last_run_at, "last_status": row.last_status,
            "offers_total": sum(counts.values()), "offers_ok": counts.get("ok", 0),
            "offers_not_found": counts.get("not_found", 0), "offers_error": counts.get("error", 0)}

def _company(db: Session) -> CompanySettings:
    row = db.query(CompanySettings).first()
    if not row:
        row = CompanySettings(price_auto_update=True, price_update_days=7, price_policy="min")
        db.add(row); db.commit(); db.refresh(row); return row
    changed = False
    if row.price_auto_update is None: row.price_auto_update, changed = True, True
    if row.price_update_days is None: row.price_update_days, changed = 7, True
    if not row.price_policy: row.price_policy, changed = "min", True
    if changed: db.commit(); db.refresh(row)
    return row

def _settings_out(row: CompanySettings) -> dict:
    return {"price_auto_update": bool(row.price_auto_update),
            "price_update_days": int(row.price_update_days or 7),
            "price_policy": row.price_policy or "min",
            "price_last_run_at": row.price_last_run_at, "running": sync_lock.locked()}

def _sync_job(supplier_ids: list[int] | None, material_ids: list[int] | None) -> None:
    db = SessionLocal()
    try:
        run_sync(db, supplier_ids, material_ids)
    except Exception:
        logger.exception("Ошибка фоновой сверки цен")
    finally:
        db.close()

def _offer_out(offer: MaterialOffer, material: Material | None) -> dict:
    return {"id": offer.id, "material_id": offer.material_id,
            "material_name": material.name if material else None,
            "sku": material.sku if material else None, "article": offer.article,
            "url": offer.url, "price": offer.price, "pack_qty": offer.pack_qty or 1.0, "status": offer.status,
            "error": offer.error, "checked_at": offer.checked_at}


@router.get("/suppliers")
def list_suppliers(_: Perm("settings.company"), db: Session = Depends(get_db)) -> list[dict]:
    rows = db.query(Supplier).order_by(Supplier.priority.asc(), Supplier.id.asc()).all()
    counts = _counts(db, [row.id for row in rows])
    return [_out(row, counts.get(row.id, {})) for row in rows]


@router.get("/suppliers/settings")
def get_supplier_settings(_: Perm("settings.company"), db: Session = Depends(get_db)) -> dict:
    return _settings_out(_company(db))


@router.put("/suppliers/settings")
def update_supplier_settings(data: SettingsUpdate, _: Perm("settings.company"),
                             db: Session = Depends(get_db)) -> dict:
    row = _company(db)
    for key, value in data.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(row, key, value)
    db.commit(); db.refresh(row)
    return _settings_out(row)


@router.post("/suppliers/sync")
def start_sync(_: Perm("settings.company"), data: SyncIn | None = None) -> dict:
    if sync_lock.locked():
        raise HTTPException(409, "Сверка цен уже идёт")
    supplier_ids = data.supplier_ids if data else None
    material_ids = data.material_ids if data else None
    threading.Thread(target=_sync_job, args=(supplier_ids, material_ids),
                     name="price-sync-manual", daemon=True).start()
    return {"started": True}


@router.post("/suppliers", status_code=201)
def create_supplier(data: SupplierCreate, _: Perm("settings.company"),
                    db: Session = Depends(get_db)) -> dict:
    row = Supplier(); _apply(row, data.model_dump())
    db.add(row); db.commit(); db.refresh(row)
    return _out(row, {})


@router.put("/suppliers/{supplier_id}")
def update_supplier(supplier_id: int, data: SupplierUpdate, _: Perm("settings.company"),
                    db: Session = Depends(get_db)) -> dict:
    row = _supplier(db, supplier_id); _apply(row, data.model_dump(exclude_unset=True))
    db.commit(); db.refresh(row)
    return _out(row, _counts(db, [row.id]).get(row.id, {}))


@router.delete("/suppliers/{supplier_id}")
def delete_supplier(supplier_id: int, _: Perm("settings.company"),
                    db: Session = Depends(get_db)) -> dict:
    row = _supplier(db, supplier_id)
    db.delete(row); db.commit()
    return {"ok": True}


@router.post("/suppliers/{supplier_id}/test")
def test_supplier(supplier_id: int, data: TestIn, _: Perm("settings.company"),
                  db: Session = Depends(get_db)) -> dict:
    supplier = _supplier(db, supplier_id)
    offer = types.SimpleNamespace(article=data.article, url="", price=None,
                                  status="new", error=None, checked_at=None)
    material = types.SimpleNamespace(sku=data.article)
    try:
        cookies = login(supplier)
    except Exception as exc:
        return {"ok": False, "error": f"Вход не удался: {str(exc)[:200]}"}
    listing = crawl_catalog(supplier, cookies, stop_at=data.article) if (supplier.catalog_urls or "").strip() else {}
    check_offer(supplier, offer, material, cookies, listing)
    return {"ok": offer.status == "ok", "status": offer.status, "price": offer.price,
            "url": offer.url, "error": offer.error}


@router.get("/suppliers/{supplier_id}/offers")
def list_offers(supplier_id: int, _: Perm("settings.company"), db: Session = Depends(get_db),
                status: str | None = None, limit: int = Query(200, ge=1, le=1000)) -> list[dict]:
    _supplier(db, supplier_id)
    query = (db.query(MaterialOffer, Material)
             .join(Material, Material.id == MaterialOffer.material_id)
             .filter(MaterialOffer.supplier_id == supplier_id))
    if status:
        query = query.filter(MaterialOffer.status == status)
    rows = query.order_by(MaterialOffer.status.asc(), Material.name.asc()).limit(limit).all()
    return [_offer_out(offer, material) for offer, material in rows]


@router.put("/suppliers/{supplier_id}/offers/{offer_id}")
def update_offer(supplier_id: int, offer_id: int, data: OfferUpdate, _: Perm("settings.company"),
                 db: Session = Depends(get_db)) -> dict:
    offer = (db.query(MaterialOffer)
             .filter(MaterialOffer.id == offer_id, MaterialOffer.supplier_id == supplier_id).first())
    if not offer:
        raise HTTPException(404, "Оффер не найден")
    payload = data.model_dump(exclude_unset=True); url = payload.get("url")
    if url and not url.startswith(("http://", "https://")):
        raise HTTPException(400, URL_ERROR)
    if "article" in payload: offer.article = payload["article"]
    if "url" in payload: offer.url = payload["url"]
    if payload.get("pack_qty"): offer.pack_qty = payload["pack_qty"]
    offer.status, offer.price, offer.error = "new", None, None
    db.commit(); db.refresh(offer)
    return _offer_out(offer, db.get(Material, offer.material_id))


@router.get("/materials/{material_id}/price-history")
def material_price_history(material_id: int, _: Perm("settings.company"),
                           db: Session = Depends(get_db)) -> list[dict]:
    rows = (db.query(PriceHistory.changed_at, PriceHistory.old_price, PriceHistory.new_price,
                     Supplier.name.label("supplier_name"), PriceHistory.source)
            .outerjoin(Supplier, Supplier.id == PriceHistory.supplier_id)
            .filter(PriceHistory.material_id == material_id)
            .order_by(PriceHistory.changed_at.desc(), PriceHistory.id.desc()).limit(50).all())
    return [{"changed_at": r.changed_at, "old_price": r.old_price, "new_price": r.new_price,
             "supplier_name": r.supplier_name, "source": r.source} for r in rows]
