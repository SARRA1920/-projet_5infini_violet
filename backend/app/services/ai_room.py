"""Moteur de la salle Type 3 : le joueur joue normalement sur une vraie courbe de prix,
puis un choc brutal et imprévisible tombe en cours de partie, et l'IA calcule la suite
de la courbe (modèle stochastique calibré par l'IA).

La génération du choc et de la suite IA (GBM calibré) est partagée avec la salle Type 4
(multijoueur) via app.services.shock_timeline — ce module-ci ne gère que le cycle de vie
d'une tentative SOLO (une ligne AiRun par joueur, son propre day_index, son propre cash).
"""
from datetime import datetime

from sqlalchemy.orm import Session

from app.services import shock_timeline as shared

INITIAL_CASH = 100_000.0
# Ré-exportés pour compatibilité (code existant qui importe ai_room.SHOCK_MIN, etc.)
SHOCK_DAY_MIN = shared.SHOCK_DAY_MIN
SHOCK_DAY_MAX = shared.SHOCK_DAY_MAX
HORIZON_DAYS = shared.HORIZON_DAYS
SHOCK_MIN = shared.SHOCK_MIN
SHOCK_MAX = shared.SHOCK_MAX

RoomError = shared.RoomError


def _choose_shock(rng) -> float:
    return shared.choose_shock(rng)


# ---------- Construction déterministe de la trajectoire complète ----------
def _timeline(db: Session, run) -> dict:
    rows = shared.load_series(db, run.symbol)
    dates = [r.date for r in rows]
    try:
        start_idx = dates.index(run.window_start)
    except ValueError:
        raise RoomError("Fenêtre de données introuvable (historique modifié depuis le début de la partie)")
    return shared.build_timeline(db, run.id, run.symbol, rows, start_idx, run.shock_day, run.shock_pct)


# ---------- Valeur et score ----------
def equity(run, timeline: dict) -> float:
    price = timeline["prices"][run.day_index]
    total = run.cash
    for symbol, qty in (run.positions or {}).items():
        total += qty * price
    return total


def score_curve(curve: list[float], initial: float = INITIAL_CASH) -> dict:
    return shared.score_curve(curve, initial)


# ---------- Cycle de vie d'une tentative ----------
def start_run(db: Session, user_id: int, now: datetime, symbol: str | None = None):
    from app.models.models import AiRun
    import random

    symbol, rows, start_idx = shared.pick_asset_and_window(db, symbol)
    shock_day = shared.choose_shock_day(random)
    shock_pct = shared.choose_shock(random)

    return AiRun(
        user_id=user_id,
        symbol=symbol,
        window_start=rows[start_idx].date,
        shock_pct=shock_pct,
        shock_day=shock_day,
        status="active",
        started_at=now,
        day_index=0,  # le joueur commence au tout premier jour reel
        cash=INITIAL_CASH,
        positions={},
        equity_curve=[],
    )


def _finish(run, timeline: dict, status: str, now: datetime) -> None:
    curve = list(run.equity_curve or []) + [equity(run, timeline)]
    result = score_curve(curve)
    run.equity_curve = curve
    run.status = status
    run.finished_at = now
    run.score = result["score"]
    run.return_pct = result["return_pct"]
    run.max_drawdown_pct = result["max_drawdown_pct"]


def _require_active(run):
    if run.status != "active":
        raise RoomError("Cette tentative est terminée")


def close_run(run, now: datetime) -> None:
    """Ferme la tentative avant sa fin, sans la finaliser (pas de score calculé)."""
    if run.status != "active":
        raise RoomError("Cette tentative est déjà terminée")
    run.status = "abandoned"
    run.finished_at = now


def trade(db: Session, run, side: str, quantity: float, now: datetime) -> None:
    _require_active(run)
    timeline = _timeline(db, run)
    if not quantity or quantity <= 0:
        raise RoomError("Quantité invalide")
    quantity = round(float(quantity), 6)
    price = timeline["prices"][run.day_index]
    positions = dict(run.positions or {})
    symbol = run.symbol

    if side == "buy":
        cost = quantity * price
        if cost > run.cash + 1e-6:
            raise RoomError("Liquidités insuffisantes")
        run.cash = run.cash - cost
        positions[symbol] = round(positions.get(symbol, 0.0) + quantity, 6)
    elif side == "sell":
        held = positions.get(symbol, 0.0)
        if quantity > held + 1e-9:
            raise RoomError("Quantité supérieure à celle détenue")
        run.cash = run.cash + quantity * price
        left = round(held - quantity, 6)
        if left <= 0:
            positions.pop(symbol, None)
        else:
            positions[symbol] = left
    else:
        raise RoomError("Sens d'ordre invalide")

    run.positions = positions


def advance(db: Session, run, now: datetime) -> None:
    """Passe au jour suivant ; sur le dernier, termine la partie."""
    _require_active(run)
    timeline = _timeline(db, run)
    last = len(timeline["prices"]) - 1
    if run.day_index >= last:
        _finish(run, timeline, "finished", now)
        return
    run.equity_curve = list(run.equity_curve or []) + [equity(run, timeline)]
    run.day_index += 1


# ---------- Vue envoyée au navigateur ----------
def build_state(db: Session, run, name: str) -> dict:
    timeline = _timeline(db, run)
    idx = run.day_index
    shock_index = timeline["shock_index"]
    shock_revealed = idx >= shock_index  # ne jamais annoncer le choc a l'avance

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
    held = (run.positions or {}).get(run.symbol, 0.0)

    state = {
        "run_id": run.id,
        "status": run.status,
        "symbol": run.symbol,
        "asset_name": name,
        "shock_pct": run.shock_pct if shock_revealed else None,
        "shock_revealed": shock_revealed,
        "day": idx + 1,
        "total_steps": len(timeline["prices"]),
        "label": timeline["labels"][idx],
        "cash": round(run.cash, 2),
        "equity": round(equity(run, timeline), 2),
        "initial_cash": INITIAL_CASH,
        "price": price,
        "quantity": held,
        "history": history,
        "is_last_step": idx >= len(timeline["prices"]) - 1,
        "calibration": timeline["calibration"] if shock_revealed else None,
    }
    if run.status != "active":
        state["result"] = {
            "score": run.score,
            "return_pct": run.return_pct,
            "max_drawdown_pct": run.max_drawdown_pct,
            "completed": run.status == "finished",
        }
    return state
