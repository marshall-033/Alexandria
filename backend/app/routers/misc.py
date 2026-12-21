import json
import os
import shutil
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.auth import Perm, CurrentUser, ensure_project_access, is_employee
from app.core.permissions import has_perm
from app.core.config import settings
from app.core.database import get_db
from app.core.filesafe import safe_join
from app.core.imagesafe import save_safe_image
from app.models.models import CompanySettings, CustomMaterialType, Material, MaterialCategory, Photo, Project, WorkPrice
from app.schemas.schemas import (
    CompanySettingsOut,
    CompanySettingsUpdate,
    MaterialCategoryCreate,
    MaterialCategoryOut,
    MaterialCategoryUpdate,
    MaterialCreate,
    MaterialOut,
    MaterialTypeCreate,
    MaterialTypeOut,
    MaterialUpdate,
    PhotoOut,
    WorkPriceCreate,
    WorkPriceOut,
    WorkPriceUpdate,
)

router = APIRouter(tags=["misc"])


@router.get("/materials/categories", response_model=list[MaterialCategoryOut])
def list_categories(_: CurrentUser, db: Session = Depends(get_db)):
    return db.query(MaterialCategory).order_by(MaterialCategory.sort_order).all()


@router.post("/materials/categories", response_model=MaterialCategoryOut, status_code=201)
def create_category(data: MaterialCategoryCreate, _: Perm("catalog.edit"), db: Session = Depends(get_db)):
    name = (data.name or "").strip()
    if len(name) < 2:
        raise HTTPException(400, "Укажите название папки (минимум 2 символа)")
    existing = db.query(MaterialCategory).filter(MaterialCategory.name.ilike(name)).first()
    if existing:
        return existing
    max_order = db.query(MaterialCategory).count()
    row = MaterialCategory(name=name, sort_order=max_order)
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def _folder_type(db: Session, category_id: int) -> str:
    """Тип по папке: самый частый тип среди её позиций (нужен расчётам), иначе «прочее»."""
    from sqlalchemy import func as sa_func

    row = (db.query(Material.product_type, sa_func.count(Material.id))
           .filter(Material.category_id == category_id)
           .group_by(Material.product_type).order_by(sa_func.count(Material.id).desc()).first())
    return row[0] if row and row[0] else "other"


@router.put("/materials/categories/{category_id}", response_model=MaterialCategoryOut)
def rename_category(category_id: int, data: MaterialCategoryUpdate, _: Perm("catalog.edit"),
                    db: Session = Depends(get_db)):
    row = db.get(MaterialCategory, category_id)
    if not row:
        raise HTTPException(404, "Папка не найдена")
    name = (data.name or "").strip()
    if len(name) < 2:
        raise HTTPException(400, "Укажите название папки (минимум 2 символа)")
    other = db.query(MaterialCategory).filter(MaterialCategory.name.ilike(name), MaterialCategory.id != category_id).first()
    if other:
        raise HTTPException(400, "Папка с таким названием уже есть")
    row.name = name[:120]
    db.commit()
    db.refresh(row)
    return row


@router.delete("/materials/categories/{category_id}", status_code=204)
def delete_category(category_id: int, _: Perm("catalog.edit"), db: Session = Depends(get_db)):
    row = db.get(MaterialCategory, category_id)
    if not row:
        raise HTTPException(404, "Раздел не найден")
    in_use = db.query(Material).filter(Material.category_id == category_id).first()
    if in_use:
        raise HTTPException(400, "В папке есть позиции — сначала перенесите или удалите их")
    db.delete(row)
    db.commit()


@router.get("/materials", response_model=list[MaterialOut])
def list_materials(
    user: CurrentUser,
    db: Session = Depends(get_db),
    product_type: str | None = None,
    category_id: int | None = None,
    q: str | None = None,
):
    query = db.query(Material)
    if product_type:
        # «Клеммы» в UI — и клеммы, и оконечивание (НШВИ)
        if product_type == "terminal":
            query = query.filter(Material.product_type.in_(["terminal", "ferrule"]))
        else:
            query = query.filter(Material.product_type == product_type)
    if category_id is not None:
        query = query.filter(Material.category_id == category_id)
    if q:
        like = f"%{q}%"
        query = query.filter(
            (Material.name.ilike(like)) | (Material.brand.ilike(like)) | (Material.sku.ilike(like))
        )
    rows = (
        query.outerjoin(MaterialCategory, Material.category_id == MaterialCategory.id)
        .order_by(MaterialCategory.sort_order.nullslast(), Material.name)
        .all()
    )
    if has_perm(user, "catalog.view") or has_perm(user, "catalog.edit"):
        return rows
    # без права «каталог с ценами» — позиции без закупочных цен
    return [
        MaterialOut.model_validate(m).model_copy(update={"price_budget": 0, "price_standard": 0, "price_premium": 0})
        for m in rows
    ]


BUILTIN_MATERIAL_TYPES: list[dict[str, str]] = [
    {"id": "outlet", "name": "Розетки"},
    {"id": "switch", "name": "Выключатели"},
    {"id": "light", "name": "Лампы / свет"},
    {"id": "lamp_holder", "name": "Патроны"},
    {"id": "cable", "name": "Кабель"},
    {"id": "conduit", "name": "Гофра"},
    {"id": "junction_box", "name": "Распредкоробки"},
    {"id": "breaker", "name": "Автоматы"},
    {"id": "rcd", "name": "УЗО"},
    {"id": "panel", "name": "Щиты"},
    {"id": "relay", "name": "Реле"},
    {"id": "terminal", "name": "Клеммы"},
    {"id": "ferrule", "name": "Оконечивание (НШВИ)"},
    {"id": "lan_cable", "name": "Витая пара"},
    {"id": "fiber", "name": "Оптика"},
    {"id": "connector", "name": "Коннекторы"},
    {"id": "patch_panel", "name": "Патч-панели"},
    {"id": "keystone", "name": "Модули Keystone"},
    {"id": "rack", "name": "Шкафы / стойки"},
    {"id": "net_switch", "name": "Коммутаторы"},
    {"id": "router", "name": "Роутеры и межсетевые экраны"},
    {"id": "wifi_ap", "name": "Точки доступа Wi-Fi"},
    {"id": "camera", "name": "IP-камеры"},
    {"id": "nvr", "name": "Видеорегистраторы"},
    {"id": "hdd", "name": "Жёсткие диски"},
    {"id": "access_reader", "name": "СКУД · считыватели"},
    {"id": "access_controller", "name": "СКУД · контроллеры"},
    {"id": "access_lock", "name": "СКУД · замки"},
    {"id": "access_misc", "name": "СКУД · кнопки, карты, доводчики"},
    {"id": "power_supply", "name": "Блоки питания"},
    {"id": "ups", "name": "ИБП"},
    {"id": "consumable", "name": "Прочие расходники"},
    {"id": "other", "name": "Прочее"},
]


def _slugify_type_id(name: str, explicit: str | None = None) -> str:
    raw = (explicit or name or "").strip().lower()
    # латиница/цифры/_- ; кириллицу заменяем на custom_*
    cleaned = "".join(ch if ch.isalnum() or ch in "_-" else "_" for ch in raw)
    cleaned = "_".join(p for p in cleaned.split("_") if p)[:40]
    if cleaned and cleaned[0].isalpha() and all(ord(c) < 128 for c in cleaned):
        return cleaned
    return f"custom_{uuid.uuid4().hex[:8]}"


@router.get("/materials/types", response_model=list[MaterialTypeOut])
def material_types(_: CurrentUser, db: Session = Depends(get_db)):
    out = [MaterialTypeOut(id=t["id"], name=t["name"], builtin=True) for t in BUILTIN_MATERIAL_TYPES]
    seen = {t.id for t in out}
    for row in db.query(CustomMaterialType).order_by(CustomMaterialType.name).all():
        if row.id in seen:
            continue
        out.append(MaterialTypeOut(id=row.id, name=row.name, builtin=False))
        seen.add(row.id)
    return out


@router.post("/materials/types", response_model=MaterialTypeOut, status_code=201)
def create_material_type(data: MaterialTypeCreate, _: Perm("catalog.edit"), db: Session = Depends(get_db)):
    name = (data.name or "").strip()
    if len(name) < 2:
        raise HTTPException(400, "Укажите название типа (минимум 2 символа)")
    type_id = _slugify_type_id(name, data.id)
    builtin_ids = {t["id"] for t in BUILTIN_MATERIAL_TYPES}
    if type_id in builtin_ids or db.get(CustomMaterialType, type_id):
        # коллизия — новый id
        type_id = f"custom_{uuid.uuid4().hex[:8]}"
    row = CustomMaterialType(id=type_id, name=name)
    db.add(row)
    db.commit()
    db.refresh(row)
    return MaterialTypeOut(id=row.id, name=row.name, builtin=False)


@router.delete("/materials/types/{type_id}", status_code=204)
def delete_material_type(type_id: str, _: Perm("catalog.edit"), db: Session = Depends(get_db)):
    builtin_ids = {t["id"] for t in BUILTIN_MATERIAL_TYPES}
    if type_id in builtin_ids:
        raise HTTPException(400, "Встроенный тип нельзя удалить")
    row = db.get(CustomMaterialType, type_id)
    if not row:
        raise HTTPException(404, "Тип не найден")
    db.delete(row)
    db.commit()


@router.post("/materials", response_model=MaterialOut, status_code=201)
def create_material(data: MaterialCreate, _: Perm("catalog.edit"), db: Session = Depends(get_db)):
    name = (data.name or "").strip()
    if len(name) < 1:
        raise HTTPException(400, "Укажите наименование")
    if not db.get(MaterialCategory, data.category_id):
        raise HTTPException(400, "Выберите раздел каталога")
    payload = data.model_dump()
    payload["name"] = name
    price = payload.pop("price", None)
    if price is not None:
        payload["price_budget"] = payload["price_standard"] = payload["price_premium"] = price
    if not payload.get("product_type"):
        payload["product_type"] = _folder_type(db, data.category_id)
    payload["unit"] = (payload.get("unit") or "шт").strip()[:20] or "шт"
    m = Material(**payload)
    db.add(m)
    db.commit()
    db.refresh(m)
    return m


@router.put("/materials/{material_id}", response_model=MaterialOut)
def update_material(material_id: int, data: MaterialUpdate, _: Perm("catalog.edit"), db: Session = Depends(get_db)):
    m = db.get(Material, material_id)
    if not m:
        raise HTTPException(404, "Материал не найден")
    payload = data.model_dump(exclude_unset=True)
    if "name" in payload:
        name = (payload["name"] or "").strip()
        if len(name) < 1:
            raise HTTPException(400, "Укажите наименование")
        payload["name"] = name
    if "category_id" in payload and not db.get(MaterialCategory, payload["category_id"]):
        raise HTTPException(400, "Выберите раздел каталога")
    price = payload.pop("price", None)
    if price is not None:
        old = m.price_standard or 0
        k = price / old if old > 0 else None
        m.price_standard = price
        m.price_budget = round(m.price_budget * k, 2) if k and m.price_budget else price
        m.price_premium = round(m.price_premium * k, 2) if k and m.price_premium else price
    if "category_id" in payload and "product_type" not in payload and payload["category_id"] != m.category_id \
            and m.product_type in ("other", None, ""):
        payload["product_type"] = _folder_type(db, payload["category_id"])
    for k, v in payload.items():
        setattr(m, k, v)
    db.commit()
    db.refresh(m)
    return m


@router.delete("/materials/{material_id}", status_code=204)
def delete_material(material_id: int, _: Perm("catalog.edit"), db: Session = Depends(get_db)):
    m = db.get(Material, material_id)
    if not m:
        raise HTTPException(404, "Материал не найден")
    db.delete(m)
    db.commit()


@router.get("/works", response_model=list[WorkPriceOut])
def list_works(
    user: CurrentUser,
    db: Session = Depends(get_db),
    section: str | None = None,
    q: str | None = None,
):
    query = db.query(WorkPrice)
    if section:
        query = query.filter(WorkPrice.section == section)
    if q:
        like = f"%{q}%"
        query = query.filter(
            (WorkPrice.name.ilike(like)) | (WorkPrice.section.ilike(like))
        )
    rows = query.order_by(WorkPrice.sort_order, WorkPrice.section, WorkPrice.name).all()
    if has_perm(user, "catalog.view") or has_perm(user, "catalog.edit"):
        return rows
    return [WorkPriceOut.model_validate(w).model_copy(update={"price": 0}) for w in rows]


@router.get("/works/sections", response_model=list[str])
def list_work_sections(_: CurrentUser, db: Session = Depends(get_db)):
    rows = (
        db.query(WorkPrice.section)
        .distinct()
        .order_by(WorkPrice.section)
        .all()
    )
    return [r[0] for r in rows if r[0]]


@router.post("/works", response_model=WorkPriceOut, status_code=201)
def create_work(data: WorkPriceCreate, _: Perm("catalog.edit"), db: Session = Depends(get_db)):
    name = (data.name or "").strip()
    if len(name) < 2:
        raise HTTPException(400, "Укажите наименование работы")
    max_order = db.query(WorkPrice.sort_order).order_by(WorkPrice.sort_order.desc()).first()
    sort_order = (max_order[0] + 1) if max_order and max_order[0] is not None else 0
    row = WorkPrice(
        section=(data.section or "Общие").strip() or "Общие",
        name=name,
        unit=(data.unit or "шт").strip() or "шт",
        price=float(data.price or 0),
        sort_order=sort_order,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


@router.put("/works/{work_id}", response_model=WorkPriceOut)
def update_work(work_id: int, data: WorkPriceUpdate, _: Perm("catalog.edit"), db: Session = Depends(get_db)):
    row = db.get(WorkPrice, work_id)
    if not row:
        raise HTTPException(404, "Работа не найдена")
    payload = data.model_dump(exclude_unset=True)
    if "name" in payload:
        name = (payload["name"] or "").strip()
        if len(name) < 2:
            raise HTTPException(400, "Укажите наименование работы")
        payload["name"] = name
    if "section" in payload:
        payload["section"] = (payload["section"] or "Общие").strip() or "Общие"
    if "unit" in payload:
        payload["unit"] = (payload["unit"] or "шт").strip() or "шт"
    for k, v in payload.items():
        setattr(row, k, v)
    db.commit()
    db.refresh(row)
    return row


@router.delete("/works/{work_id}", status_code=204)
def delete_work(work_id: int, _: Perm("catalog.edit"), db: Session = Depends(get_db)):
    row = db.get(WorkPrice, work_id)
    if not row:
        raise HTTPException(404, "Работа не найдена")
    db.delete(row)
    db.commit()


@router.get("/settings", response_model=CompanySettingsOut)
def get_settings(user: CurrentUser, db: Session = Depends(get_db)):
    s = db.query(CompanySettings).first()
    if not s:
        s = CompanySettings()
        db.add(s)
        db.commit()
        db.refresh(s)
    if is_employee(user):
        # Сотруднику — без банковских реквизитов и внутренних PDN-полей
        return CompanySettingsOut(
            id=s.id,
            company_name=s.company_name or "Alexandria",
            logo_url=s.logo_url,
            inn=None,
            phone=s.phone,
            email=None,
            address=None,
            bank_name=None,
            bank_account=None,
            bank_bik=None,
            vat_rate=s.vat_rate or 0,
            material_margin=s.material_margin or 0,
            work_rate_per_point=s.work_rate_per_point or 0,
            language=s.language or "ru",
            currency=s.currency or "RUB",
            sla_estimate_days=s.sla_estimate_days or 3,
            sla_docs_days=s.sla_docs_days or 5,
            sla_waiting_days=getattr(s, "sla_waiting_days", None) or 30,
            sla_install_days=s.sla_install_days or 14,
            sla_review_days=s.sla_review_days or 3,
            pdn_operator_name=None,
            pdn_operator_address=None,
            privacy_policy_url=s.privacy_policy_url,
            privacy_policy_text=None,
            data_location_note=None,
        )
    return s


@router.get("/branding")
def get_branding(db: Session = Depends(get_db)):
    """Публичный брендинг для экранов входа/активации."""
    s = db.query(CompanySettings).first()
    if not s:
        return {"site_name": "Alexandria", "logo_url": "/alexandria-logo.png"}
    site_name = (s.company_name or "").strip() or "Alexandria"
    logo_url = (s.logo_url or "").strip() or "/alexandria-logo.png"
    return {"site_name": site_name, "logo_url": logo_url}


@router.put("/settings", response_model=CompanySettingsOut)
def update_settings(data: CompanySettingsUpdate, _: Perm("settings.company"), db: Session = Depends(get_db)):
    s = db.query(CompanySettings).first()
    if not s:
        s = CompanySettings()
        db.add(s)
        db.flush()
    for k, v in data.model_dump(exclude_unset=True).items():
        setattr(s, k, v)
    db.commit()
    db.refresh(s)
    return s


@router.get("/settings/gost-font")
def gost_font_status(_: Perm("settings.company")):
    """Загружен ли шрифт ГОСТ для чертежей (ISOCPEUR в поставку не входит — лицензия Autodesk)."""
    from app.services.gost_docs import gost_font_path

    p = gost_font_path()
    return {"installed": bool(p), "name": os.path.basename(p) if p else None}


@router.post("/settings/gost-font")
async def upload_gost_font(_: Perm("settings.company"), file: UploadFile = File(...)):
    from app.services.gost_docs import font_dir

    raw = await file.read()
    if len(raw) > 5 * 1024 * 1024 or raw[:4] not in (b"\x00\x01\x00\x00", b"true", b"OTTO"):
        raise HTTPException(400, "Нужен файл шрифта TrueType (.ttf), например ISOCPEUR.TTF из AutoCAD")
    d = Path(font_dir())
    d.mkdir(parents=True, exist_ok=True)
    for old in d.glob("*"):
        old.unlink(missing_ok=True)
    name = "ISOCPEUR.TTF" if "isocpeur" in (file.filename or "").lower() else "gost-font.ttf"
    (d / name).write_bytes(raw)
    return {"installed": True, "name": name}


@router.delete("/settings/gost-font")
def delete_gost_font(_: Perm("settings.company")):
    from app.services.gost_docs import font_dir

    for f in Path(font_dir()).glob("*"):
        f.unlink(missing_ok=True)
    return {"installed": False, "name": None}


@router.post("/settings/logo", response_model=CompanySettingsOut)
async def upload_settings_logo(
    _: Perm("settings.company"),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    raw = await file.read()
    branding_dir = Path(settings.upload_dir) / "branding"
    base = uuid.uuid4().hex
    tmp_path = branding_dir / base
    try:
        ext = save_safe_image(raw, tmp_path)
    except HTTPException:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise
    final_name = f"{base}{ext}"
    final_path = branding_dir / final_name
    tmp_path.rename(final_path)

    s = db.query(CompanySettings).first()
    if not s:
        s = CompanySettings()
        db.add(s)
        db.flush()
    s.logo_url = f"/api/files/branding/{final_name}"
    db.commit()
    db.refresh(s)
    return s


@router.post("/projects/{project_id}/photos", response_model=PhotoOut)
async def upload_photo(
    project_id: int,
    user: CurrentUser,
    file: UploadFile = File(...),
    caption: str = Form(""),
    db: Session = Depends(get_db),
):
    ensure_project_access(db, user, project_id)
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(404, "Объект не найден")

    raw = await file.read()
    dir_path = Path(settings.upload_dir) / "photos" / str(project_id)
    dir_path.mkdir(parents=True, exist_ok=True)
    base = uuid.uuid4().hex
    tmp_path = dir_path / base
    try:
        ext = save_safe_image(raw, tmp_path)
    except HTTPException:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise
    final_name = f"{base}{ext}"
    final_path = dir_path / final_name
    tmp_path.rename(final_path)

    photo = Photo(project_id=project_id, filename=final_name, caption=(caption or "").strip() or None)
    db.add(photo)
    db.commit()
    db.refresh(photo)
    return photo


@router.patch("/projects/{project_id}/photos/{photo_id}", response_model=PhotoOut)
def update_photo(
    project_id: int,
    photo_id: int,
    user: CurrentUser,
    caption: str = Form(""),
    db: Session = Depends(get_db),
):
    ensure_project_access(db, user, project_id)
    photo = db.query(Photo).filter(Photo.id == photo_id, Photo.project_id == project_id).first()
    if not photo:
        raise HTTPException(404, "Фото не найдено")
    photo.caption = (caption or "").strip() or None
    db.commit()
    db.refresh(photo)
    return photo


@router.delete("/projects/{project_id}/photos/{photo_id}", status_code=204)
def delete_photo(project_id: int, photo_id: int, user: CurrentUser, db: Session = Depends(get_db)):
    ensure_project_access(db, user, project_id)
    photo = db.query(Photo).filter(Photo.id == photo_id, Photo.project_id == project_id).first()
    if not photo:
        raise HTTPException(404, "Фото не найдено")
    try:
        path = safe_join(settings.upload_dir, "photos", str(project_id), photo.filename)
        if path.exists():
            path.unlink()
    except ValueError:
        pass
    db.delete(photo)
    db.commit()


@router.get("/projects/{project_id}/photos", response_model=list[PhotoOut])
def list_photos(project_id: int, user: CurrentUser, db: Session = Depends(get_db)):
    ensure_project_access(db, user, project_id)
    # фото фотоотчёта по точкам живут во вкладке «Фотоотчёт»
    return db.query(Photo).filter(Photo.project_id == project_id, Photo.target.is_(None)).all()


@router.get("/files/documents/{filename}")
def get_document(filename: str, user: CurrentUser, db: Session = Depends(get_db)):
    from app.core.auth import EMPLOYEE_DOC_TYPES, is_employee
    from app.models.models import Document

    try:
        path = safe_join(settings.upload_dir, "documents", filename)
    except ValueError:
        raise HTTPException(400, "Недопустимое имя файла") from None
    if not path.exists():
        raise HTTPException(404, "Файл не найден")

    # IDOR: документ привязан к объекту — проверяем доступ
    # DXF комплекта ГОСТ лежит рядом с PDF и в учёте записан этим PDF (тот же стем)
    names = [filename]
    if path.suffix.lower() == ".dxf":
        names.append(path.with_suffix(".pdf").name)
    doc = (
        db.query(Document)
        .filter(Document.file_path.isnot(None))
        .filter(
            or_(*[
                cond
                for n in names
                for cond in (
                    Document.file_path == str(path.with_name(n)),
                    Document.file_path.like(f"%/{n}"),
                    Document.file_path.like(f"%\\{n}"),
                )
            ])
        )
        .order_by(Document.id.desc())
        .first()
    )
    if not doc:
        # fallback: имя файла содержит project_id (type_{id}_…)
        parts = filename.split("_")
        project_id = None
        if len(parts) >= 2 and parts[1].isdigit():
            project_id = int(parts[1])
        if project_id is None:
            raise HTTPException(404, "Документ не найден в учёте")
        ensure_project_access(db, user, project_id)
        doc_type = parts[0]
        if is_employee(user) and doc_type not in EMPLOYEE_DOC_TYPES:
            raise HTTPException(403, "Нет доступа к этому типу документа")
    else:
        ensure_project_access(db, user, doc.project_id)
        if is_employee(user) and doc.type.value not in EMPLOYEE_DOC_TYPES:
            raise HTTPException(403, "Нет доступа к этому типу документа")

    media = "application/dxf" if path.suffix.lower() == ".dxf" else "application/pdf"
    return FileResponse(path, media_type=media, filename=path.name)


@router.get("/files/photos/{project_id}/{filename}")
def get_photo(project_id: int, filename: str, user: CurrentUser, db: Session = Depends(get_db)):
    """Фото только с авторизацией и доступом к объекту (без публичного IDOR)."""
    ensure_project_access(db, user, project_id)
    photo = (
        db.query(Photo)
        .filter(Photo.project_id == project_id, Photo.filename == filename)
        .first()
    )
    if not photo:
        raise HTTPException(404, "Файл не найден")
    try:
        path = safe_join(settings.upload_dir, "photos", str(int(project_id)), filename)
    except (ValueError, TypeError):
        raise HTTPException(400, "Недопустимый путь") from None
    if not path.exists():
        raise HTTPException(404, "Файл не найден")
    return FileResponse(path)


@router.get("/files/branding/{filename}")
def get_branding_logo(filename: str):
    try:
        path = safe_join(settings.upload_dir, "branding", filename)
    except (ValueError, TypeError):
        raise HTTPException(400, "Недопустимый путь") from None
    if not path.exists():
        raise HTTPException(404, "Файл не найден")
    return FileResponse(path)


@router.get("/files/avatars/{user_id}/{filename}")
def get_user_avatar(user_id: int, filename: str, _: CurrentUser, db: Session = Depends(get_db)):
    from app.models.models import User

    u = db.get(User, user_id)
    if not u or not u.avatar_filename or u.avatar_filename != filename:
        raise HTTPException(404, "Файл не найден")
    try:
        path = safe_join(settings.upload_dir, "avatars", str(int(user_id)), filename)
    except (ValueError, TypeError):
        raise HTTPException(400, "Недопустимый путь") from None
    if not path.exists():
        raise HTTPException(404, "Файл не найден")
    return FileResponse(path)


@router.get("/templates")
def list_templates(_: CurrentUser):
    from app.services.electrical import NETWORK_TEMPLATES, ROOM_TEMPLATES

    out = {k: [{"name": n, "area_m2": a} for n, a in v] for k, v in ROOM_TEMPLATES.items()}
    out.update({k: [{"name": n, "area_m2": a} for n, a, _ in v] for k, v in NETWORK_TEMPLATES.items()})
    return out


@router.get("/geo/geocode")
def geocode_address(_: CurrentUser, q: str = Query(..., min_length=3)):
    """Геокодирование адреса → lat/lng (для HTTP-веба, где GPS браузер запрещает)."""
    from app.version import APP_VERSION

    query = (q or "").strip()
    if len(query) < 3:
        raise HTTPException(400, "Введите адрес (минимум 3 символа)")
    url = (
        "https://nominatim.openstreetmap.org/search?"
        + urllib.parse.urlencode({"q": query, "format": "json", "limit": 1})
    )
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": f"ProWorks/{APP_VERSION} (self-hosted)",
            "Accept": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise HTTPException(502, f"Сервис геокодирования недоступен ({e.code})") from e
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"Не удалось определить координаты: {e}") from e
    if not data:
        raise HTTPException(404, "Адрес не найден. Уточните адрес или введите координаты вручную.")
    hit = data[0]
    try:
        lat = round(float(hit["lat"]), 6)
        lng = round(float(hit["lon"]), 6)
    except (KeyError, TypeError, ValueError) as e:
        raise HTTPException(502, "Некорректный ответ геокодера") from e
    return {
        "lat": lat,
        "lng": lng,
        "display_name": hit.get("display_name") or query,
    }


@router.get("/updates/latest")
def updates_latest():
    """Локальный манифест версии этого инстанса."""
    from app.version import local_manifest

    return local_manifest()


@router.get("/updates/check")
def updates_check(_: CurrentUser):
    """Сравнивает локальную версию с каналом (Git). URL канала в ответ не отдаём."""
    from app.services.updater import check_updates

    return check_updates()


@router.post("/updates/apply")
def updates_apply(_: Perm("system.updates")):
    from app.services.updater import start_apply

    try:
        return start_apply()
    except Exception as e:  # noqa: BLE001
        from fastapi import HTTPException

        raise HTTPException(400, str(e)) from e


@router.get("/updates/status")
def updates_status(_: Perm("system.updates")):
    from app.services.updater import job_status

    return job_status()


@router.get("/android/info")
def android_info(_: CurrentUser):
    """Манифест Android APK для QR/настроек (скачивание через этот сервер)."""
    from app.services.updater import android_info as _info

    return _info()


@router.get("/android/check")
def android_check(
    _: CurrentUser,
    version: str = Query("0"),
    versionCode: int = Query(0, ge=0),
):
    """Сравнение версии установленного APK с каналом."""
    from app.services.updater import check_android_updates

    return check_android_updates(version, versionCode)


@router.get("/android/apk")
def android_apk():
    """
    Публичная раздача APK (для QR с камеры телефона без JWT).
    Сервер тянет файл с канала обновлений по токену и отдаёт клиенту.
    """
    from app.services.updater import android_info as _info
    from app.services.updater import resolve_android_apk
    from fastapi.responses import FileResponse

    try:
        path = resolve_android_apk()
    except Exception as e:  # noqa: BLE001
        raise HTTPException(404, str(e)) from e
    info = _info()
    filename = f"Alexandria-{info.get('version') or 'app'}.apk"
    return FileResponse(
        path,
        media_type="application/vnd.android.package-archive",
        filename=filename,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )
