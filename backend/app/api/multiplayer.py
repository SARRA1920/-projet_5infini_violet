"""Salle Type 4 : même salle que la Type 3 (choc + suite calculée par l'IA), mais en
temps réel, plusieurs joueurs partageant la même trajectoire. Depuis cette version, le
joueur choisit un MARCHÉ à la création (action / obligation / matière première / devise)
plutôt qu'un actif précis, et peut acheter/vendre plusieurs actifs de ce marché pendant
la partie (voir app.services.multiplayer_room). Le jour commun avance tout seul
(minuteur côté serveur, voir app.core.scheduler) et les trades des autres joueurs
apparaissent en direct via WebSocket (voir app.services.room_ws).
"""
from datetime import datetime
from typing import Literal

import jwt
from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import SessionLocal, get_db
from app.core.security import decode_access_token
from app.models.models import Asset, MultiplayerRoom, RoomParticipant, User
from app.services import multiplayer_room as mp
from app.services import room_ws
from app.services import shock_timeline as shared

router = APIRouter(prefix="/salles-de-jeu/multijoueur", tags=["salles-de-jeu-multijoueur"])


def _names(db: Session) -> dict[str, str]:
    return {a.symbol: a.name for a in db.scalars(select(Asset)).all()}


def _own_participant(db: Session, room: MultiplayerRoom, user: User) -> RoomParticipant:
    participant = (
        db.query(RoomParticipant)
        .filter(RoomParticipant.room_id == room.id, RoomParticipant.user_id == user.id)
        .first()
    )
    if participant is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Tu n'as pas rejoint cette salle")
    return participant


def _get_room(db: Session, room_id: int) -> MultiplayerRoom:
    room = db.get(MultiplayerRoom, room_id)
    if room is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Salle introuvable")
    return room


class CreateRoomRequest(BaseModel):
    tick_seconds: int = Field(default=mp.DEFAULT_TICK_SECONDS, ge=5, le=120)
    market: str | None = None  # action / obligation / matière première / devise (None = aléatoire)
    symbol: str | None = None  # usage interne/tests uniquement : force un actif précis


class JoinRoomRequest(BaseModel):
    code: str = Field(min_length=4, max_length=8)


class RoomTradeRequest(BaseModel):
    symbol: str
    side: Literal["buy", "sell"]
    quantity: float = Field(gt=0)


class RiskThresholdsRequest(BaseModel):
    symbol: str
    stop_loss_price: float | None = Field(default=None, gt=0)
    take_profit_price: float | None = Field(default=None, gt=0)


@router.get("/marches")
def list_markets(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Marchés (types d'actifs) ayant au moins un actif jouable. Le lobby propose de
    choisir un MARCHÉ entier, plus un actif précis, avant de créer la salle."""
    return {"markets": shared.available_markets(db)}


@router.get("/actifs-eligibles")
def list_eligible_assets(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Actifs ayant assez d'historique pour une salle Type 4, avec leur type (action /
    obligation / matière première / devise)."""
    return {"assets": shared.list_eligible_assets(db)}


@router.post("/rooms")
def create_room(
    body: CreateRoomRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Crée une nouvelle salle multijoueur sur un marché donné : l'hôte y rejoint
    automatiquement. Un actif de ce marché est tiré au hasard pour subir le choc + suite
    IA ; les autres actifs jouables du même marché sont aussi tradables (vraies données)."""
    now = datetime.utcnow()
    try:
        room, participant = mp.create_room(
            db, user.id, now, symbol=body.symbol, market=body.market, tick_seconds=body.tick_seconds
        )
    except mp.RoomError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc))
    db.commit()
    return mp.build_room_state(db, room, participant, _names(db).get(room.symbol, room.symbol))


@router.post("/rooms/join")
def join_room(
    body: JoinRoomRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Rejoint une salle existante grâce à son code à 6 caractères."""
    try:
        room = mp.get_room_by_code(db, body.code)
        participant = mp.join_room(db, room, user.id, datetime.utcnow())
    except mp.RoomError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc))
    db.commit()
    return mp.build_room_state(db, room, participant, _names(db).get(room.symbol, room.symbol))


@router.get("/rooms/{room_id}")
def get_room(room_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    room = _get_room(db, room_id)
    participant = _own_participant(db, room, user)
    return mp.build_room_state(db, room, participant, _names(db).get(room.symbol, room.symbol))


@router.post("/rooms/{room_id}/trade")
async def room_trade(
    room_id: int,
    body: RoomTradeRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    room = _get_room(db, room_id)
    participant = _own_participant(db, room, user)
    now = datetime.utcnow()
    try:
        mp.trade(db, room, participant, body.symbol, body.side, body.quantity, now)
    except mp.RoomError as exc:
        db.commit()
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc))
    db.commit()
    state = mp.build_room_state(db, room, participant, _names(db).get(room.symbol, room.symbol))
    # Notifie les autres joueurs connectés : nouveau trade dans le fil d'activité.
    await room_ws.broadcast(room_id, {
        "type": "trade",
        "user_name": state["trade_feed"][-1]["user_name"] if state["trade_feed"] else user.username,
        "symbol": body.symbol,
        "side": body.side,
        "quantity": body.quantity,
    })
    return state


@router.post("/rooms/{room_id}/risk")
def room_set_risk(
    room_id: int,
    body: RiskThresholdsRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Fixe ou efface le stop-loss / take-profit du joueur sur un actif qu'il détient."""
    room = _get_room(db, room_id)
    participant = _own_participant(db, room, user)
    try:
        mp.set_risk_thresholds(db, room, participant, body.symbol, body.stop_loss_price, body.take_profit_price)
    except mp.RoomError as exc:
        db.commit()
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc))
    db.commit()
    return mp.build_room_state(db, room, participant, _names(db).get(room.symbol, room.symbol))


# ---------- WebSocket : notifications en direct (jour qui avance, trades) ----------
@router.websocket("/rooms/{room_id}/ws")
async def room_websocket(websocket: WebSocket, room_id: int, token: str = Query(...)):
    db = SessionLocal()
    try:
        try:
            payload = decode_access_token(token)
            user_id = int(payload["sub"])
        except (jwt.PyJWTError, KeyError, ValueError):
            await websocket.close(code=4401)
            return

        room = db.get(MultiplayerRoom, room_id)
        if room is None:
            await websocket.close(code=4404)
            return
        participant = (
            db.query(RoomParticipant)
            .filter(RoomParticipant.room_id == room_id, RoomParticipant.user_id == user_id)
            .first()
        )
        if participant is None:
            await websocket.close(code=4403)
            return
    finally:
        db.close()

    await room_ws.connect(room_id, websocket)
    try:
        while True:
            # On ne traite pas de messages entrants : ce socket ne sert qu'à pousser des
            # notifications. On lit quand même pour détecter la déconnexion du client.
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        await room_ws.disconnect(room_id, websocket)
