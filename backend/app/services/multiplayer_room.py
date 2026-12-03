"""Moteur de la salle Type 4 : meme logique de choc + suite IA que la salle Type 3
(module shock_timeline), mais la trajectoire (le "jour" commun) est UNIQUE et PARTAGEE
par tous les participants de la salle. Le jour avance tout seul via un minuteur cote
serveur (APScheduler, voir app.core.scheduler) ; les joueurs ne cliquent pas "jour suivant".
"""
import random
import string
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.services import shock_timeline as shared

INITIAL_CASH = 100_000.0
DEFAULT_TICK_SECONDS = 15
CODE_ALPHABET = string.ascii_uppercase + string.digits

RoomError = shared.RoomError


def _generate_code(db: Session) -> str:
    from app.models.models import MultiplayerRoom

    for _ in range(20):
        code = "".join(random.choices(CODE_ALPHABET, k=6))
        exists = db.query(MultiplayerRoom).filter(MultiplayerRoom.code == code).first()
        if not exists:
            return code
    raise RoomError("Impossible de générer un code de salle, réessayez")


def _timeline(db: Session, room) -> dict:
    rows = shared.load_series(db, room.symbol)
    dates = [r.date for r in rows]
    try:
        start_idx = dates.index(room.window_start)
    except ValueError:
        raise RoomError("Fenêtre de données introuvable (historique modifié depuis le début de la partie)")
    return shared.build_timeline(db, room.id, room.symbol, rows, start_idx, room.shock_day, room.shock_pct)


def equity(participant, timeline: dict, day_index: int) -> float:
    price = timeline["prices"][day_index]
    total = participant.cash
    for symbol, qty in (participant.positions or {}).items():
        total += qty * price
    return total


def score_curve(curve: list[float], initial: float = INITIAL_CASH) -> dict:
    return shared.score_curve(curve, initial)


# ---------- Cycle de vie de la salle ----------
def create_room(db: Session, host_id: int, now: datetime, symbol: str | None = None, tick_seconds: int = DEFAULT_TICK_SECONDS):
    from app.models.models import MultiplayerRoom, RoomParticipant

    symbol, rows, start_idx = shared.pick_asset_and_window(db, symbol)
    shock_day = shared.choose_shock_day(random)
    shock_pct = shared.choose_shock(random)
    code = _generate_code(db)

    room = MultiplayerRoom(
        code=code,
        host_id=host_id,
        symbol=symbol,
        window_start=rows[start_idx].date,
        shock_pct=shock_pct,
        shock_day=shock_day,
        status="active",
        started_at=now,
        day_index=0,
        tick_seconds=tick_seconds,
        next_tick_at=now + timedelta(seconds=tick_seconds),
    )
    db.add(room)
    db.flush()  # pour obtenir room.id avant de créer le participant hôte

    participant = RoomParticipant(
        room_id=room.id,
        user_id=host_id,
        joined_at=now,
        cash=INITIAL_CASH,
        positions={},
        equity_curve=[],
    )
    db.add(participant)
    return room, participant


def join_room(db: Session, room, user_id: int, now: datetime):
    """Rejoint une salle déjà en cours. Le nouveau joueur démarre un portefeuille neuf au
    jour commun actuel de la salle (pas de rattrapage des jours déjà passés)."""
    from app.models.models import RoomParticipant

    if room.status != "active":
        raise RoomError("Cette salle est terminée")

    existing = (
        db.query(RoomParticipant)
        .filter(RoomParticipant.room_id == room.id, RoomParticipant.user_id == user_id)
        .first()
    )
    if existing:
        return existing

    participant = RoomParticipant(
        room_id=room.id,
        user_id=user_id,
        joined_at=now,
        cash=INITIAL_CASH,
        positions={},
        equity_curve=[],
    )
    db.add(participant)
    return participant


def get_room_by_code(db: Session, code: str):
    from app.models.models import MultiplayerRoom

    room = db.query(MultiplayerRoom).filter(MultiplayerRoom.code == code.upper()).first()
    if not room:
        raise RoomError("Code de salle introuvable")
    return room


def _finish_participant(participant, timeline: dict, day_index: int, now: datetime) -> None:
    curve = list(participant.equity_curve or []) + [equity(participant, timeline, day_index)]
    result = score_curve(curve)
    participant.equity_curve = curve
    participant.score = result["score"]
    participant.return_pct = result["return_pct"]
    participant.max_drawdown_pct = result["max_drawdown_pct"]


def trade(db: Session, room, participant, side: str, quantity: float, now: datetime) -> None:
    if room.status != "active":
        raise RoomError("Cette salle est terminée")
    timeline = _timeline(db, room)
    if not quantity or quantity <= 0:
        raise RoomError("Quantité invalide")
    quantity = round(float(quantity), 6)
    price = timeline["prices"][room.day_index]
    positions = dict(participant.positions or {})
    symbol = room.symbol

    if side == "buy":
        cost = quantity * price
        if cost > participant.cash + 1e-6:
            raise RoomError("Liquidités insuffisantes")
        participant.cash = participant.cash - cost
        positions[symbol] = round(positions.get(symbol, 0.0) + quantity, 6)
    elif side == "sell":
        held = positions.get(symbol, 0.0)
        if quantity > held + 1e-9:
            raise RoomError("Quantité supérieure à celle détenue")
        participant.cash = participant.cash + quantity * price
        left = round(held - quantity, 6)
        if left <= 0:
            positions.pop(symbol, None)
        else:
            positions[symbol] = left
    else:
        raise RoomError("Sens d'ordre invalide")

    participant.positions = positions

    from app.models.models import RoomTradeEvent, User

    user = db.get(User, participant.user_id)
    event = RoomTradeEvent(
        room_id=room.id,
        user_id=participant.user_id,
        user_name=(user.username if user else "Joueur"),
        side=side,
        quantity=quantity,
        price=price,
        day_index=room.day_index,
        created_at=now,
    )
    db.add(event)
    return event


def set_risk_thresholds(
    db: Session,
    room,
    participant,
    stop_loss_price: float | None,
    take_profit_price: float | None,
) -> None:
    """Fixe ou efface le stop-loss / take-profit du joueur sur l'actif de la salle. Une
    salle Type 4 ne porte que sur un seul actif, donc un seul seuil de chaque type suffit
    par joueur (contrairement au trading normal, où c'est attaché à un ordre précis)."""
    if room.status != "active":
        raise RoomError("Cette salle est terminée")
    held = (participant.positions or {}).get(room.symbol, 0.0)
    if held <= 0 and (stop_loss_price or take_profit_price):
        raise RoomError("Tu dois détenir une position sur cet actif pour fixer un seuil")
    if stop_loss_price is not None and take_profit_price is not None and stop_loss_price >= take_profit_price:
        raise RoomError("Le seuil de stop-loss doit être inférieur au seuil de take-profit")
    participant.stop_loss_price = stop_loss_price
    participant.take_profit_price = take_profit_price


def _auto_close_on_risk_thresholds(db: Session, room, participant, price: float, day_index: int, now: datetime) -> None:
    """Vend automatiquement toute la position si le nouveau prix du jour a atteint le
    stop-loss ou le take-profit du joueur — même mécanique que le stop-loss/take-profit
    du trading normal (app.services.order_book), mais vérifiée au rythme du minuteur
    commun plutôt qu'à chaque vérification périodique du carnet d'ordre."""
    held = (participant.positions or {}).get(room.symbol, 0.0)
    if held <= 0:
        return
    hit_stop = participant.stop_loss_price is not None and price <= participant.stop_loss_price
    hit_take = participant.take_profit_price is not None and price >= participant.take_profit_price
    if not (hit_stop or hit_take):
        return

    positions = dict(participant.positions or {})
    positions.pop(room.symbol, None)
    participant.positions = positions
    participant.cash = participant.cash + held * price
    participant.stop_loss_price = None
    participant.take_profit_price = None

    from app.models.models import RoomTradeEvent, User

    user = db.get(User, participant.user_id)
    db.add(RoomTradeEvent(
        room_id=room.id,
        user_id=participant.user_id,
        user_name=(user.username if user else "Joueur"),
        side="sell",
        quantity=held,
        price=price,
        day_index=day_index,
        created_at=now,
        note="stop-loss" if hit_stop else "take-profit",
    ))


def advance_room_tick(db: Session, room, now: datetime) -> bool:
    """Appelé par le job planifié (scheduler). Fait avancer la salle d'un jour si son
    minuteur est échu. Renvoie True si quelque chose a changé (pour notifier les clients)."""
    if room.status != "active":
        return False
    if room.next_tick_at and now < room.next_tick_at:
        return False

    timeline = _timeline(db, room)
    last = len(timeline["prices"]) - 1

    from app.models.models import RoomParticipant

    participants = db.query(RoomParticipant).filter(RoomParticipant.room_id == room.id).all()

    if room.day_index >= last:
        for p in participants:
            _finish_participant(p, timeline, room.day_index, now)
        room.status = "finished"
        room.finished_at = now
        room.next_tick_at = None
        return True

    for p in participants:
        p.equity_curve = list(p.equity_curve or []) + [equity(p, timeline, room.day_index)]

    room.day_index += 1
    room.next_tick_at = now + timedelta(seconds=room.tick_seconds)

    new_price = timeline["prices"][room.day_index]
    for p in participants:
        _auto_close_on_risk_thresholds(db, room, p, new_price, room.day_index, now)

    return True


# ---------- Vue envoyée au navigateur ----------
def build_room_state(db: Session, room, participant, name: str) -> dict:
    from app.models.models import RoomParticipant, RoomTradeEvent, User

    timeline = _timeline(db, room)
    idx = room.day_index
    shock_index = timeline["shock_index"]
    shock_revealed = idx >= shock_index

    def kind_of(d: int) -> str:
        if d < shock_index:
            return "reel"
        if d == shock_index:
            return "choc"
        return "ia"

    history = [
        {
            "time": d + 1,
            "label": timeline["labels"][d],
            "open": timeline["opens"][d],
            "high": timeline["highs"][d],
            "low": timeline["lows"][d],
            "close": timeline["prices"][d],
            "volume": timeline["volumes"][d],
            "kind": kind_of(d),
        }
        for d in range(idx + 1)
    ]
    price = timeline["prices"][idx]
    held = (participant.positions or {}).get(room.symbol, 0.0)

    others = (
        db.query(RoomParticipant)
        .filter(RoomParticipant.room_id == room.id)
        .all()
    )
    leaderboard = []
    for p in others:
        user = db.get(User, p.user_id)
        display_name = user.username if user else "Joueur"
        leaderboard.append({
            "user_id": p.user_id,
            "name": display_name,
            "equity": round(equity(p, timeline, idx), 2),
            "is_me": p.user_id == participant.user_id,
        })
    leaderboard.sort(key=lambda r: r["equity"], reverse=True)

    recent_trades = (
        db.query(RoomTradeEvent)
        .filter(RoomTradeEvent.room_id == room.id)
        .order_by(RoomTradeEvent.id.desc())
        .limit(30)
        .all()
    )
    feed = [
        {
            "user_name": t.user_name,
            "side": t.side,
            "quantity": t.quantity,
            "price": round(t.price, 2),
            "day": t.day_index + 1,
            "note": t.note,
        }
        for t in reversed(recent_trades)
    ]

    state = {
        "room_id": room.id,
        "code": room.code,
        "status": room.status,
        "symbol": room.symbol,
        "asset_name": name,
        "shock_pct": room.shock_pct if shock_revealed else None,
        "shock_revealed": shock_revealed,
        "day": idx + 1,
        "total_steps": len(timeline["prices"]),
        "label": timeline["labels"][idx],
        "tick_seconds": room.tick_seconds,
        "next_tick_at": room.next_tick_at.isoformat() if room.next_tick_at else None,
        "cash": round(participant.cash, 2),
        "equity": round(equity(participant, timeline, idx), 2),
        "initial_cash": INITIAL_CASH,
        "price": price,
        "quantity": held,
        "position_value": round(held * price, 2),
        "stop_loss_price": participant.stop_loss_price,
        "take_profit_price": participant.take_profit_price,
        "history": history,
        "is_last_step": idx >= len(timeline["prices"]) - 1,
        "calibration": timeline["calibration"] if shock_revealed else None,
        "leaderboard": leaderboard,
        "trade_feed": feed,
    }
    if room.status != "active":
        state["result"] = {
            "score": participant.score,
            "return_pct": participant.return_pct,
            "max_drawdown_pct": participant.max_drawdown_pct,
            "completed": True,
        }
    return state

# ---------- Job planifié (APScheduler) : fait avancer toutes les salles actives ----------
def run_multiplayer_ticks(db: Session, now: datetime) -> None:
    """Appelé périodiquement par le planificateur (app.core.scheduler). Fait avancer
    chaque salle active dont le minuteur est échu, puis notifie ses joueurs connectés
    via WebSocket (app.services.room_ws) pour qu'ils relisent l'état REST."""
    import logging

    from app.models.models import MultiplayerRoom
    from app.services import room_ws

    logger = logging.getLogger("multiplayer_room")

    rooms = db.query(MultiplayerRoom).filter(MultiplayerRoom.status == "active").all()
    for room in rooms:
        try:
            changed = advance_room_tick(db, room, now)
            if changed:
                db.commit()
                room_ws.broadcast_from_thread(room.id, {
                    "type": "day_advanced",
                    "day": room.day_index + 1,
                    "status": room.status,
                })
            else:
                db.rollback()
        except Exception:
            db.rollback()
            logger.exception("Échec du tick pour la salle %s", room.id)

def run_multiplayer_tick_job() -> None:
    """Point d'entrée du job APScheduler (voir app.core.scheduler) : ouvre sa propre
    session, comme run_order_book_check dans app.services.order_book — le scheduler ne
    partage pas de session avec les requêtes HTTP."""
    from datetime import datetime as _dt

    from app.core.database import SessionLocal

    db = SessionLocal()
    try:
        run_multiplayer_ticks(db, _dt.utcnow())
    finally:
        db.close()

