"""Gestionnaire de connexions WebSocket pour la salle Type 4.

Le socket reste volontairement leger : il ne pousse que de petites notifications
("day_advanced", "trade") pour dire au client "quelque chose a change, relis l'etat"
(ou, pour un trade, ajoute directement l'evenement au fil d'activite) plutot que de
dupliquer tout l'etat de la salle a la fois sur REST et sur WebSocket.

Le job planifie (APScheduler) qui fait avancer les salles tourne dans un thread a part
(voir app.core.scheduler), pas dans la boucle asyncio de FastAPI. Pour diffuser un
message depuis ce thread vers les sockets (qui vivent dans la boucle asyncio), on
utilise asyncio.run_coroutine_threadsafe avec une reference vers la boucle, capturee
au demarrage de l'application (voir app.main).
"""
import asyncio
import json

from fastapi import WebSocket

_main_loop: asyncio.AbstractEventLoop | None = None
# room_id -> ensemble des WebSocket connectes a cette salle
_connections: dict[int, set[WebSocket]] = {}
_lock = asyncio.Lock()


def set_main_loop(loop: asyncio.AbstractEventLoop) -> None:
    """Appele une fois au demarrage de FastAPI (voir app.main) pour memoriser la boucle
    asyncio principale, afin que le thread du scheduler puisse lui envoyer des messages."""
    global _main_loop
    _main_loop = loop


async def connect(room_id: int, ws: WebSocket) -> None:
    await ws.accept()
    async with _lock:
        _connections.setdefault(room_id, set()).add(ws)


async def disconnect(room_id: int, ws: WebSocket) -> None:
    async with _lock:
        conns = _connections.get(room_id)
        if conns and ws in conns:
            conns.discard(ws)
            if not conns:
                _connections.pop(room_id, None)


async def _broadcast_async(room_id: int, payload: dict) -> None:
    conns = list(_connections.get(room_id, ()))
    message = json.dumps(payload)
    dead = []
    for ws in conns:
        try:
            await ws.send_text(message)
        except Exception:
            dead.append(ws)
    if dead:
        async with _lock:
            for ws in dead:
                _connections.get(room_id, set()).discard(ws)


def broadcast_from_thread(room_id: int, payload: dict) -> None:
    """A appeler depuis le thread du scheduler (pas depuis une coroutine asyncio)."""
    if _main_loop is None:
        return
    try:
        asyncio.run_coroutine_threadsafe(_broadcast_async(room_id, payload), _main_loop)
    except RuntimeError:
        pass  # boucle fermee (arret de l'appli) : on ignore simplement la notification


async def broadcast(room_id: int, payload: dict) -> None:
    """A appeler depuis une coroutine asyncio (ex: un endpoint FastAPI)."""
    await _broadcast_async(room_id, payload)
