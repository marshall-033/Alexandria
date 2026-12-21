import pytest

from app.services.price_extract import (
    build_search_url,
    extract_price,
    find_product_link,
    parse_money,
)


@pytest.mark.parametrize("text,expected", [
    ("12 345,67 ₽", 12345.67),
    ("12\u00a0345 руб.", 12345.0),
    ("12,345.67", 12345.67),
    ("1 299", 1299.0),
    ("от 990 ₽", 990.0),
    ("12\u202f345,5", 12345.5),
    ("1,299", 1299.0),
    ("12,34", 12.34),
    ("1.299,50", 1299.5),
    ("1,234,567", 1234567.0),
])
def test_parse_money_variants(text, expected):
    assert parse_money(text) == expected


def test_parse_money_none_and_zero():
    assert parse_money("нет цены") is None
    assert parse_money("") is None
    assert parse_money("0 ₽") is None


def test_regex_override():
    html = '<div data-price="555">999 ₽</div><div class="price-current">111 ₽</div>'
    assert extract_price(html, selector=".price-current", regex=r'data-price="(\d+)"') == (555.0, "regex")


def test_selector_class():
    html = '<div class="price-current">Цена: 1 299 ₽</div>'
    assert extract_price(html, selector=".price-current") == (1299.0, "selector")


def test_selector_itemprop_content():
    html = '<span itemprop="price" content="4590.00">4 590 ₽</span>'
    assert extract_price(html, selector="[itemprop=price]") == (4590.0, "selector")


def test_selector_id_and_tag_class():
    html = '<span id="main">10</span><div class="price box">2 500 ₽</div>'
    assert extract_price(html, selector="#main") == (10.0, "selector")
    assert extract_price(html, selector="div.price") == (2500.0, "selector")


def test_jsonld_offers_dict():
    html = ('<script type="application/ld+json">'
            '{"@type":"Product","name":"X","offers":{"@type":"Offer","price":"1 990"}}'
            '</script>')
    assert extract_price(html) == (1990.0, "jsonld")


def test_jsonld_offers_list():
    html = ('<script type="application/ld+json">'
            '{"@type":"Product","offers":[{"price":500},{"price":"1 290.50"}]}'
            '</script>')
    assert extract_price(html) == (500.0, "jsonld")


def test_jsonld_graph_aggregate_low_price():
    html = ('<script type="application/ld+json">'
            '{"@graph":[{"@type":"WebPage"},{"@type":"Product","offers":'
            '{"@type":"AggregateOffer","lowPrice":7990}}]}'
            '</script>')
    assert extract_price(html) == (7990.0, "jsonld")


def test_jsonld_broken_skipped():
    html = ('<script type="application/ld+json">{broken</script>'
            '<script type="application/ld+json">{"@type":"Product","offers":{"price":42}}</script>')
    assert extract_price(html) == (42.0, "jsonld")


def test_itemprop_meta_attribute_orders():
    html1 = '<meta itemprop="price" content="3 100 ₽">'
    html2 = '<span content="3 100" itemprop="price"></span>'
    assert extract_price(html1) == (3100.0, "meta")
    assert extract_price(html2) == (3100.0, "meta")


def test_meta_og_price():
    html = '<meta property="og:price:amount" content="890.00">'
    assert extract_price(html) == (890.0, "meta")
    html2 = '<meta property="product:price:amount" content="1 200">'
    assert extract_price(html2) == (1200.0, "meta")


def test_embedded_json_price():
    html = '<script>var data = {"price": 1234.5};</script>'
    assert extract_price(html) == (1234.5, "json")


def test_embedded_json_other_keys():
    html = '<div data-json=\'{"currentPrice":"2 750"}\'></div>'
    assert extract_price(html) == (2750.0, "json")
    html2 = '<div data-json=\'{"finalPrice": "1 100,50"}\'></div>'
    assert extract_price(html2) == (1100.5, "json")


def test_text_fallback_rub():
    html = '<html><body><h1>Товар</h1><p>Цена: 7 990 ₽</p></body></html>'
    assert extract_price(html) == (7990.0, "text")


def test_text_fallback_ignores_scripts():
    html = '<script>var price = "1 ₽";</script><p>Стоимость 250 руб.</p>'
    assert extract_price(html) == (250.0, "text")


def test_nothing_found():
    assert extract_price("<html><body>Нет цены</body></html>") == (None, "none")


def test_find_product_link_relative_href():
    html = '<a href="/catalog/item/ABC-123">Товар</a>'
    assert find_product_link(html, "https://shop.example/cat/", "abc123") == \
        "https://shop.example/catalog/item/ABC-123"


def test_find_product_link_sku_only_in_text():
    html = ('<a href="javascript:void(0)">SKU 00-11</a>'
            '<a href="/p/999">Артикул 00 11</a>')
    assert find_product_link(html, "https://shop.example/", "00-11") == \
        "https://shop.example/p/999"


def test_find_product_link_skips_bad_schemes_and_no_match():
    html = '<a href="#sku1">sku1</a><a href="mailto:sku2@x">sku2</a>'
    assert find_product_link(html, "https://shop.example/", "sku1") is None
    assert find_product_link('<a href="/other">other</a>', "https://shop.example/", "sku9") is None


def test_build_search_url_with_placeholder():
    assert build_search_url("https://shop.example/search?text={q}&page=2", "кабель 3x2.5") == \
        "https://shop.example/search?text=%D0%BA%D0%B0%D0%B1%D0%B5%D0%BB%D1%8C+3x2.5&page=2"


def test_build_search_url_without_placeholder():
    assert build_search_url("https://shop.example/search", "abc") == \
        "https://shop.example/search?q=abc"
    assert build_search_url("https://shop.example/search?sort=1", "a b") == \
        "https://shop.example/search?sort=1&q=a+b"
