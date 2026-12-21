"""Синхронизация цен поставщиков: логин, поиск товара, извлечение цены.

Запросы — напрямую (urllib) или через браузерный рендер pricebot.
Пароли и cookie поставщиков зашифрованы (core.secretbox) и не логируются.
"""
import json, logging, os, re, threading, time, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timedelta
from http.cookiejar import CookieJar
from urllib.request import HTTPCookieProcessor, build_opener

from app.core.config import settings
from app.core.database import SessionLocal
from app.core.secretbox import decrypt
from app.models.models import CompanySettings, Material, MaterialOffer, PriceHistory, Supplier
from app.services.price_extract import build_search_url, extract_listing, extract_price, find_product_link, norm_sku

logger = logging.getLogger(__name__)
sync_lock = threading.Lock()  # один прогон за раз (планировщик и ручной запуск)
_scheduler_thread: threading.Thread | None = None
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
MAX_BYTES = 5 * 1024 * 1024


def _parse_cookie_header(raw: str) -> dict[str, str]:
    """Строка «a=b; c=d» -> словарь cookie."""
    pairs = (p.split("=", 1) for p in (raw or "").split(";") if "=" in p)
    return {k.strip(): v.strip() for k, v in pairs if k.strip()}


def _merged_cookies(supplier, session_cookies: dict) -> dict[str, str]:
    merged = dict(session_cookies or {})
    merged.update(_parse_cookie_header(decrypt(supplier.cookies_secret or "")))
    return merged


def _pricebot(payload: dict, timeout: int = 60) -> dict:
    """POST /render к pricebot; ответ — JSON."""
    req = urllib.request.Request(
        f"{settings.pricebot_url.rstrip('/')}/render", data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", "X-Pricebot-Token": settings.pricebot_token},
        method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def pricebot_alive() -> bool:
    try:
        with urllib.request.urlopen(f"{settings.pricebot_url.rstrip('/')}/health", timeout=5) as resp:
            return resp.status == 200
    except Exception:
        return False


def fetch_html(supplier, url: str, session_cookies: dict) -> tuple[str, str]:
    """Страница -> (html, final_url). Режим http или browser."""
    merged = _merged_cookies(supplier, session_cookies)
    if (supplier.fetch_mode or "http") == "browser":
        host = urllib.parse.urlparse(url).hostname or ""
        cookies = [{"name": k, "value": v, "domain": host, "path": "/"} for k, v in merged.items()]
        try:
            data = _pricebot({"url": url, "cookies": cookies}, timeout=60)
        except urllib.error.URLError as exc:
            if isinstance(exc, urllib.error.HTTPError):
                raise
            raise RuntimeError("браузерный модуль не запущен (docker compose --profile browser up -d)") from None
        return data.get("html") or "", data.get("final_url") or url
    headers = {"User-Agent": UA, "Accept-Language": "ru-RU,ru;q=0.9"}
    if merged:
        headers["Cookie"] = "; ".join(f"{k}={v}" for k, v in merged.items())
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=25) as resp:
        raw = resp.read(MAX_BYTES + 1)[:MAX_BYTES]
        charset = resp.headers.get_content_charset() or "utf-8"
        try:
            html = raw.decode(charset, errors="replace")
        except LookupError:
            html = raw.decode("utf-8", errors="replace")
        return html, resp.geturl()


def _field_name(value: str | None, default: str) -> str:
    # Простое имя поля формы (без селекторов/скобок), иначе запасное.
    value = (value or "").strip()
    return value if re.fullmatch(r"[A-Za-z0-9_-]+", value) else default


def _cookies_from_payload(raw) -> dict[str, str]:
    if isinstance(raw, dict):
        return {str(k): str(v) for k, v in raw.items()}
    return {str(c["name"]): str(c.get("value", "")) for c in (raw if isinstance(raw, list) else [])
            if isinstance(c, dict) and c.get("name")}


def login(supplier) -> dict[str, str]:
    """Авторизация у поставщика -> словарь cookie."""
    auth = supplier.auth_type or "none"
    if auth != "form":
        return {}
    login_url = supplier.login_url or supplier.site_url or ""
    if (supplier.fetch_mode or "http") == "browser":
        payload = {"url": supplier.site_url or login_url, "login": {
            "url": login_url, "username": supplier.login_user or "",
            "password": decrypt(supplier.login_secret or ""),
            "user_selector": supplier.user_selector or "",
            "pass_selector": supplier.pass_selector or "",
            "submit_selector": supplier.submit_selector or ""}}
        return _cookies_from_payload(_pricebot(payload, timeout=60).get("cookies"))
    # auth=form, mode=http: GET формы, затем POST логина с cookie-jar
    jar = CookieJar()
    opener = build_opener(HTTPCookieProcessor(jar))
    opener.open(urllib.request.Request(login_url, headers={"User-Agent": UA}),
                timeout=25).read(64 * 1024)
    fields = {_field_name(supplier.user_selector, "login"): supplier.login_user or "",
              _field_name(supplier.pass_selector, "password"): decrypt(supplier.login_secret or "")}
    req = urllib.request.Request(
        login_url, data=urllib.parse.urlencode(fields).encode(),
        headers={"User-Agent": UA, "Accept-Language": "ru-RU,ru;q=0.9",
                 "Content-Type": "application/x-www-form-urlencoded"},
    )
    opener.open(req, timeout=25).read(64 * 1024)
    return {c.name: c.value for c in jar}


MAX_PAGES = 15


def _page_url(url: str, n: int) -> str:
    sep = "&" if "?" in url else "?"
    return url if n == 1 else f"{url}{sep}page={n}"


def crawl_catalog(supplier, cookies, stop_at: str | None = None) -> dict[str, dict]:
    """Обходит страницы каталога поставщика (с пагинацией ?page=N) -> {артикул: {price, url}}."""
    found: dict[str, dict] = {}
    for base in (supplier.catalog_urls or "").splitlines():
        base = base.strip()
        if not base:
            continue
        for n in range(1, MAX_PAGES + 1):
            try:
                html, final = fetch_html(supplier, _page_url(base, n), cookies)
            except Exception:
                break
            new = 0
            for it in extract_listing(html, final):
                key = norm_sku(it["sku"])
                if key and key not in found:
                    found[key] = it
                    new += 1
            if not new or (stop_at and norm_sku(stop_at) in found):
                break
            time.sleep(1.0)
        if stop_at and norm_sku(stop_at) in found:
            break
    return found


def check_offer(supplier, offer, material, cookies, listing: dict | None = None) -> None:
    """Проверка оффера: поиск ссылки при необходимости, затем цены."""
    now = datetime.utcnow()
    try:
        article = (offer.article or "").strip() or (material.sku or "").strip()
        if not article and not (offer.url or "").strip():
            offer.status, offer.error, offer.checked_at = "error", "нет артикула", now
            return
        offer.error = None
        hit = (listing or {}).get(norm_sku(article)) if article else None
        if hit:
            offer.price, offer.status, offer.checked_at = round(float(hit["price"]), 2), "ok", now
            if hit.get("url"):
                offer.url = hit["url"][:1000]
            return
        if not (offer.url or "").strip():
            if not supplier.search_url:
                offer.status, offer.price, offer.checked_at = "not_found", None, now
                return
            search_url = build_search_url(supplier.search_url or "", article)
            html, final_url = fetch_html(supplier, search_url, cookies)
            link = find_product_link(html, final_url or search_url, article)
            if not link:
                offer.status, offer.price, offer.checked_at = "not_found", None, now
                return
            offer.url = link[:1000]
        html, _final_url = fetch_html(supplier, offer.url, cookies)
        price, _method = extract_price(
            html, supplier.price_selector or None, supplier.price_regex or None, sku=article or None)
        offer.checked_at = now
        if price is None or float(price) <= 0:
            offer.status, offer.price = "not_found", None
            return
        offer.price, offer.status, offer.error = round(float(price), 2), "ok", None
    except urllib.error.HTTPError as exc:
        offer.checked_at = datetime.utcnow()
        if exc.code in (404, 410):  # товар снят — в следующий раз ищем заново
            offer.status, offer.price, offer.url, offer.error = "not_found", None, None, None
        else:
            offer.status, offer.error = "error", f"HTTP {exc.code}"
    except Exception as exc:  # статус оффера вместо падения всего прогона
        offer.status, offer.error = "error", str(exc)[:255]
        offer.checked_at = datetime.utcnow()


def apply_prices(db, material) -> bool:
    """Применяет лучшую цену офферов к материалу и пишет историю."""
    rows = (
        db.query(MaterialOffer, Supplier)
        .join(Supplier, Supplier.id == MaterialOffer.supplier_id)
        .filter(MaterialOffer.material_id == material.id, Supplier.enabled.is_(True),
                MaterialOffer.status == "ok", MaterialOffer.price.isnot(None), MaterialOffer.price > 0)
        .all()
    )
    if not rows:
        return False
    company = db.query(CompanySettings).first()
    policy = (company.price_policy if company else None) or "min"
    def unit(o) -> float:  # цена за единицу материала (кабель в коробке — за метр)
        return float(o.price) / (o.pack_qty if o.pack_qty and o.pack_qty > 0 else 1.0)

    if policy == "priority":
        offer, _sup = min(rows, key=lambda r: (
            r[1].priority if r[1].priority is not None else 100, r[0].id))
    else:
        offer, _sup = min(rows, key=lambda r: (
            unit(r[0]), r[1].priority if r[1].priority is not None else 100, r[0].id))
    new = round(unit(offer), 2)
    old = float(material.price_standard or 0)
    if old > 0 and abs(new - old) <= old * 0.005:
        return False  # разница меньше 0.5% — шум
    k = new / old if old > 0 else 1.0
    budget, premium = material.price_budget or 0, material.price_premium or 0
    material.price_standard = new
    material.price_budget = round(budget * k, 2) if budget else round(new * 0.85, 2)
    material.price_premium = round(premium * k, 2) if premium else round(new * 1.3, 2)
    db.add(PriceHistory(material_id=material.id, supplier_id=offer.supplier_id,
                        old_price=old, new_price=new, source="auto"))
    return True


# Поставщики «из коробки». Пользователь может выключить, поправить или удалить их.
# Лансет — СКС и оптика: электрику у него не ищем
LANSET_BRANDS = "LANSET,NETLAN,NIKOMAX,REXANT,Cabeus,Hyperline,NTSS,Covline,Связьстройдеталь,TWT,LANMASTER"

PRESETS = [
    {"name": "НАГ", "site_url": "https://shop.nag.ru", "search_url": "",
     "catalog_urls": "\n".join(f"https://shop.nag.ru/catalog/00001.kommutatory/40213.fiksirovannye-kommutatory/{b}"
                               for b in ("snr", "huawei", "bdcom")),
     "fetch_mode": "http", "priority": 10, "brands": "SNR,Huawei,BDCOM"},
    {"name": "Лансет", "site_url": "https://lanset.ru", "search_url": "https://lanset.ru/search/?query={q}",
     "fetch_mode": "http", "priority": 20, "brands": LANSET_BRANDS},
    {"name": "Регард", "site_url": "https://www.regard.ru", "search_url": "https://www.regard.ru/catalog?search={q}",
     "fetch_mode": "http", "priority": 30, "brands": "Eltex,QTECH,D-Link,TP-Link,MikroTik,Keenetic,Hikvision"},
]


def seed_suppliers(db) -> None:
    """Один раз заводит поставщиков-пресеты, если список пуст."""
    if db.query(Supplier).first():
        return
    for p in PRESETS:
        db.add(Supplier(enabled=True, auth_type="none", **p))
    db.commit()


def link_seed_offers(db) -> int:
    """Привязывает позиции каталога из списка Лансет к поставщику «Лансет» по ссылке на товар (один раз)."""
    from app.services.catalog_seed_lanset import LANSET

    sup = db.query(Supplier).filter(Supplier.name == "Лансет").first()
    if not sup:
        return 0
    if not (sup.brands or "").strip():  # старые установки: ограничить Лансет брендами СКС
        sup.brands = LANSET_BRANDS
        allowed = {b.strip().lower() for b in LANSET_BRANDS.split(",")}
        seeded = {name for _f, _p, name, *_rest in LANSET}
        for offer in db.query(MaterialOffer).filter(MaterialOffer.supplier_id == sup.id, MaterialOffer.status != "ok").all():
            m = db.get(Material, offer.material_id)
            if m and m.name not in seeded and (m.brand or "").strip().lower() not in allowed:
                db.delete(offer)
        db.flush()
    have = {mid for (mid,) in db.query(MaterialOffer.material_id).filter(MaterialOffer.supplier_id == sup.id)}
    added = 0
    for _folder, _pt, name, brand, _unit, _price, url, pack in LANSET:
        m = db.query(Material).filter(Material.name == name).first()
        if not m or m.id in have:
            continue
        db.add(MaterialOffer(material_id=m.id, supplier_id=sup.id, url=url, pack_qty=pack, status="new"))
        have.add(m.id)
        added += 1
    db.commit()
    return added


NOT_FOUND_RETRY_DAYS = 30  # ненайденное у поставщика ищем заново не чаще раза в месяц


def ensure_offers(db, supplier) -> None:
    """Заводит офферы для материалов с артикулом (с фильтром по брендам поставщика)."""
    brands = {b.strip().lower() for b in (supplier.brands or "").split(",") if b.strip()}
    have = {mid for (mid,) in db.query(MaterialOffer.material_id).filter(MaterialOffer.supplier_id == supplier.id)}
    q = db.query(Material.id, Material.brand).filter(Material.sku.isnot(None), Material.sku != "")
    for mid, brand in q.all():
        if mid in have or (brands and (brand or "").strip().lower() not in brands):
            continue
        db.add(MaterialOffer(material_id=mid, supplier_id=supplier.id, status="new"))
    db.flush()


def run_sync(db, supplier_ids: list[int] | None = None, material_ids: list[int] | None = None) -> dict:
    """Полный прогон синхронизации; возвращает счётчики."""
    with sync_lock:
        return _run_sync(db, supplier_ids, material_ids)


def _run_sync(db, supplier_ids, material_ids) -> dict:
    checked = updated = not_found = errors = 0
    touched: set[int] = set()
    q = db.query(Supplier).filter(Supplier.enabled.is_(True))
    if supplier_ids:
        q = q.filter(Supplier.id.in_(supplier_ids))
    for supplier in q.order_by(Supplier.priority.asc(), Supplier.id.asc()).all():
        try:
            cookies = login(supplier)
        except Exception:
            logger.warning("Не удалось авторизоваться у поставщика %s", supplier.id)
            cookies = {}
        if not supplier.search_url and not (supplier.catalog_urls or "").strip():
            supplier.last_status = "не заданы адрес поиска или страницы каталога"
            continue
        if (supplier.fetch_mode or "http") == "browser" and not pricebot_alive():
            supplier.last_status = "браузерный модуль не запущен (docker compose --profile browser up -d)"
            continue
        ensure_offers(db, supplier)
        listing = crawl_catalog(supplier, cookies) if not material_ids else {}
        oq = db.query(MaterialOffer).filter(MaterialOffer.supplier_id == supplier.id)
        if material_ids:
            oq = oq.filter(MaterialOffer.material_id.in_(material_ids))
        else:
            stale = datetime.utcnow() - timedelta(days=NOT_FOUND_RETRY_DAYS)
            oq = oq.filter((MaterialOffer.status != "not_found") | (MaterialOffer.url.isnot(None))
                           | (MaterialOffer.checked_at.is_(None)) | (MaterialOffer.checked_at < stale))
        offers = oq.order_by(MaterialOffer.id.asc()).all()
        ok_n = nf_n = err_n = 0
        for i, offer in enumerate(offers):
            material = db.get(Material, offer.material_id)
            if not material:
                continue
            check_offer(supplier, offer, material, cookies, listing)
            checked += 1
            touched.add(offer.material_id)
            if offer.status == "ok":
                ok_n += 1
            elif offer.status == "not_found":
                nf_n += 1
                not_found += 1
            else:
                err_n += 1
                errors += 1
            if checked % 20 == 0:
                db.commit()
            if i < len(offers) - 1 and offer.checked_at and not (listing and norm_sku(
                    (offer.article or material.sku or "")) in listing):
                time.sleep(1.0)  # пауза между запросами к сайту
        supplier.last_run_at = datetime.utcnow()
        supplier.last_status = f"ok: {ok_n} цен, не найдено {nf_n}, ошибок {err_n}"[:255]
        db.commit()
    company = db.query(CompanySettings).first()
    if company:
        company.price_last_run_at = datetime.utcnow()
    for mid in sorted(touched):
        material = db.get(Material, mid)
        if material and apply_prices(db, material):
            updated += 1
    db.commit()
    return {"checked": checked, "updated": updated,
            "not_found": not_found, "errors": errors}


def _scheduler_loop() -> None:
    time.sleep(600)  # первый запуск через 10 минут после старта, далее раз в час
    while True:
        try:
            db = SessionLocal()
            try:
                company = db.query(CompanySettings).first()
                if company and company.price_auto_update:
                    last = company.price_last_run_at
                    days = company.price_update_days or 7
                    if last is None or datetime.utcnow() - last >= timedelta(days=days):
                        run_sync(db)
            finally:
                db.close()
        except Exception:
            logger.exception("Ошибка планировщика синхронизации цен")
        time.sleep(3600)


def start_scheduler() -> None:
    """Фоновый поток автообновления цен (если не отключён env)."""
    if os.environ.get("ALEX_DISABLE_PRICE_SYNC") == "1":
        return
    global _scheduler_thread
    if _scheduler_thread and _scheduler_thread.is_alive():
        return
    _scheduler_thread = threading.Thread(target=_scheduler_loop, name="price-sync", daemon=True)
    _scheduler_thread.start()
