"""Чаты между пользователями с прикреплением объекта."""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.auth import CurrentUser, ensure_project_access, is_employee
from app.core.database import get_db
from app.models.models import Chat, ChatMember, ChatMessage, Project, ProjectAccess, User, UserRole
from app.schemas.schemas import (
    ChatCreate,
    ChatMessageCreate,
    ChatMessageOut,
    ChatMessageUpdate,
    ChatOut,
    ChatReadUpdate,
)
from app.routers.realtime import notify

router = APIRouter(prefix="/chats", tags=["chats"])

DELETED_PLACEHOLDER = "Сообщение удалено"


def _find_or_create_dm(db: Session, a_id: int, b_id: int) -> Chat:
    my_chats = {
        r[0] for r in db.query(ChatMember.chat_id).filter(ChatMember.user_id == a_id).all()
    }
    peer_chats = {
        r[0] for r in db.query(ChatMember.chat_id).filter(ChatMember.user_id == b_id).all()
    }
    for cid in my_chats & peer_chats:
        members = db.query(ChatMember).filter(ChatMember.chat_id == cid).all()
        if len(members) == 2:
            chat = db.get(Chat, cid)
            if chat:
                return chat
    chat = Chat(title=None)
    db.add(chat)
    db.flush()
    db.add(ChatMember(chat_id=chat.id, user_id=a_id))
    db.add(ChatMember(chat_id=chat.id, user_id=b_id))
    return chat


def notify_user_about_project(
    db: Session,
    *,
    from_user: User,
    to_user_id: int,
    body: str,
    project_id: int | None = None,
) -> None:
    """Системное сообщение в личный чат (например: объект сдан на проверку)."""
    if not to_user_id or to_user_id == from_user.id:
        return
    peer = db.get(User, to_user_id)
    if not peer or not peer.is_active:
        return
    chat = _find_or_create_dm(db, from_user.id, to_user_id)
    db.add(
        ChatMessage(
            chat_id=chat.id,
            author_id=from_user.id,
            body=body,
            project_id=project_id,
        )
    )
    notify("chats", chat_id=chat.id)


def _peer_for(chat: Chat, me_id: int, db: Session) -> User | None:
    member_ids = [m.user_id for m in chat.members]
    peer_id = next((uid for uid in member_ids if uid != me_id), None)
    return db.get(User, peer_id) if peer_id else None


def _member(db: Session, chat_id: int, user_id: int) -> ChatMember | None:
    return (
        db.query(ChatMember)
        .filter(ChatMember.chat_id == chat_id, ChatMember.user_id == user_id)
        .first()
    )


def _unread_count(db: Session, chat_id: int, user_id: int, last_read_id: int | None) -> int:
    q = db.query(func.count(ChatMessage.id)).filter(
        ChatMessage.chat_id == chat_id,
        ChatMessage.author_id != user_id,
        ChatMessage.deleted_at.is_(None),
    )
    if last_read_id:
        q = q.filter(ChatMessage.id > last_read_id)
    return int(q.scalar() or 0)


def _preview_body(msg: ChatMessage | None) -> str | None:
    if not msg:
        return None
    if msg.deleted_at:
        return DELETED_PLACEHOLDER
    return (msg.body or "")[:120] or None


def _chat_out(chat: Chat, me: User, db: Session) -> ChatOut:
    peer = _peer_for(chat, me.id, db)
    last = (
        db.query(ChatMessage)
        .filter(ChatMessage.chat_id == chat.id)
        .order_by(ChatMessage.created_at.desc())
        .first()
    )
    my = _member(db, chat.id, me.id)
    peer_member = _member(db, chat.id, peer.id) if peer else None
    title = chat.title
    if not title and peer:
        title = peer.full_name or peer.username
    return ChatOut(
        id=chat.id,
        title=title,
        peer_id=peer.id if peer else None,
        peer_name=(peer.full_name or peer.username) if peer else None,
        peer_avatar_url=peer.avatar_url if peer else None,
        last_message=_preview_body(last),
        last_at=last.created_at if last else None,
        created_at=chat.created_at,
        unread_count=_unread_count(db, chat.id, me.id, my.last_read_message_id if my else None),
        peer_last_read_message_id=peer_member.last_read_message_id if peer_member else None,
    )


def _msg_out(m: ChatMessage, db: Session, *, peer_last_read: int | None = None, me_id: int | None = None) -> ChatMessageOut:
    author = db.get(User, m.author_id)
    pname = None
    if m.project_id and not m.deleted_at:
        p = db.get(Project, m.project_id)
        pname = p.name if p else None
    is_read = None
    if me_id is not None and m.author_id == me_id and not m.deleted_at:
        is_read = bool(peer_last_read and m.id <= peer_last_read)

    reply_to_body = None
    reply_to_author = None
    reply_to_deleted = False
    if m.reply_to_id:
        parent = db.get(ChatMessage, m.reply_to_id)
        if parent:
            reply_to_deleted = bool(parent.deleted_at)
            if parent.deleted_at:
                reply_to_body = DELETED_PLACEHOLDER
            else:
                reply_to_body = (parent.body or "")[:160]
            pa = db.get(User, parent.author_id)
            reply_to_author = (pa.full_name or pa.username) if pa else None

    deleted = bool(m.deleted_at)
    return ChatMessageOut(
        id=m.id,
        chat_id=m.chat_id,
        author_id=m.author_id,
        author_name=(author.full_name or author.username) if author else None,
        author_avatar_url=author.avatar_url if author else None,
        body=DELETED_PLACEHOLDER if deleted else m.body,
        project_id=None if deleted else m.project_id,
        project_name=pname,
        created_at=m.created_at,
        is_read=is_read,
        reply_to_id=m.reply_to_id,
        reply_to_body=reply_to_body,
        reply_to_author_name=reply_to_author,
        reply_to_deleted=reply_to_deleted,
        edited_at=None if deleted else m.edited_at,
        deleted_at=m.deleted_at,
        is_deleted=deleted,
    )


def _mark_read(db: Session, chat_id: int, user_id: int, message_id: int | None = None) -> int | None:
    member = _member(db, chat_id, user_id)
    if not member:
        return None
    if message_id is None:
        last = (
            db.query(ChatMessage.id)
            .filter(ChatMessage.chat_id == chat_id)
            .order_by(ChatMessage.id.desc())
            .first()
        )
        message_id = last[0] if last else None
    if message_id is None:
        return member.last_read_message_id
    # только вперёд
    if member.last_read_message_id and message_id <= member.last_read_message_id:
        return member.last_read_message_id
    member.last_read_message_id = message_id
    return message_id


def _require_member(db: Session, chat_id: int, user_id: int) -> ChatMember:
    member = _member(db, chat_id, user_id)
    if not member:
        raise HTTPException(403, "Нет доступа к чату")
    return member


def _peer_last(db: Session, chat_id: int, me_id: int) -> int | None:
    chat = db.get(Chat, chat_id)
    peer = _peer_for(chat, me_id, db) if chat else None
    peer_member = _member(db, chat_id, peer.id) if peer else None
    return peer_member.last_read_message_id if peer_member else None


@router.get("", response_model=list[ChatOut])
def list_chats(user: CurrentUser, db: Session = Depends(get_db)):
    chat_ids = [
        r[0]
        for r in db.query(ChatMember.chat_id).filter(ChatMember.user_id == user.id).all()
    ]
    if not chat_ids:
        return []
    chats = db.query(Chat).filter(Chat.id.in_(chat_ids)).all()
    out = [_chat_out(c, user, db) for c in chats]
    out.sort(key=lambda c: c.last_at or c.created_at, reverse=True)
    return out


@router.get("/unread-total")
def unread_total(user: CurrentUser, db: Session = Depends(get_db)):
    members = db.query(ChatMember).filter(ChatMember.user_id == user.id).all()
    total = 0
    for m in members:
        total += _unread_count(db, m.chat_id, user.id, m.last_read_message_id)
    return {"total": total}


@router.get("/directory", response_model=list[dict])
def chat_directory(user: CurrentUser, db: Session = Depends(get_db)):
    """С кем можно начать диалог."""
    q = db.query(User).filter(User.is_active.is_(True), User.id != user.id)
    if user.role == UserRole.employee:
        q = q.filter(User.role.in_([UserRole.manager, UserRole.admin]))
    users = q.order_by(User.full_name, User.username).all()
    return [
        {
            "id": u.id,
            "username": u.username,
            "full_name": u.full_name,
            "role": u.role.value,
            "avatar_url": u.avatar_url,
        }
        for u in users
    ]


@router.post("", response_model=ChatOut, status_code=201)
def open_chat(data: ChatCreate, user: CurrentUser, db: Session = Depends(get_db)):
    peer = db.get(User, data.user_id)
    if not peer or not peer.is_active:
        raise HTTPException(404, "Пользователь не найден")
    if peer.id == user.id:
        raise HTTPException(400, "Нельзя создать чат с собой")
    # Сотрудник — только с менеджером/директором (как в /directory)
    if user.role == UserRole.employee and peer.role not in (UserRole.manager, UserRole.admin):
        raise HTTPException(403, "Нельзя открыть чат с этим пользователем")

    my_chats = {
        r[0] for r in db.query(ChatMember.chat_id).filter(ChatMember.user_id == user.id).all()
    }
    peer_chats = {
        r[0] for r in db.query(ChatMember.chat_id).filter(ChatMember.user_id == peer.id).all()
    }
    common = my_chats & peer_chats
    for cid in common:
        members = db.query(ChatMember).filter(ChatMember.chat_id == cid).all()
        if len(members) == 2:
            chat = db.get(Chat, cid)
            return _chat_out(chat, user, db)

    chat = Chat(title=None)
    db.add(chat)
    db.flush()
    db.add(ChatMember(chat_id=chat.id, user_id=user.id))
    db.add(ChatMember(chat_id=chat.id, user_id=peer.id))
    db.commit()
    db.refresh(chat)
    notify("chats", chat_id=chat.id, user_ids={user.id, peer.id})
    return _chat_out(chat, user, db)


@router.post("/{chat_id}/read")
def mark_chat_read(chat_id: int, data: ChatReadUpdate, user: CurrentUser, db: Session = Depends(get_db)):
    member = _require_member(db, chat_id, user.id)
    if data.message_id is not None:
        msg = db.get(ChatMessage, data.message_id)
        if not msg or msg.chat_id != chat_id:
            raise HTTPException(400, "Сообщение не из этого чата")
    _mark_read(db, chat_id, user.id, data.message_id)
    db.commit()
    notify("chats", chat_id=chat_id)
    return {"ok": True, "last_read_message_id": member.last_read_message_id}


@router.get("/{chat_id}/messages", response_model=list[ChatMessageOut])
def list_messages(chat_id: int, user: CurrentUser, db: Session = Depends(get_db)):
    member = _require_member(db, chat_id, user.id)
    msgs = (
        db.query(ChatMessage)
        .filter(ChatMessage.chat_id == chat_id)
        .order_by(ChatMessage.created_at.asc())
        .limit(500)
        .all()
    )
    peer_last = _peer_last(db, chat_id, user.id)
    if msgs:
        prev = member.last_read_message_id
        new_id = _mark_read(db, chat_id, user.id, msgs[-1].id)
        if new_id != prev:
            db.commit()
            notify("chats", chat_id=chat_id)
    return [_msg_out(m, db, peer_last_read=peer_last, me_id=user.id) for m in msgs]


@router.post("/{chat_id}/messages", response_model=ChatMessageOut, status_code=201)
def send_message(chat_id: int, data: ChatMessageCreate, user: CurrentUser, db: Session = Depends(get_db)):
    _require_member(db, chat_id, user.id)
    body = (data.body or "").strip()
    if not body and not data.project_id:
        raise HTTPException(400, "Пустое сообщение")

    reply_to_id = data.reply_to_id
    if reply_to_id is not None:
        parent = db.get(ChatMessage, reply_to_id)
        if not parent or parent.chat_id != chat_id:
            raise HTTPException(400, "Сообщение для ответа не найдено")

    project_id = data.project_id
    if project_id:
        project = db.get(Project, project_id)
        if not project:
            raise HTTPException(404, "Объект не найден")
        if is_employee(user):
            ensure_project_access(db, user, project_id)
        if not body:
            body = f"Объект: {project.name}"

        if user.role in (UserRole.admin, UserRole.manager):
            peer = None
            chat = db.get(Chat, chat_id)
            if chat:
                for m in chat.members:
                    if m.user_id != user.id:
                        peer = db.get(User, m.user_id)
                        break
            if peer and peer.role == UserRole.employee:
                exists = (
                    db.query(ProjectAccess)
                    .filter(ProjectAccess.project_id == project_id, ProjectAccess.user_id == peer.id)
                    .first()
                )
                if not exists:
                    db.add(ProjectAccess(project_id=project_id, user_id=peer.id, granted_by=user.id))

    msg = ChatMessage(
        chat_id=chat_id,
        author_id=user.id,
        body=body,
        project_id=project_id,
        reply_to_id=reply_to_id,
    )
    db.add(msg)
    db.flush()
    _mark_read(db, chat_id, user.id, msg.id)
    db.commit()
    db.refresh(msg)
    notify("chats", chat_id=chat_id)
    return _msg_out(msg, db, peer_last_read=_peer_last(db, chat_id, user.id), me_id=user.id)


@router.patch("/{chat_id}/messages/{message_id}", response_model=ChatMessageOut)
def edit_message(
    chat_id: int,
    message_id: int,
    data: ChatMessageUpdate,
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    _require_member(db, chat_id, user.id)
    msg = db.get(ChatMessage, message_id)
    if not msg or msg.chat_id != chat_id:
        raise HTTPException(404, "Сообщение не найдено")
    if msg.author_id != user.id:
        raise HTTPException(403, "Можно редактировать только свои сообщения")
    if msg.deleted_at:
        raise HTTPException(400, "Удалённое сообщение нельзя редактировать")
    body = (data.body or "").strip()
    if not body:
        raise HTTPException(400, "Пустое сообщение")
    msg.body = body
    msg.edited_at = datetime.utcnow()
    db.commit()
    db.refresh(msg)
    notify("chats", chat_id=chat_id)
    return _msg_out(msg, db, peer_last_read=_peer_last(db, chat_id, user.id), me_id=user.id)


@router.delete("/{chat_id}/messages/{message_id}", response_model=ChatMessageOut)
def delete_message(chat_id: int, message_id: int, user: CurrentUser, db: Session = Depends(get_db)):
    """Удаление у обоих участников (soft-delete)."""
    _require_member(db, chat_id, user.id)
    msg = db.get(ChatMessage, message_id)
    if not msg or msg.chat_id != chat_id:
        raise HTTPException(404, "Сообщение не найдено")
    if msg.author_id != user.id:
        raise HTTPException(403, "Можно удалять только свои сообщения")
    if msg.deleted_at:
        return _msg_out(msg, db, peer_last_read=_peer_last(db, chat_id, user.id), me_id=user.id)
    msg.deleted_at = datetime.utcnow()
    msg.body = ""
    msg.project_id = None
    msg.edited_at = None
    db.commit()
    db.refresh(msg)
    notify("chats", chat_id=chat_id)
    return _msg_out(msg, db, peer_last_read=_peer_last(db, chat_id, user.id), me_id=user.id)


@router.delete("/{chat_id}", response_model=dict)
def delete_chat(chat_id: int, user: CurrentUser, db: Session = Depends(get_db), scope: str = "both"):
    """
    Удалить диалог для участника (по умолчанию для обоих).
    Сейчас для DM обычно участников 2, поэтому удаляем полностью чат (soft/hard не ведём — просто удаление).
    """
    _ = scope  # future: support for "me" scope if needed
    _require_member(db, chat_id, user.id)
    chat = db.get(Chat, chat_id)
    if not chat:
        raise HTTPException(404, "Чат не найден")
    # Если это чат между двумя — удаление чата уберёт обоих.
    # На всякий: удаляем по каскадам members и messages.
    db.delete(chat)
    db.commit()
    notify("chats", chat_id=chat_id)
    return {"ok": True}
