#!/usr/bin/env python3
"""Чистит вывод list_admin_regions.py: убирает спорные дубликаты (укр. версии Крыма/
Севастополя), добавляет slug (транслит) для каждого субъекта РФ.
"""
import json
import re
import sys

TRANS = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e", "ж": "zh",
    "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o",
    "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f", "х": "kh", "ц": "ts",
    "ч": "ch", "ш": "sh", "щ": "shch", "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu",
    "я": "ya",
}

DROP_ISO_PREFIX = ("UA-",)


def slugify(name: str) -> str:
    s = name.lower()
    out = []
    for ch in s:
        if ch in TRANS:
            out.append(TRANS[ch])
        elif ch.isalnum():
            out.append(ch)
        else:
            out.append("-")
    slug = re.sub(r"-+", "-", "".join(out)).strip("-")
    return slug


def main() -> None:
    src, dst = sys.argv[1], sys.argv[2]
    data = json.load(open(src, encoding="utf-8"))

    seen_names: dict[str, int] = {}
    for r in data:
        seen_names[r["name"]] = seen_names.get(r["name"], 0) + 1

    out = []
    for r in data:
        iso = r.get("iso3166_2") or ""
        if iso.startswith(DROP_ISO_PREFIX):
            continue
        slug = slugify(r["name"])
        r = {**r, "slug": slug}
        out.append(r)

    slugs = [r["slug"] for r in out]
    dupes = {s for s in slugs if slugs.count(s) > 1}
    if dupes:
        print(f"ВНИМАНИЕ: дублирующиеся slug: {dupes}", file=sys.stderr)

    out.sort(key=lambda r: r["name"])
    with open(dst, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(f"Итого субъектов: {len(out)} → {dst}")


if __name__ == "__main__":
    main()
