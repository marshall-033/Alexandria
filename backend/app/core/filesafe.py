from pathlib import Path


def safe_join(base: str | Path, *parts: str | int) -> Path:
    """Join path parts and ensure result stays under base (no traversal)."""
    cleaned: list[str] = []
    for p in parts:
        s = str(p)
        if not s or s in (".", "..") or "/" in s or "\\" in s or ".." in s:
            raise ValueError("Недопустимое имя файла")
        cleaned.append(s)
    root = Path(base).resolve()
    candidate = root.joinpath(*cleaned).resolve()
    try:
        candidate.relative_to(root)
    except ValueError as e:
        raise ValueError("Недопустимый путь к файлу") from e
    return candidate
