"""Простой in-memory pub/sub для realtime-синхронизации клиентов."""

from __future__ import annotations

import asyncio
import json
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.core.auth import user_from_token
from app.core.database import SessionLocal
from app.models.models import ChatMember

router = APIRouter(tags=["realtime"])

_main_loop: asyncio.AbstractEventLoop | None = None


class Hub:
    def __init__(self) -> None:
        self._clients: dict[WebSocket, int] = {}
        self._lock = asyncio.Lock()

    async def connect(self, ws: WebSocket, user_id: int) -> None:
        await ws.accept()
        async with self._lock:
            self._clients[ws] = user_id

    async def disconnect(self, ws: WebSocket) -> None:
        async with self._lock:
            self._clients.pop(ws, None)

    async def broadcast(self, event: dict[str, Any]) -> None:
        payload = json.dumps(event, ensure_ascii=False, default=str)
        async with self._lock:
            clients = list(self._clients.keys())
        dead: list[WebSocket] = []
        for ws in clients:
            try:
                await ws.send_text(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            await self.disconnect(ws)

    async def send_to_users(self, user_ids: set[int], event: dict[str, Any]) -> None:
        if not user_ids:
            return
        payload = json.dumps(event, ensure_ascii=False, default=str)
        async with self._lock:
            targets = [ws for ws, uid in self._clients.items() if uid in user_ids]
        dead: list[WebSocket] = []
        for ws in targets:
            try:
                await ws.send_text(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            await self.disconnect(ws)


hub = Hub()


def set_main_loop(loop: asyncio.AbstractEventLoop) -> None:
    global _main_loop
    _main_loop = loop


def _schedule(coro) -> None:
    loop = _main_loop
    if loop and loop.is_running():
        asyncio.run_coroutine_threadsafe(coro, loop)


def _chat_member_ids(chat_id: int | None) -> set[int] | None:
    if not chat_id:
        return None
    db = SessionLocal()
    try:
        rows = db.query(ChatMember.user_id).filter(ChatMember.chat_id == int(chat_id)).all()
        return {int(r[0]) for r in rows}
    except Exception:
        return None
    finally:
        db.close()


def notify(entity: str, **extra: Any) -> None:
    """Пуш события. Для chats — только участникам (если известен chat_id / user_ids)."""
    event = {"type": "change", "entity": entity, **{k: v for k, v in extra.items() if k != "user_ids"}}
    explicit = extra.get("user_ids")
    if explicit is not None:
        ids = {int(x) for x in explicit if x is not None}
        _schedule(hub.send_to_users(ids, event))
        return
    if entity == "chats":
        members = _chat_member_ids(extra.get("chat_id"))
        if members:
            _schedule(hub.send_to_users(members, event))
            return
        # без получателей не шлём всем — иначе утечка активности чатов
        return
    _schedule(hub.broadcast(event))


def notify_user(user_id: int | None, event: dict[str, Any]) -> None:
    """Персональное уведомление одному пользователю (тосты)."""
    if not user_id:
        return
    _schedule(hub.send_to_users({int(user_id)}, event))


def notify_users(user_ids: list[int] | set[int], event: dict[str, Any]) -> None:
    ids = {int(x) for x in user_ids if x}
    if not ids:
        return
    _schedule(hub.send_to_users(ids, event))


def push_notification(
    user_id: int | None,
    *,
    title: str,
    body: str = "",
    kind: str = "info",
    project_id: int | None = None,
    task_id: int | None = None,
    href: str | None = None,
) -> None:
    if not user_id:
        return
    link = href
    if not link and project_id:
        link = f"/projects/{project_id}"
    notify_user(
        user_id,
        {
            "type": "notification",
            "entity": "notification",
            "kind": kind,
            "title": title,
            "body": body,
            "project_id": project_id,
            "task_id": task_id,
            "href": link,
        },
    )


@router.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    """
    Авторизация: первое сообщение {"type":"auth","token":"..."} (предпочтительно).
    Query ?token= оставлен как fallback для старых клиентов — не рекомендуется (логи nginx).
    """
    await ws.accept()
    token = ""
    try:
        raw = await asyncio.wait_for(ws.receive_text(), timeout=12.0)
        try:
            data = json.loads(raw)
            if isinstance(data, dict) and data.get("type") == "auth":
                token = str(data.get("token") or "")
            elif isinstance(data, dict) and data.get("token"):
                token = str(data.get("token") or "")
        except Exception:
            token = ""
        if not token:
            token = ws.query_params.get("token") or ""
    except Exception:
        await ws.close(code=4401)
        return

    db = SessionLocal()
    try:
        user = user_from_token(token, db) if token else None
    finally:
        db.close()
    if not user:
        await ws.close(code=4401)
        return

    async with hub._lock:
        hub._clients[ws] = user.id
    try:
        await ws.send_text(json.dumps({"type": "hello", "entity": "system"}))
        while True:
            raw = await ws.receive_text()
            if raw == "ping":
                await ws.send_text(json.dumps({"type": "pong"}))
            else:
                try:
                    msg = json.loads(raw)
                    if isinstance(msg, dict) and msg.get("type") == "ping":
                        await ws.send_text(json.dumps({"type": "pong"}))
                except Exception:
                    pass
    except WebSocketDisconnect:
        await hub.disconnect(ws)
    except Exception:
        await hub.disconnect(ws)
