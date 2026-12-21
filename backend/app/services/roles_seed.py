"""Готовые роли и перенос пользователей на роли из галочек (идемпотентно, при каждом старте)."""
import json

from sqlalchemy.orm import Session

from app.core.permissions import DEFAULT_ROLES, LEGACY_ROLE_KEY
from app.models.models import Role, User


def seed_roles(db: Session) -> None:
    by_key = {r.key: r for r in db.query(Role).filter(Role.key.isnot(None)).all()}
    for i, (key, (name, base, description, perms)) in enumerate(DEFAULT_ROLES.items()):
        if key in by_key:
            continue  # роль могли настроить под себя — не перезаписываем
        role = Role(
            key=key, name=name, base=base, description=description,
            permissions=json.dumps(sorted(perms)), disciplines="[]", sort_order=i,
        )
        db.add(role)
        db.flush()
        by_key[key] = role
    for user in db.query(User).filter(User.role_id.is_(None)).all():
        base = getattr(user.role, "value", user.role)
        user.role_id = by_key[LEGACY_ROLE_KEY.get(base, "installer")].id
