from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.auth import Perm, CurrentUser, is_employee, strip_client_for_employee, visible_project_ids
from app.core.permissions import has_perm
from app.core.database import get_db
from app.models.models import Client, Project, ProjectAccess, UserRole
from app.routers.realtime import notify
from app.schemas.schemas import ClientCreate, ClientOut

router = APIRouter(prefix="/clients", tags=["clients"])


def _client_out(client: Client, user) -> ClientOut:
    if is_employee(user):
        data = strip_client_for_employee(client)
        return ClientOut(**data)
    return ClientOut.model_validate(client)


@router.get("", response_model=list[ClientOut])
def list_clients(user: CurrentUser, db: Session = Depends(get_db)):
    if not has_perm(user, "clients.view_all"):
        # только клиенты объектов, которые видит пользователь
        project_ids = visible_project_ids(db, user) or []
        if not project_ids:
            return []
        client_ids = [
            r[0]
            for r in db.query(Project.client_id)
            .filter(Project.id.in_(project_ids), Project.client_id.isnot(None))
            .distinct()
            .all()
        ]
        if not client_ids:
            return []
        clients = db.query(Client).filter(Client.id.in_(client_ids)).order_by(Client.name).all()
        return [_client_out(c, user) for c in clients]
    return [_client_out(c, user) for c in db.query(Client).order_by(Client.name).all()]


def _apply_client_consents(client: Client, data: ClientCreate) -> None:
    # Поля согласий оставлены в схеме для совместимости; UI больше не требует галочек
    client.pdn_consent = True
    client.marketing_consent = bool(data.marketing_consent)
    client.publish_consent = bool(data.publish_consent)


@router.post("", response_model=ClientOut, status_code=201)
def create_client(data: ClientCreate, _: Perm("clients.edit"), db: Session = Depends(get_db)):
    payload = data.model_dump(
        exclude={"pdn_consent", "marketing_consent", "publish_consent"}
    )
    client = Client(**payload)
    _apply_client_consents(client, data)
    db.add(client)
    db.commit()
    db.refresh(client)
    notify("clients", client_id=client.id)
    return client


@router.get("/{client_id}", response_model=ClientOut)
def get_client(client_id: int, user: CurrentUser, db: Session = Depends(get_db)):
    client = db.get(Client, client_id)
    if not client:
        raise HTTPException(404, "Клиент не найден")
    if not has_perm(user, "clients.view_all"):
        ids = visible_project_ids(db, user) or []
        allowed = db.query(Project).filter(Project.id.in_(ids), Project.client_id == client_id).first() if ids else None
        if not allowed:
            raise HTTPException(403, "Нет доступа")
    return _client_out(client, user)


@router.put("/{client_id}", response_model=ClientOut)
def update_client(client_id: int, data: ClientCreate, _: Perm("clients.edit"), db: Session = Depends(get_db)):
    client = db.get(Client, client_id)
    if not client:
        raise HTTPException(404, "Клиент не найден")
    # поля, которых форма не прислала (старое приложение), не затираем
    payload = data.model_dump(
        exclude={"pdn_consent", "marketing_consent", "publish_consent"}, exclude_unset=True
    )
    for k, v in payload.items():
        setattr(client, k, v)
    _apply_client_consents(client, data)
    db.commit()
    db.refresh(client)
    notify("clients", client_id=client.id)
    return client


@router.delete("/{client_id}", status_code=204)
def delete_client(client_id: int, _: Perm("clients.delete"), db: Session = Depends(get_db)):
    client = db.get(Client, client_id)
    if not client:
        raise HTTPException(404, "Клиент не найден")
    db.query(Project).filter(Project.client_id == client_id).update(
        {Project.client_id: None}, synchronize_session=False
    )
    db.delete(client)
    db.commit()
    notify("clients", client_id=client_id)
    notify("projects")
