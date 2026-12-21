from datetime import datetime, timedelta
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from passlib.context import CryptContext
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.permissions import has_perm, user_disciplines
from app.models.models import CompanySettings, ProjectAccess, User, UserRole

# Пока must_change_password — только эти пути (и OPTIONS обрабатывается отдельно).
_PASSWORD_CHANGE_ALLOW = (
    "/api/auth/me",
    "/api/auth/change-password",
    "/api/auth/set-password",
    "/api/auth/login",
    "/api/health",
    "/api/branding",
    "/api/onboarding",
    "/api/region-catalog",
)

# Режим техобслуживания: те же пути остаются доступны всем — логин, смена
# пароля, диагностика — чтобы у админа всегда был путь обратно в систему.
# /api/maintenance/* сюда не входит: доступ туда и так даёт has_perm ниже.
_MAINTENANCE_ALLOW = _PASSWORD_CHANGE_ALLOW

# Пароли: hash + salt + bcrypt («медленная мясорубка»).
# Salt — случайная приправа к каждому паролю → одинаковые пароли дают разный хеш,
# готовые таблицы (rainbow) бесполезны. Bcrypt специально медленный (~100 мс),
# перебор миллиардов вариантов непрактичен. В БД только «фарш», не plaintext.
pwd_context = CryptContext(
    schemes=["bcrypt"],
    deprecated="auto",
    bcrypt__rounds=12,
)
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")

ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_HOURS = 12

# Документы, доступные сотруднику (расширенное КП + схемы)
EMPLOYEE_DOC_TYPES = frozenset({
    "photo_report",
    "panel_scheme",
    "panel_scheme_weak",
    "junction_scheme",
    "cable_journal",
    "gost_set",
    "gost_set_ss",
})


def hash_password(password: str) -> str:
    """Salted bcrypt hash (необратимый). Не логировать password."""
    return pwd_context.hash(password)


def verify_password(plain: str, hashed: str) -> bool:
    """Сравнение только с bcrypt-хешем из БД; plaintext не сохраняется."""
    return pwd_context.verify(plain, hashed)


def create_access_token(
    user_id: int,
    username: str,
    role: str,
    *,
    pending_2fa: bool = False,
    hours: float | None = None,
) -> str:
    ttl = hours if hours is not None else (0.083 if pending_2fa else ACCESS_TOKEN_EXPIRE_HOURS)
    expire = datetime.utcnow() + timedelta(hours=ttl)
    payload: dict = {"sub": str(user_id), "username": username, "role": role, "exp": expire}
    if pending_2fa:
        payload["pending_2fa"] = True
    return jwt.encode(payload, settings.secret_key, algorithm=ALGORITHM)


def get_current_user(
    request: Request,
    token: Annotated[str, Depends(oauth2_scheme)],
    db: Annotated[Session, Depends(get_db)],
) -> User:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Не авторизован",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=[ALGORITHM])
        if payload.get("pending_2fa"):
            raise credentials_exception
        user_id = int(payload.get("sub", 0))
    except (JWTError, ValueError):
        raise credentials_exception

    user = db.get(User, user_id)
    if not user or not user.is_active:
        raise credentials_exception

    if getattr(user, "must_change_password", False):
        path = request.url.path
        allowed = any(path == p or path.startswith(p + "/") for p in _PASSWORD_CHANGE_ALLOW)
        if not allowed:
            raise HTTPException(
                status_code=403,
                detail="Сначала смените пароль",
                headers={"X-Must-Change-Password": "1"},
            )

    company = db.query(CompanySettings).first()
    if company and company.maintenance_mode and not has_perm(user, "system.updates"):
        path = request.url.path
        allowed = any(path == p or path.startswith(p + "/") for p in _MAINTENANCE_ALLOW)
        if not allowed:
            raise HTTPException(
                status_code=503,
                detail="Система на техобслуживании",
                headers={"X-Maintenance-Mode": "1"},
            )
    return user


def decode_token_payload(token: str) -> dict:
    return jwt.decode(token, settings.secret_key, algorithms=[ALGORITHM])


def user_from_token(token: str, db: Session) -> User | None:
    """Для WebSocket — без Depends."""
    try:
        payload = decode_token_payload(token)
        if payload.get("pending_2fa"):
            return None
        user_id = int(payload.get("sub", 0))
    except (JWTError, ValueError):
        return None
    user = db.get(User, user_id)
    if not user or not user.is_active:
        return None
    return user


def require_perm(*perms: str):
    """Зависимость FastAPI: у пользователя есть хотя бы одно из прав."""

    def dep(user: Annotated[User, Depends(get_current_user)]) -> User:
        if not any(has_perm(user, p) for p in perms):
            raise HTTPException(status_code=403, detail="Недостаточно прав для этого действия")
        return user

    return dep


def Perm(*perms: str):
    """Аннотация для эндпоинта: `user: Perm("projects.edit")`."""
    return Annotated[User, Depends(require_perm(*perms))]


# Старые имена — для совместимости; новые эндпоинты используют Perm(...)
def require_admin(user: Annotated[User, Depends(get_current_user)]) -> User:
    if not has_perm(user, "users.manage"):
        raise HTTPException(status_code=403, detail="Только для директора")
    return user


def require_manager(user: Annotated[User, Depends(get_current_user)]) -> User:
    if not has_perm(user, "projects.assign"):
        raise HTTPException(status_code=403, detail="Недостаточно прав")
    return user


def require_writable(user: Annotated[User, Depends(get_current_user)]) -> User:
    if not has_perm(user, "projects.edit"):
        raise HTTPException(status_code=403, detail="Недостаточно прав для изменений")
    return user


def is_employee(user: User) -> bool:
    """«Ограниченный» пользователь: без цен и коммерческих данных (раньше — роль «сотрудник»)."""
    return not has_perm(user, "projects.prices")


def employee_project_ids(db: Session, user_id: int) -> list[int]:
    rows = db.query(ProjectAccess.project_id).filter(ProjectAccess.user_id == user_id).all()
    return [r[0] for r in rows]


def visible_project_ids(db: Session, user: User) -> list[int] | None:
    """Объекты, которые видит пользователь; None — все (с учётом направления — см. project_filter)."""
    from app.models.models import Project

    disciplines = user_disciplines(user)
    if has_perm(user, "projects.view_all") and not disciplines:
        return None
    q = db.query(Project.id)
    if disciplines:
        q = q.filter(Project.discipline.in_(disciplines))
    if not has_perm(user, "projects.view_all"):
        from sqlalchemy import or_

        q = q.filter(
            or_(
                Project.id.in_(db.query(ProjectAccess.project_id).filter(ProjectAccess.user_id == user.id)),
                Project.manager_id == user.id,
            )
        )
    return [r[0] for r in q.all()]


def ensure_project_access(db: Session, user: User, project_id: int) -> None:
    ids = visible_project_ids(db, user)
    if ids is not None and project_id not in ids:
        raise HTTPException(status_code=403, detail="Нет доступа к этому объекту")


def strip_client_for_employee(client) -> dict | None:
    if client is None:
        return None
    return {
        "id": client.id,
        "name": client.name,
        "phone": client.phone,
        "email": None,
        "address": client.address,
        "notes": None,
        "created_at": client.created_at,
        "pdn_consent": bool(getattr(client, "pdn_consent", False)),
        "marketing_consent": False,
        "publish_consent": False,
        "pdn_consent_at": getattr(client, "pdn_consent_at", None),
        "marketing_consent_at": None,
        "publish_consent_at": None,
    }


CurrentUser = Annotated[User, Depends(get_current_user)]
AdminUser = Annotated[User, Depends(require_admin)]
ManagerUser = Annotated[User, Depends(require_manager)]
WritableUser = Annotated[User, Depends(require_writable)]
