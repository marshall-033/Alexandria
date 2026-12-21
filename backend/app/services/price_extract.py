"""Универсальное извлечение цены товара из HTML и поиск ссылки товара."""

from __future__ import annotations

import html as _html
import json
import re
import urllib.parse

_SP = r"\s\u00a0\u2009\u202f"


def parse_money(text: str) -> float | None:
    """Разобрать денежную строку в число (None, если числа нет или <= 0)."""
    if not text:
        return None
    m = re.search(r"\d[\d" + _SP + r".,]*", str(text))
    if not m:
        return None
    s = re.sub(r"[" + _SP + r"]", "", m.group(0)).strip(".,")
    if not s:
        return None
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        if s.count(",") == 1:
            head, tail = s.split(",")
            s = head + "." + tail if len(tail) in (1, 2) else head + tail
        else:
            s = s.replace(",", "")
    elif s.count(".") > 1:
        parts = s.split(".")
        s = "".join(parts[:-1]) + "." + parts[-1] if len(parts[-1]) in (1, 2) else "".join(parts)
    try:
        val = float(s)
    except ValueError:
        return None
    return val if val > 0 else None


def _attrs(raw: str) -> dict[str, str]:
    """Атрибуты тега: имя в нижнем регистре -> значение."""
    out: dict[str, str] = {}
    pat = r"([\w:-]+)\s*=\s*(?:\"([^\"]*)\"|'([^']*)'|([^\s>]+))"
    for m in re.finditer(pat, raw):
        val = m.group(2) if m.group(2) is not None else (
            m.group(3) if m.group(3) is not None else m.group(4))
        out[m.group(1).lower()] = _html.unescape(val or "")
    return out


def _parse_selector(sel: str):
    s = sel.strip()
    m = re.match(r"^([a-zA-Z][\w-]*)?\[([\w:-]+)\s*=\s*[\"']?([^\]\"']+)[\"']?\]$", s)
    if m:
        return m.group(1), ("attr", m.group(2).lower(), m.group(3).strip().lower())
    m = re.match(r"^#([\w-]+)$", s)
    if m:
        return None, ("id", m.group(1))
    m = re.match(r"^([a-zA-Z][\w-]*)?\.([\w-]+)$", s)
    if m:
        return m.group(1), ("class", m.group(2))
    return None, None


def _matches(tag: str, attrs: dict[str, str], tag_req, cond) -> bool:
    if tag_req and tag.lower() != tag_req.lower():
        return False
    if cond[0] == "id":
        return attrs.get("id") == cond[1]
    if cond[0] == "class":
        return cond[1] in attrs.get("class", "").split()
    return attrs.get(cond[1], "").strip().lower() == cond[2]


def _extract_selector(src: str, selector: str) -> float | None:
    """Простой CSS-селектор (#id, .class, tag.class, [attr=value])."""
    tag_req, cond = _parse_selector(selector)
    if cond is None:
        return None
    for m in re.finditer(r"<([a-zA-Z][\w:-]*)([^>]*)>", src):
        tag = m.group(1)
        attrs = _attrs(m.group(2))
        if not _matches(tag, attrs, tag_req, cond):
            continue
        if "content" in attrs:
            price = parse_money(attrs["content"])
        elif tag.lower() in {"meta", "link", "img", "input", "br", "hr"}:
            price = None
        else:
            close = re.search(r"</" + re.escape(tag) + r"\s*>", src[m.end():], re.I)
            end = m.end() + (close.start() if close else len(src) - m.end())
            inner = re.sub(r"<[^>]+>", " ", src[m.end():end])
            price = parse_money(_html.unescape(inner))
        if price is not None:
            return price
    return None


def _iter_ld(obj):
    if isinstance(obj, dict):
        yield obj
        for val in obj.values():
            yield from _iter_ld(val)
    elif isinstance(obj, list):
        for val in obj:
            yield from _iter_ld(val)


def _is_product(t) -> bool:
    if isinstance(t, list):
        return any(_is_product(x) for x in t)
    return isinstance(t, str) and "product" in t.lower()


def extract_price(html: str, selector: str | None = None,
                  regex: str | None = None, sku: str | None = None) -> tuple[float | None, str]:
    """Извлечь цену из HTML: regex, selector, JSON-LD, meta, JSON, текст."""
    if regex:
        m = re.search(regex, html, re.S | re.I)
        if m:
            raw = m.group(1) if m.lastindex else m.group(0)
            price = parse_money(raw)
            if price is not None:
                return price, "regex"
    if selector:
        price = _extract_selector(html, selector)
        if price is not None:
            return price, "selector"
    ld_pat = r'<script[^>]*type\s*=\s*["\']application/ld\+json["\'][^>]*>(.*?)</script>'
    # Сначала товар с нужным артикулом (на странице бывают «похожие товары»), затем любой
    needle = _norm_sku(sku or "")
    products = []
    for m in re.finditer(ld_pat, html, re.S | re.I):
        try:
            data = json.loads(m.group(1).strip())
        except Exception:
            continue
        products += [o for o in _iter_ld(data) if _is_product(o.get("@type"))]
    if needle:
        products.sort(key=lambda o: needle not in _norm_sku(f"{o.get('sku') or ''} {o.get('mpn') or ''} {o.get('name') or ''}"))
    for obj in products:
        offers = obj.get("offers")
        for off in offers if isinstance(offers, list) else [offers]:
            if not isinstance(off, dict):
                continue
            for key in ("price", "lowPrice"):
                if off.get(key) is not None:
                    price = parse_money(str(off[key]))
                    if price is not None:
                        return price, "jsonld"
    for m in re.finditer(r"<[^>]+>", html):
        attrs = _attrs(m.group(0))
        if attrs.get("itemprop", "").lower() == "price" and "content" in attrs:
            price = parse_money(attrs["content"])
            if price is not None:
                return price, "meta"
        prop = attrs.get("property", "").lower()
        if prop in ("product:price:amount", "og:price:amount") and "content" in attrs:
            price = parse_money(attrs["content"])
            if price is not None:
                return price, "meta"
    json_pat = r'"(?:price|priceValue|currentPrice|finalPrice)"\s*:\s*"?([0-9][0-9 .,]*)"?'
    for m in re.finditer(json_pat, html, re.I):
        price = parse_money(m.group(1))
        if price is not None:
            return price, "json"
    text = re.sub(r"<(script|style)\b[^>]*>.*?</\1\s*>", " ", html, flags=re.S | re.I)
    text = _html.unescape(re.sub(r"<[^>]+>", " ", text))
    m = re.search(r"(\d[\d" + _SP + r"]*(?:[.,]\d{1,2})?)\s*(?:₽|руб|р\.)", text, re.I)
    if m:
        price = parse_money(m.group(1))
        if price is not None:
            return price, "text"
    return None, "none"


def _norm_sku(value: str) -> str:
    return re.sub(r"[" + _SP + r"_\-/]+", "", value).upper()


def find_product_link(html: str, base_url: str, sku: str) -> str | None:
    """Найти на странице результатов ссылку товара по SKU."""
    needle = _norm_sku(sku)
    if not needle:
        return None
    # Точное совпадение артикула (MES2324, а не MES2324B) — в приоритете
    exact = re.compile(r"(?<![A-Za-z0-9])" + re.escape(sku.strip()) + r"(?![A-Za-z0-9])", re.I)
    loose = None
    for m in re.finditer(r"<a\b([^>]*)>(.*?)</a>", html, re.S | re.I):
        attrs = _attrs(m.group(1))
        href = attrs.get("href")
        if not href:
            continue
        if href.strip().lower().startswith(("#", "javascript:", "mailto:", "tel:")):
            continue
        # ссылки на саму страницу поиска (хлебные крошки, «все результаты») — не товар
        if urllib.parse.urlparse(urllib.parse.urljoin(base_url, href.strip())).path == urllib.parse.urlparse(base_url).path:
            continue
        text = _html.unescape(re.sub(r"<[^>]+>", " ", m.group(2)))
        if needle in _norm_sku(text) or needle in _norm_sku(href):
            url = urllib.parse.urljoin(base_url, href.strip())
            if exact.search(text) or exact.search(urllib.parse.unquote(href)):
                return url
            loose = loose or url
    return loose


def build_search_url(template: str, query: str) -> str:
    """Подставить запрос в шаблон URL поиска."""
    quoted = urllib.parse.quote_plus(query)
    if "{q}" in template:
        return template.replace("{q}", quoted)
    sep = "&" if "?" in template else "?"
    return template + sep + "q=" + quoted


def extract_listing(html: str, base_url: str = "") -> list[dict]:
    """Товары со страницы каталога (JSON-LD Product/ItemList): [{sku, name, price, url}]."""
    ld_pat = r'<script[^>]*type\s*=\s*["\']application/ld\+json["\'][^>]*>(.*?)</script>'
    out: list[dict] = []
    for m in re.finditer(ld_pat, html, re.S | re.I):
        try:
            data = json.loads(m.group(1).strip())
        except Exception:
            continue
        for obj in _iter_ld(data):
            if not _is_product(obj.get("@type")):
                continue
            sku = str(obj.get("sku") or obj.get("mpn") or "").strip()
            offers = obj.get("offers")
            price = None
            for off in offers if isinstance(offers, list) else [offers]:
                if isinstance(off, dict):
                    price = parse_money(str(off.get("price") or off.get("lowPrice") or ""))
                    if price:
                        break
            if sku and price:
                url = str(obj.get("url") or "")
                out.append({"sku": sku, "name": str(obj.get("name") or ""), "price": price,
                            "url": urllib.parse.urljoin(base_url, url) if url else ""})
    return out


def norm_sku(value: str) -> str:
    """Артикул для сравнения: без пробелов, дефисов, слэшей, в верхнем регистре."""
    return _norm_sku(value or "")
