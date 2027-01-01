"""Moteur de la salle Type 4 : meme logique de choc + suite IA que la salle Type 3
(module shock_timeline), mais la trajectoire (le "jour") est UNIQUE et PARTAGEE par
tous les participants. Depuis cette version, une salle porte sur un MARCHE entier
(actions / obligations / matieres premieres / devises) et pas sur un seul actif choisi
d'avance : un actif de ce marche est tire au hasard pour subir le choc + suite IA
(c'est la "watchlist principale"), et jusqu'a MAX_WATCHLIST_EXTRA autres actifs du meme
marche sont aussi tradables normalement, sur leurs vraies donnees (sans choc ni IA) -
exactement comme un vrai portefeuille diversifie. Le jour avance tout seul via un
minuteur cote serveur (APScheduler, voir app.core.scheduler) ; les joueurs ne cliquent
pas "jour suivant".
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


def total_steps_of(room) -> int:
    return room.shock_day + shared.HORIZON_DAYS


def tradable_symbols(room) -> list[str]:
    return [room.symbol] + list(room.watchlist or [])


def _start_idx(db: Session, room) -> int:
    rows = shared.load_series(db, room.symbol)
    dates = [r.date for r in rows]
    try:
        return dates.index(room.window_start)
    except ValueError:
        raise RoomError("Fenêtre de données introuvable (historique modifié depuis le début de la partie)")


def _timeline(db: Session, room) -> dict:
    rows = shared.load_series(db, room.symbol)
    start_idx = _start_idx(db, room)
    return shared.build_timeline(db, room.id, room.symbol, rows, start_idx, room.shock_day, room.shock_pct)


def _watchlist_series(db: Session, room) -> dict:
    """{symbole: série réelle} pour chaque actif de la watchlist de la salle (hors
    celui qui subit le choc). Un actif qui n'a plus assez d'historique à cette fenêtre
    est silencieusement absent (ne devrait pas arriver : pick_watchlist l'a déjà filtré
    à la création de la salle)."""
    start_idx = _start_idx(db, room)
    steps = total_steps_of(room)
    out = {}
    for sym in (room.watchlist or []):
        try:
            out[sym] = shared.build_watchlist_series(db, sym, start_idx, steps)
        except RoomError:
            continue
    return out


def price_map(db: Session, room, day_index: int, timeline: dict | None = None, wseries: dict | None = None) -> dict:
    """{symbole: cours au jour day_index} pour tous les actifs tradables de la salle."""
    tl = timeline if timeline is not None else _timeline(db, room)
    ws = wseries if wseries is not None else _watchlist_series(db, room)
    prices = {room.symbol: tl["prices"][min(day_index, len(tl["prices"]) - 1)]}
    for sym, series in ws.items():
        prices[sym] = series["prices"][min(day_index, len(series["prices"]) - 1)]
    return prices


def equity(participant, prices: dict) -> float:
    total = participant.cash
    for symbol, qty in (participant.positions or {}).items():
        price = prices.get(symbol)
        if price is not None:
            total += qty * price
    return total


def score_curve(curve: list[float], initial: float = INITIAL_CASH) -> dict:
    return shared.score_curve(curve, initial)


# ---------- Cycle de vie de la salle ----------
def create_room(
    db: Session,
    host_id: int,
    now: datetime,
    symbol: str | None = None,
    market: str | None = None,
    tick_seconds: int = DEFAULT_TICK_SECONDS,
):
    from app.models.models import Asset, MultiplayerRoom, RoomParticipant

    symbol, rows, start_idx = shared.pick_asset_and_window(db, symbol=symbol, market=market)
    if not market:
        asset = db.query(Asset).filter(Asset.symbol == symbol).first()
        market = getattr(asset.asset_type, "value", asset.asset_type) if asset else "stock"

    shock_day = shared.choose_shock_day(random)
    shock_pct = shared.choose_shock(random)
    steps = shock_day + shared.HORIZON_DAYS
    watchlist = shared.pick_watchlist(db, market, symbol, start_idx, steps)
    code = _generate_code(db)

    room = MultiplayerRoom(
        code=code,
        host_id=host_id,
        market=market,
        symbol=symbol,
        watchlist=watchlist,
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


def _finish_participant(participant, prices: dict, now: datetime) -> None:
    curve = list(participant.equity_curve or []) + [equity(participant, prices)]
    result = score_curve(curve)
    participant.equity_curve = curve
    participant.score = result["score"]
    participant.return_pct = result["return_pct"]
    participant.max_drawdown_pct = result["max_drawdown_pct"]


def trade(db: Session, room, participant, symbol: str, side: str, quantity: float, now: datetime):
    if room.status != "active":
        raise RoomError("Cette salle est terminée")
    if symbol not in set(tradable_symbols(room)):
        raise RoomError("Cet actif n'est pas disponible dans cette salle")
    if not quantity or quantity <= 0:
        raise RoomError("Quantité invalide")
    quantity = round(float(quantity), 6)

    prices = price_map(db, room, room.day_index)
    price = prices.get(symbol)
    if price is None:
        raise RoomError("Cours indisponible pour cet actif")

    positions = dict(participant.positions or {})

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
        symbol=symbol,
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
    symbol: str,
    stop_loss_price: float | None,
    take_profit_price: float | None,
) -> None:
    """Fixe ou efface le stop-loss / take-profit du joueur sur UN actif qu'il détient
    (plusieurs actifs tradables désormais, donc un seuil par actif, stocké dans le JSON
    risk_thresholds)."""
    if room.status != "active":
        raise RoomError("Cette salle est terminée")
    if symbol not in set(tradable_symbols(room)):
        raise RoomError("Cet actif n'est pas disponible dans cette salle")
    held = (participant.positions or {}).get(symbol, 0.0)
    if held <= 0 and (stop_loss_price or take_profit_price):
        raise RoomError("Tu dois détenir une position sur cet actif pour fixer un seuil")
    if stop_loss_price is not None and take_profit_price is not None and stop_loss_price >= take_profit_price:
        raise RoomError("Le seuil de stop-loss doit être inférieur au seuil de take-profit")

    thresholds = dict(participant.risk_thresholds or {})
    if stop_loss_price is None and take_profit_price is None:
        thresholds.pop(symbol, None)
    else:
        thresholds[symbol] = {"stop_loss": stop_loss_price, "take_profit": take_profit_price}
    participant.risk_thresholds = thresholds


def _auto_close_on_risk_thresholds(db: Session, room, participant, prices: dict, day_index: int, now: datetime) -> None:
    """Vend automatiquement la position sur chaque actif dont le nouveau cours a atteint
    le stop-loss ou le take-profit fixé par le joueur pour cet actif — même mécanique
    que le stop-loss/take-profit du trading normal (app.services.order_book), vérifiée
    au rythme du minuteur commun plutôt qu'à chaque vérification périodique du carnet
    d'ordre."""
    thresholds = dict(participant.risk_thresholds or {})
    if not thresholds:
        return
    positions = dict(participant.positions or {})

    from app.models.models import RoomTradeEvent, User

    user = db.get(User, participant.user_id)
    user_name = user.username if user else "Joueur"
    changed = False

    for symbol, seuils in list(thresholds.items()):
        held = positions.get(symbol, 0.0)
        if held <= 0:
            thresholds.pop(symbol, None)
            changed = True
            continue
        price = prices.get(symbol)
        if price is None:
            continue
        stop_loss = seuils.get("stop_loss")
        take_profit = seuils.get("take_profit")
        hit_stop = stop_loss is not None and price <= stop_loss
        hit_take = take_profit is not None and price >= take_profit
        if not (hit_stop or hit_take):
            continue

        positions.pop(symbol, None)
        participant.cash = participant.cash + held * price
        thresholds.pop(symbol, None)
        changed = True

        db.add(RoomTradeEvent(
            room_id=room.id,
            user_id=participant.user_id,
            user_name=user_name,
            symbol=symbol,
            side="sell",
            quantity=held,
            price=price,
            day_index=day_index,
            created_at=now,
            note="stop-loss" if hit_stop else "take-profit",
        ))

    if changed:
        participant.positions = positions
        participant.risk_thresholds = thresholds


def advance_room_tick(db: Session, room, now: datetime) -> bool:
    """Appelé par le job planifié (scheduler). Fait avancer la salle d'un jour si son
    minuteur est échu. Renvoie True si quelque chose a changé (pour notifier les clients)."""
    if room.status != "active":
        return False
    if room.next_tick_at and now < room.next_tick_at:
        return False

    timeline = _timeline(db, room)
    wseries = _watchlist_series(db, room)
    last = len(timeline["prices"]) - 1

    from app.models.models import RoomParticipant

    participants = db.query(RoomParticipant).filter(RoomParticipant.room_id == room.id).all()

    if room.day_index >= last:
        prices = price_map(db, room, room.day_index, timeline, wseries)
        for p in participants:
            _finish_participant(p, prices, now)
        room.status = "finished"
        room.finished_at = now
        room.next_tick_at = None
        return True

    current_prices = price_map(db, room, room.day_index, timeline, wseries)
    for p in participants:
        p.equity_curve = list(p.equity_curve or []) + [equity(p, current_prices)]

    room.day_index += 1
    room.next_tick_at = now + timedelta(seconds=room.tick_seconds)

    new_prices = price_map(db, room, room.day_index, timeline, wseries)
    for p in participants:
        _auto_close_on_risk_thresholds(db, room, p, new_prices, room.day_index, now)

    return True


# ---------- Vue envoyée au navigateur ----------
def build_room_state(db: Session, room, participant, name: str) -> dict:
    from app.models.models import Asset, RoomParticipant, RoomTradeEvent, User

    timeline = _timeline(db, room)
    wseries = _watchlist_series(db, room)
    idx = room.day_index
    shock_index = timeline["shock_index"]
    shock_revealed = idx >= shock_index

    def kind_of(d: int) -> str:
        if d < shock_index:
            return "reel"
        if d == shock_index:
            return "choc"
        return "ia"

    shocked_history = [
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

    names = {a.symbol: a.name for a in db.query(Asset).filter(Asset.symbol.in_(tradable_symbols(room))).all()}

    def asset_entry(symbol: str, series: dict, history: list) -> dict:
        price = series["prices"][min(idx, len(series["prices"]) - 1)]
        prev = series["prices"][min(max(idx - 1, 0), len(series["prices"]) - 1)]
        qty = (participant.positions or {}).get(symbol, 0.0)
        return {
            "symbol": symbol,
            "name": names.get(symbol, symbol),
            "price": price,
            "change_pct": round((price / prev - 1) * 100, 2) if prev else 0.0,
            "quantity": qty,
            "position_value": round(qty * price, 2),
            "history": history,
        }

    assets = [asset_entry(room.symbol, timeline, shocked_history)]
    for sym, series in wseries.items():
        real_history = [
            {
                "time": d + 1,
                "label": series["labels"][d],
                "open": series["opens"][d],
                "high": series["highs"][d],
                "low": series["lows"][d],
                "close": series["prices"][d],
                "volume": series["volumes"][d],
                "kind": "reel",
            }
            for d in range(min(idx + 1, len(series["prices"])))
        ]
        assets.append(asset_entry(sym, series, real_history))

    prices = price_map(db, room, idx, timeline, wseries)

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
            "equity": round(equity(p, prices), 2),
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
            "symbol": t.symbol or room.symbol,
            "side": t.side,
            "quantity": t.quantity,
            "price": round(t.price, 2),
            "day": t.day_index + 1,
            "note": t.note,
        }
        for t in reversed(recent_trades)
    ]

    held_positions = [
        {"symbol": sym, "quantity": qty, "value": round(qty * prices.get(sym, 0.0), 2)}
        for sym, qty in (participant.positions or {}).items()
        if qty
    ]

    state = {
        "room_id": room.id,
        "code": room.code,
        "status": room.status,
        "market": room.market,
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
        "equity": round(equity(participant, prices), 2),
        "initial_cash": INITIAL_CASH,
        "assets": assets,
        "portfolio": held_positions,
        "risk_thresholds": participant.risk_thresholds or {},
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

    from sqlalchemy.exc import SQLAlchemyError

    from app.models.models import MultiplayerRoom
    from app.services import room_ws

    logger = logging.getLogger("multiplayer_room")

    try:
        rooms = db.query(MultiplayerRoom).filter(MultiplayerRoom.status == "active").all()
    except SQLAlchemyError as exc:
        # Table multiplayer_rooms absente (migrations non appliquées) :
        # rien à faire ce tick, mais on le dit une fois proprement.
        db.rollback()
        logger.warning(
            "Tick multiplayer ignoré (table manquante, base à migrer ?) : %s", exc.orig
        )
        return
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

    import logging

    from sqlalchemy.exc import SQLAlchemyError

    from app.core.database import SessionLocal

    db = SessionLocal()
    try:
        run_multiplayer_ticks(db, _dt.utcnow())
    except SQLAlchemyError as exc:
        # Base non migrée (ex : table multiplayer_rooms absente tant que
        # `alembic upgrade head` n'a pas été exécuté) : le scheduler relance ce
        # job toutes les 5 s — on log un avertissement sobre plutôt qu'un
        # traceback complet à chaque tick.
        logging.getLogger("multiplayer_room").warning(
            "Tick multiplayer ignoré (base à migrer ?) : %s", exc.orig
        )
    finally:
        db.close()
