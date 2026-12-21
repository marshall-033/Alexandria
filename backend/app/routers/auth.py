import hashlib
import json
import secrets
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.core.auth import (
    Perm,
    AdminUser,
    CurrentUser,
    ManagerUser,
    create_access_token,
    hash_password,
    verify_password,
)
from app.core.database import get_db
from app.core.passwords import password_policy_hint, validate_password
from app.core.rate_limit import login_ip_limiter, login_limiter, login_lockout, qr_login_ip_limiter, qr_login_limiter
from app.models.models import CompanySettings, Project, ProjectAccess, Role, User, UserQrToken, UserRole
from app.core.permissions import ALL_PERMISSIONS, LEGACY_ROLE_KEY, PERMISSION_GROUPS, parse_list, user_permissions
from app.routers.realtime import notify
from fastapi import Request

router = APIRouter(prefix="/auth", tags=["auth"])


def _apply_password_expiry(db: Session, user: User) -> bool:
    company = db.query(CompanySettings).first()
    days = (company.password_max_age_days if company else None) or 0
    if (
        days > 0
        and user.password_changed_at
        and datetime.utcnow() - user.password_changed_at > timedelta(days=days)
        and not user.must_change_password
    ):
        user.must_change_password = True
        db.commit()
        return True
    if user.password_changed_at is None:
        user.password_changed_at = datetime.utcnow()
        db.commit()
    return False


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    username: str
    full_name: str | None = None
    phone: str | None = None
    email: str | None = None
    avatar_url: str | None = None
    role: UserRole
    role_id: int | None = None
    role_name: str = ""
    permissions: list[str] = []
    disciplines: list[str] = []
    is_active: bool
    must_change_password: bool = False
    password_expired: bool = False
    password_changed_at: datetime | None = None
    pdn_consent: bool = False
    marketing_consent: bool = False
    maintenance_mode: bool = False
    tour_completed: bool = False


class ChangePasswordIn(BaseModel):
    current_password: str
    new_password: str


class MeUpdate(BaseModel):
    full_name: str | None = None
    phone: str | None = None
    email: str | None = None


class UserCreate(BaseModel):
    username: str
    password: str
    full_name: str | None = None
    phone: str | None = None
    email: str | None = None
    role: UserRole = UserRole.manager
    role_id: int | None = None  # роль из галочек; если задана — главнее поля role
    pdn_consent: bool = True
    marketing_consent: bool = False


class UserUpdate(BaseModel):
    full_name: str | None = None
    phone: str | None = None
    email: str | None = None
    password: str | None = None
    role: UserRole | None = None
    role_id: int | None = None
    is_active: bool | None = None
    marketing_consent: bool | None = None


class PublicProfileOut(BaseModel):
    id: int
    username: str
    full_name: str | None = None
    phone: str | None = None
    email: str | None = None
    avatar_url: str | None = None
    role: UserRole
    is_active: bool


class QrTokenCreateOut(BaseModel):
    token: str
    expires_at: datetime


class QrLoginIn(BaseModel):
    token: str
    phone: str | None = None


class SetPasswordIn(BaseModel):
    new_password: str
    confirm_password: str


class PromoteManagerIn(BaseModel):
    """Повышение сотрудника → менеджер (только директор)."""
    assign_projects: bool = True  # назначить менеджером на объекты, куда был допущен


class PromoteProjectOut(BaseModel):
    id: int
    name: str
    address: str | None = None


class PromotePreviewOut(BaseModel):
    user: UserOut
    projects: list[PromoteProjectOut]


class PromoteManagerOut(BaseModel):
    user: UserOut
    projects_assigned: int
    access_cleared: int
    project_names: list[str] = []


@router.post("/login", response_model=TokenOut)
def login(
    request: Request,
    form: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
):
    ip = request.client.host if request.client else "unknown"
    lock_key = f"{form.username.lower()}:{ip}"
    if login_lockout.is_locked(lock_key):
        sec = login_lockout.remaining_sec(lock_key)
        raise HTTPException(429, f"Слишком много неудачных попыток. Подождите {sec} сек.")
    if not login_ip_limiter.allow(f"loginip:{ip}"):
        raise HTTPException(429, "Слишком много попыток с этого адреса. Подождите минуту.")
    if not login_limiter.allow(f"login:{ip}:{form.username}"):
        raise HTTPException(429, "Слишком много попыток входа. Подождите минуту.")
    user = db.query(User).filter(User.username == form.username).first()
    if not user or not verify_password(form.password, user.password_hash):
        login_lockout.record_failure(lock_key)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Неверный логин или пароль")
    if not user.is_active:
        raise HTTPException(403, detail="Пользователь отключён")
    login_lockout.clear(lock_key)
    _apply_password_expiry(db, user)
    token = create_access_token(user.id, user.username, user.role.value)
    return TokenOut(access_token=token)


@router.get("/me", response_model=UserOut)
def me(user: CurrentUser, db: Session = Depends(get_db)):
    company = db.query(CompanySettings).first()
    _apply_password_expiry(db, user)
    out = UserOut.model_validate(user)
    out.maintenance_mode = bool(company and company.maintenance_mode)
    days = (company.password_max_age_days if company else None) or 0
    out.password_expired = bool(
        days > 0
        and user.password_changed_at
        and datetime.utcnow() - user.password_changed_at > timedelta(days=days)
    )
    return out


@router.patch("/me", response_model=UserOut)
def update_me(data: MeUpdate, user: CurrentUser, db: Session = Depends(get_db)):
    if data.full_name is not None:
        user.full_name = data.full_name.strip() or None
    if data.phone is not None:
        user.phone = data.phone.strip() or None
    if data.email is not None:
        email = data.email.strip() or None
        if email and "@" not in email:
            raise HTTPException(400, "Некорректный email")
        user.email = email
    db.commit()
    db.refresh(user)
    return user


@router.post("/me/tour-complete", response_model=UserOut)
def complete_tour(user: CurrentUser, db: Session = Depends(get_db)):
    if user.tour_completed_at is None:
        user.tour_completed_at = datetime.utcnow()
        db.commit()
        db.refresh(user)
    return user


@router.post("/me/avatar", response_model=UserOut)
async def upload_my_avatar(
    user: CurrentUser,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    from pathlib import Path
    import uuid

    from app.core.config import settings
    from app.core.imagesafe import save_safe_image

    raw = await file.read()
    dir_path = Path(settings.upload_dir) / "avatars" / str(user.id)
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

    # удалить предыдущий файл, если был
    if user.avatar_filename and user.avatar_filename != final_name:
        old = dir_path / user.avatar_filename
        if old.exists() and old.is_file():
            old.unlink(missing_ok=True)

    user.avatar_filename = final_name
    db.commit()
    db.refresh(user)
    return user


@router.delete("/me/avatar", response_model=UserOut)
def delete_my_avatar(user: CurrentUser, db: Session = Depends(get_db)):
    from pathlib import Path

    from app.core.config import settings

    if user.avatar_filename:
        path = Path(settings.upload_dir) / "avatars" / str(user.id) / user.avatar_filename
        if path.exists() and path.is_file():
            path.unlink(missing_ok=True)
        user.avatar_filename = None
        db.commit()
        db.refresh(user)
    return user


@router.get("/users/{user_id}/profile", response_model=PublicProfileOut)
def get_public_profile(user_id: int, _: CurrentUser, db: Session = Depends(get_db)):
    u = db.get(User, user_id)
    if not u or not u.is_active:
        raise HTTPException(404, "Пользователь не найден")
    return PublicProfileOut(
        id=u.id,
        username=u.username,
        full_name=u.full_name,
        phone=u.phone,
        email=u.email,
        avatar_url=u.avatar_url,
        role=u.role,
        is_active=u.is_active,
    )


@router.post("/change-password", response_model=UserOut)
def change_password(data: ChangePasswordIn, user: CurrentUser, db: Session = Depends(get_db)):
    if not verify_password(data.current_password, user.password_hash):
        raise HTTPException(400, "Неверный текущий пароль")
    try:
        validate_password(data.new_password)
    except ValueError as e:
        raise HTTPException(400, f"{e}. {password_policy_hint()}") from e
    if verify_password(data.new_password, user.password_hash):
        raise HTTPException(400, "Новый пароль должен отличаться от текущего")
    user.password_hash = hash_password(data.new_password)
    user.password_changed_at = datetime.utcnow()
    user.must_change_password = False
    db.commit()
    db.refresh(user)
    return user


def _guard_target(actor: User, target: User) -> None:
    """Нельзя управлять сотрудником, у которого прав больше, чем у вас (сисадмин не трогает директора)."""
    if actor.id != target.id and not set(user_permissions(target)) <= set(user_permissions(actor)):
        raise HTTPException(403, "У этого сотрудника больше прав, чем у вас — изменить его может директор")


def _apply_role(db: Session, actor: User, user: User, role_id: int | None) -> None:
    """Назначить роль из галочек: выдать можно только роль, все права которой есть у самого назначающего."""
    if role_id is None:
        if user.role_id is None:
            seed = db.query(Role).filter(Role.key == LEGACY_ROLE_KEY.get(getattr(user.role, "value", user.role))).first()
            if seed:
                user.role_id, user.role_ref = seed.id, seed
        return
    role = db.get(Role, role_id)
    if not role:
        raise HTTPException(404, "Роль не найдена")
    if not set(parse_list(role.permissions)) <= set(user_permissions(actor)) and role.key != "director" or (
        role.key == "director" and user_permissions(actor) != ALL_PERMISSIONS
    ):
        raise HTTPException(403, "Нельзя выдать роль с правами, которых нет у вас")
    user.role_id, user.role_ref = role.id, role
    user.role = UserRole(role.base) if role.base in ("admin", "manager", "employee") else UserRole.manager
    user._perm_cache = None


class RoleOut(BaseModel):
    id: int
    key: str | None = None
    name: str
    description: str | None = None
    base: str
    permissions: list[str]
    disciplines: list[str]
    users_count: int = 0
    builtin: bool = False


class RoleIn(BaseModel):
    name: str
    description: str | None = None
    base: str = "manager"
    permissions: list[str] = []
    disciplines: list[str] = []


class PermissionCatalogOut(BaseModel):
    groups: list[dict]
    disciplines: list[dict]
    bases: list[dict]


def _role_out(db: Session, r: Role) -> RoleOut:
    return RoleOut(
        id=r.id, key=r.key, name=r.name, description=r.description, base=r.base,
        permissions=sorted(ALL_PERMISSIONS) if r.key == "director" else parse_list(r.permissions),
        disciplines=parse_list(r.disciplines),
        users_count=db.query(User).filter(User.role_id == r.id).count(),
        builtin=r.key is not None,
    )


@router.get("/permissions", response_model=PermissionCatalogOut)
def permission_catalog(_: Perm("users.manage", "roles.manage")):
    return PermissionCatalogOut(
        groups=[{"name": g, "items": [{"id": p, "label": label} for p, label in items]} for g, items in PERMISSION_GROUPS],
        disciplines=[{"id": "power", "label": "Электромонтаж"}, {"id": "network", "label": "Сетевая инфраструктура"}],
        bases=[
            {"id": "admin", "label": "Как директор (видит всех в чатах и задачах)"},
            {"id": "manager", "label": "Как менеджер (офис)"},
            {"id": "employee", "label": "Как монтажник (бригада)"},
        ],
    )


@router.get("/roles", response_model=list[RoleOut])
def list_roles(_: Perm("users.manage", "roles.manage"), db: Session = Depends(get_db)):
    return [_role_out(db, r) for r in db.query(Role).order_by(Role.sort_order, Role.name).all()]


def _clean_role(data: RoleIn, actor: User) -> tuple[list[str], list[str], str]:
    perms = sorted({p for p in data.permissions if p in ALL_PERMISSIONS})
    if not set(perms) <= set(user_permissions(actor)):
        raise HTTPException(403, "Нельзя выдать роли права, которых нет у вас")
    disciplines = sorted({d for d in data.disciplines if d in ("power", "network")})
    base = data.base if data.base in ("admin", "manager", "employee") else "manager"
    if not data.name.strip():
        raise HTTPException(400, "Укажите название роли")
    return perms, disciplines, base


@router.post("/roles", response_model=RoleOut, status_code=201)
def create_role(data: RoleIn, actor: Perm("roles.manage"), db: Session = Depends(get_db)):
    perms, disciplines, base = _clean_role(data, actor)
    last = db.query(Role).count()
    r = Role(
        name=data.name.strip(), description=(data.description or "").strip() or None, base=base,
        permissions=json.dumps(perms), disciplines=json.dumps(disciplines), sort_order=last + 1,
    )
    db.add(r)
    db.commit()
    db.refresh(r)
    return _role_out(db, r)


@router.put("/roles/{role_id}", response_model=RoleOut)
def update_role(role_id: int, data: RoleIn, actor: Perm("roles.manage"), db: Session = Depends(get_db)):
    r = db.get(Role, role_id)
    if not r:
        raise HTTPException(404, "Роль не найдена")
    if r.key == "director":
        raise HTTPException(400, "Роль «Директор» всегда со всеми правами — её не меняют")
    if actor.role_id == r.id:
        raise HTTPException(400, "Свою собственную роль менять нельзя — попросите директора")
    perms, disciplines, base = _clean_role(data, actor)
    r.name, r.description, r.base = data.name.strip(), (data.description or "").strip() or None, base
    r.permissions, r.disciplines = json.dumps(perms), json.dumps(disciplines)
    for u in db.query(User).filter(User.role_id == r.id).all():
        u.role = UserRole(base)
    db.commit()
    db.refresh(r)
    notify("users")
    return _role_out(db, r)


@router.delete("/roles/{role_id}", status_code=204)
def delete_role(role_id: int, actor: Perm("roles.manage"), db: Session = Depends(get_db)):
    r = db.get(Role, role_id)
    if not r:
        raise HTTPException(404, "Роль не найдена")
    if r.key == "director":
        raise HTTPException(400, "Роль «Директор» удалить нельзя")
    if db.query(User).filter(User.role_id == r.id).count():
        raise HTTPException(400, "Роль назначена сотрудникам — сначала смените им роль")
    db.delete(r)
    db.commit()


@router.get("/users", response_model=list[UserOut])
def list_users(_: Perm("users.manage"), db: Session = Depends(get_db)):
    return db.query(User).order_by(User.username).all()


@router.get("/employees", response_model=list[UserOut])
def list_employees(_: Perm("projects.assign"), db: Session = Depends(get_db)):
    """Список сотрудников для выдачи доступа к объектам."""
    return (
        db.query(User)
        .filter(User.role == UserRole.employee, User.is_active.is_(True))
        .order_by(User.full_name, User.username)
        .all()
    )


@router.get("/managers", response_model=list[UserOut])
def list_managers(_: Perm("projects.assign"), db: Session = Depends(get_db)):
    """Кто может отвечать за объект: роли с правом изменять расчёт."""
    rows = (
        db.query(User)
        .filter(User.role.in_([UserRole.manager, UserRole.admin]), User.is_active.is_(True))
        .order_by(User.full_name, User.username)
        .all()
    )
    return [u for u in rows if "projects.edit" in user_permissions(u)]


@router.post("/users", response_model=UserOut, status_code=201)
def create_user(data: UserCreate, actor: Perm("users.manage"), db: Session = Depends(get_db)):
    if db.query(User).filter(User.username == data.username).first():
        raise HTTPException(400, "Логин уже занят")
    try:
        validate_password(data.password)
    except ValueError as e:
        raise HTTPException(400, f"{e}. {password_policy_hint()}") from e
    user = User(
        username=data.username,
        password_hash=hash_password(data.password),
        password_changed_at=datetime.utcnow(),
        full_name=data.full_name,
        phone=data.phone,
        email=data.email,
        role=data.role,
        pdn_consent=True,
        marketing_consent=bool(data.marketing_consent),
    )
    _apply_role(db, actor, user, data.role_id)
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@router.put("/users/{user_id}", response_model=UserOut)
def update_user(user_id: int, data: UserUpdate, actor: Perm("users.manage"), db: Session = Depends(get_db)):
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(404, "Пользователь не найден")
    _guard_target(actor, user)
    if data.full_name is not None:
        user.full_name = data.full_name
    if data.phone is not None:
        user.phone = data.phone
    if data.email is not None:
        email = data.email.strip() if data.email else None
        if email and "@" not in email:
            raise HTTPException(400, "Некорректный email")
        user.email = email or None
    if data.role_id is not None:
        if user.id == actor.id and data.role_id != user.role_id:
            raise HTTPException(400, "Свою роль поменять нельзя — попросите директора")
        _apply_role(db, actor, user, data.role_id)
    elif data.role is not None and data.role != user.role:
        # employee → manager только через процедуру повышения
        if user.role == UserRole.employee and data.role == UserRole.manager:
            raise HTTPException(
                400,
                "Для повышения сотрудника до менеджера используйте процедуру «Сделать менеджером»",
            )
        user.role = data.role
    if data.is_active is not None:
        user.is_active = data.is_active
    if data.marketing_consent is not None:
        user.marketing_consent = bool(data.marketing_consent)
    if data.password:
        try:
            validate_password(data.password)
        except ValueError as e:
            raise HTTPException(400, f"{e}. {password_policy_hint()}") from e
        user.password_hash = hash_password(data.password)
        user.password_changed_at = datetime.utcnow()
        user.must_change_password = False
    db.commit()
    db.refresh(user)
    return user


@router.post("/users/{user_id}/qr-token", response_model=QrTokenCreateOut)
def create_qr_token(user_id: int, _: Perm("users.manage"), db: Session = Depends(get_db)):
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(404, "Пользователь не найден")
    _guard_target(_, user)
    if not user.is_active:
        raise HTTPException(400, "Пользователь отключён")

    token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    expires_at = datetime.utcnow() + timedelta(minutes=15)

    # QR — только вход, пароль сотрудника не трогаем (остаётся выданный при регистрации)
    db.query(UserQrToken).filter(UserQrToken.user_id == user_id, UserQrToken.used_at.is_(None)).update(
        {UserQrToken.used_at: datetime.utcnow()}
    )
    db.add(
        UserQrToken(
            token_hash=token_hash,
            user_id=user_id,
            created_by_id=_.id,
            expires_at=expires_at,
        )
    )
    db.commit()
    db.refresh(user)
    return QrTokenCreateOut(token=token, expires_at=expires_at)


@router.post("/qr-login", response_model=TokenOut)
def qr_login(data: QrLoginIn, request: Request, db: Session = Depends(get_db)):
    ip = request.client.host if request.client else "unknown"
    if not qr_login_ip_limiter.allow(f"qrip:{ip}"):
        raise HTTPException(429, "Слишком много попыток QR-входа. Подождите минуту.")
    if not qr_login_limiter.allow(f"qr:{ip}:{data.token[:16]}"):
        raise HTTPException(429, "Слишком много попыток QR-входа. Подождите минуту.")
    token_hash = hashlib.sha256(data.token.encode("utf-8")).hexdigest()
    row = (
        db.query(UserQrToken)
        .filter(UserQrToken.token_hash == token_hash)
        .order_by(UserQrToken.id.desc())
        .first()
    )
    if not row or row.used_at is not None:
        raise HTTPException(400, "QR токен недействителен")
    if row.expires_at < datetime.utcnow():
        raise HTTPException(400, "QR токен просрочен")

    user = db.get(User, row.user_id)
    if not user or not user.is_active:
        raise HTTPException(403, "Пользователь недоступен")

    if data.phone is not None and data.phone.strip():
        user.phone = data.phone.strip()

    row.used_at = datetime.utcnow()
    db.commit()

    token = create_access_token(user.id, user.username, user.role.value)
    return TokenOut(access_token=token)


@router.post("/set-password", response_model=UserOut)
def set_password(data: SetPasswordIn, user: CurrentUser, db: Session = Depends(get_db)):
    if not user.must_change_password:
        raise HTTPException(403, "Сменить пароль можно только при must_change_password=true")
    if data.new_password != data.confirm_password:
        raise HTTPException(400, "Пароли не совпадают")
    try:
        validate_password(data.new_password)
    except ValueError as e:
        raise HTTPException(400, f"{e}. {password_policy_hint()}") from e
    if verify_password(data.new_password, user.password_hash):
        raise HTTPException(400, "Новый пароль должен отличаться от текущего")
    user.password_hash = hash_password(data.new_password)
    user.password_changed_at = datetime.utcnow()
    user.must_change_password = False
    db.commit()
    db.refresh(user)
    return user


@router.get("/users/{user_id}/promote-preview", response_model=PromotePreviewOut)
def promote_preview(user_id: int, _: Perm("users.manage"), db: Session = Depends(get_db)):
    """Объекты, к которым сотрудник допущен — кандидаты на назначение менеджером."""
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(404, "Пользователь не найден")
    if user.role != UserRole.employee:
        raise HTTPException(400, "Повысить можно только сотрудника")
    rows = (
        db.query(Project)
        .join(ProjectAccess, ProjectAccess.project_id == Project.id)
        .filter(ProjectAccess.user_id == user_id)
        .order_by(Project.name)
        .all()
    )
    return PromotePreviewOut(
        user=user,
        projects=[PromoteProjectOut(id=p.id, name=p.name, address=p.address) for p in rows],
    )


@router.post("/users/{user_id}/promote-manager", response_model=PromoteManagerOut)
def promote_to_manager(
    user_id: int,
    data: PromoteManagerIn,
    _: Perm("users.manage"),
    db: Session = Depends(get_db),
):
    """
    Директор повышает сотрудника до менеджера:
    - роль → manager
    - доступы сотрудника (project_access) снимаются
    - по желанию назначается менеджером объектов, куда был допущен
    """
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(404, "Пользователь не найден")
    if not user.is_active:
        raise HTTPException(400, "Пользователь отключён")
    if user.role != UserRole.employee:
        raise HTTPException(400, "Повысить можно только сотрудника")

    access_rows = db.query(ProjectAccess).filter(ProjectAccess.user_id == user_id).all()
    project_ids = [r.project_id for r in access_rows]
    assigned_names: list[str] = []

    if data.assign_projects and project_ids:
        projects = db.query(Project).filter(Project.id.in_(project_ids)).all()
        for p in projects:
            p.manager_id = user.id
            assigned_names.append(p.name)

    for row in access_rows:
        db.delete(row)

    user.role = UserRole.manager
    db.commit()
    db.refresh(user)
    notify("projects")
    return PromoteManagerOut(
        user=user,
        projects_assigned=len(assigned_names),
        access_cleared=len(access_rows),
        project_names=assigned_names,
    )


@router.delete("/users/{user_id}", status_code=204)
def delete_user(user_id: int, admin: Perm("users.manage"), db: Session = Depends(get_db)):
    if user_id == admin.id:
        raise HTTPException(400, "Нельзя удалить себя")
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(404, "Пользователь не найден")
    _guard_target(admin, user)
    db.delete(user)
    db.commit()
