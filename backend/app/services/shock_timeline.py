"""Logique de choc + suite calculée par l'IA (GBM calibré), PARTAGÉE entre :
- la salle Type 3 (ai_room.py) : un seul joueur, sa propre trajectoire ;
- la salle Type 4 (multiplayer_room.py) : plusieurs joueurs, la MÊME trajectoire.

Isolé ici pour que les deux salles utilisent exactement le même calcul de choc et de
calibration GBM/IA (pas deux implémentations qui pourraient diverger avec le temps).
"""
import random
from datetime import datetime

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.actuarial.stochastic import gbm

SHOCK_DAY_MIN = 15      # le choc peut tomber au plus tôt le 15e jour réel joué
SHOCK_DAY_MAX = 30      # ... et au plus tard le 30e
HORIZON_DAYS = 20       # jours générés par l'IA après le choc
SHOCK_MIN = 0.12        # chute minimale au jour du choc (12 %)
SHOCK_MAX = 0.35        # chute maximale (35 %)


class RoomError(Exception):
    """Action refusée (message affichable au joueur)."""


# ---------- Sélection de l'actif et de la fenêtre réelle ----------
def eligible_assets(db: Session, market: str | None = None) -> list:
    from app.models.models import Asset, PriceHistory

    query = select(Asset)
    if market:
        query = query.where(Asset.asset_type == market)
    assets = db.scalars(query).all()
    out = []
    for a in assets:
        n = db.scalar(select(func.count(PriceHistory.id)).where(PriceHistory.asset_id == a.id))
        if n and n >= SHOCK_DAY_MAX + 5:
            out.append(a)
    return out


def available_markets(db: Session) -> list[dict]:
    """Marches (types d'actifs) ayant au moins un actif eligible, avec le compte - pour
    que le lobby propose uniquement des marches reellement jouables."""
    counts: dict[str, int] = {}
    for a in eligible_assets(db):
        t = getattr(a.asset_type, "value", a.asset_type)
        counts[t] = counts.get(t, 0) + 1
    return [{"market": k, "count": v} for k, v in counts.items()]


def load_series(db: Session, symbol: str):
    from app.models.models import Asset, PriceHistory

    asset = db.scalar(select(Asset).where(Asset.symbol == symbol))
    if asset is None:
        raise RoomError("Actif inconnu")
    rows = db.scalars(
        select(PriceHistory).where(PriceHistory.asset_id == asset.id).order_by(PriceHistory.date)
    ).all()
    if len(rows) < SHOCK_DAY_MAX + 5:
        raise RoomError("Pas assez d'historique sur cet actif pour une salle IA")
    return rows


def list_eligible_assets(db: Session) -> list[dict]:
    """Liste des actifs ayant assez d'historique pour une salle IA (Type 3 ou 4), avec leur
    type (action / obligation / matière première / devise) pour que le front puisse les
    regrouper par marché."""
    assets = eligible_assets(db)
    return [
        {"symbol": a.symbol, "name": a.name, "asset_type": getattr(a.asset_type, "value", a.asset_type)}
        for a in assets
    ]


def pick_asset_and_window(db: Session, symbol: str | None = None, market: str | None = None):
    """Renvoie (symbol, rows, start_idx) : un actif (choisi ou tiré au hasard, au besoin
    restreint à un marché) et une fenêtre de départ aléatoire ayant assez de recul."""
    if symbol:
        rows = load_series(db, symbol)
    else:
        assets = eligible_assets(db, market=market)
        if not assets:
            raise RoomError("Aucun actif n'a assez d'historique pour une salle IA sur ce marché")
        asset = random.choice(assets)
        symbol = asset.symbol
        rows = load_series(db, symbol)
    hi = len(rows) - SHOCK_DAY_MAX
    if hi <= 0:
        raise RoomError("Pas assez d'historique sur cet actif pour une salle IA")
    start_idx = random.randint(0, hi - 1)
    return symbol, rows, start_idx


def choose_shock(rng: random.Random) -> float:
    """La génération du choc elle-même : un seul endroit à remplacer si Sarra veut
    brancher sa propre logique plus tard."""
    return round(rng.uniform(SHOCK_MIN, SHOCK_MAX), 3)


def choose_shock_day(rng: random.Random) -> int:
    return rng.randint(SHOCK_DAY_MIN, SHOCK_DAY_MAX)


# ---------- Calibration IA : GBM + signal du module de prédiction ----------
def calibrate(db: Session, symbol: str, pre_shock_closes: list[float]) -> dict:
    stats = gbm.calibrate(np.array(pre_shock_closes))
    mu_hist = stats["mu"]
    sigma = stats["sigma"] * 1.25  # volatilité relevée après un choc (régime plus agité)

    prediction_used = False
    predicted_return = None
    confidence = None
    note = "Dérive basée uniquement sur la tendance réelle pré-choc (signal IA indisponible)."
    mu_final = mu_hist

    try:
        from app.ia import prediction as ia_prediction

        horizon = min(30, HORIZON_DAYS)
        result = ia_prediction.predict(db, symbol, horizon=horizon)
        predicted_return = result.predicted_return
        confidence = result.confidence
        mu_signal = (predicted_return / horizon) * 252  # annualisé, approximation
        mu_final = 0.5 * mu_hist + 0.5 * mu_signal
        prediction_used = True
        note = (
            "Dérive = moyenne entre la tendance réelle pré-choc et le signal du module de "
            "prédiction IA. Limite importante : ce module prédit toujours à partir de "
            "l'historique le plus récent de l'actif (il ne peut pas se replacer juste après "
            "un choc fictif) — c'est donc un indicateur de régime général, pas une vraie "
            "prévision du rebond lui-même."
        )
    except (ValueError, ImportError) as exc:
        note += f" ({exc})"

    return {
        "mu_annualise": round(mu_final, 4),
        "sigma_annualise": round(sigma, 4),
        "mu_historique_pre_choc": round(mu_hist, 4),
        "prediction_ia_utilisee": prediction_used,
        "rendement_predit_ia": round(predicted_return, 4) if predicted_return is not None else None,
        "confiance_ia": round(confidence, 2) if confidence is not None else None,
        "note": note,
    }


# ---------- Construction déterministe de la trajectoire complète ----------
MAX_WATCHLIST_EXTRA = 6  # actifs supplementaires (en plus de celui qui subit le choc)


def pick_watchlist(db: Session, market: str, shocked_symbol: str, start_idx: int, total_steps: int) -> list[str]:
    """Choisit jusqu'à MAX_WATCHLIST_EXTRA autres actifs du même marché, tradables en
    parallèle de l'actif qui subit le choc (sur leurs vraies données, sans choc ni IA).
    On ne garde que ceux qui ont au moins `start_idx` jours d'historique (pour pouvoir
    démarrer à la même fenêtre) ; s'ils manquent de jours vers la fin, on tient simplement
    leur dernier cours connu (voir build_watchlist_series)."""
    candidates = [
        a for a in eligible_assets(db, market=market)
        if a.symbol != shocked_symbol
    ]
    usable = []
    for a in candidates:
        try:
            rows = load_series(db, a.symbol)
        except RoomError:
            continue
        if len(rows) > start_idx:
            usable.append(a.symbol)
    random.shuffle(usable)
    return usable[:MAX_WATCHLIST_EXTRA]


def build_watchlist_series(db: Session, symbol: str, start_idx: int, total_steps: int) -> dict:
    """Série réelle (pas de choc, pas d'IA) pour un actif de la watchlist : les
    `total_steps` jours de cours réels à partir de `start_idx`. Si l'actif n'a plus
    assez d'historique vers la fin, son dernier cours connu est simplement maintenu
    (aplat) plutôt que d'inventer des données - limitation assumée et documentée."""
    rows = load_series(db, symbol)
    sub = rows[start_idx : start_idx + total_steps]
    if not sub:
        raise RoomError("Pas assez d'historique pour cet actif à cette fenêtre")
    labels = [r.date.isoformat() for r in sub]
    opens = [float(r.open) for r in sub]
    highs = [float(r.high) for r in sub]
    lows = [float(r.low) for r in sub]
    closes = [float(r.close) for r in sub]
    volumes = [int(r.volume) if r.volume else 0 for r in sub]

    missing = total_steps - len(sub)
    if missing > 0:
        last_label = labels[-1] if labels else ""
        last_o, last_h, last_l, last_c, last_v = opens[-1], highs[-1], lows[-1], closes[-1], volumes[-1]
        for i in range(missing):
            labels.append(f"{last_label} +{i + 1}j")
            opens.append(last_o)
            highs.append(last_h)
            lows.append(last_l)
            closes.append(last_c)
            volumes.append(last_v)

    return {"labels": labels, "opens": opens, "highs": highs, "lows": lows, "prices": closes, "volumes": volumes}


def build_timeline(
    db: Session,
    seed: int,
    symbol: str,
    rows,
    start_idx: int,
    shock_day: int,
    shock_pct: float,
    horizon_days: int = HORIZON_DAYS,
) -> dict:
    """Construit la trajectoire complète (réel + choc + suite IA), toujours identique
    pour les mêmes (seed, symbol, rows, start_idx, shock_day, shock_pct)."""
    shock_index = shock_day - 1  # position 0-based du jour du choc

    pre = rows[start_idx : start_idx + shock_day]
    labels = [r.date.isoformat() for r in pre[:-1]]
    opens = [float(r.open) for r in pre[:-1]]
    highs = [float(r.high) for r in pre[:-1]]
    lows = [float(r.low) for r in pre[:-1]]
    closes = [float(r.close) for r in pre[:-1]]
    volumes = [int(r.volume) if r.volume else 0 for r in pre[:-1]]
    avg_volume = (sum(volumes) / len(volumes)) if volumes else 0.0

    # Le jour du choc remplace le vrai cours de ce jour-là par la chute brutale.
    last_real_close = closes[-1] if closes else float(pre[0].open)
    shock_close = round(last_real_close * (1 - shock_pct), 3)
    labels.append(f"{pre[-1].date.isoformat()} · choc")
    opens.append(last_real_close)
    highs.append(last_real_close)
    lows.append(shock_close)
    closes.append(shock_close)
    volumes.append(round(avg_volume))

    calibration = calibrate(db, symbol, closes[:shock_index])

    paths, _times = gbm.simulate(
        s0=shock_close,
        mu=calibration["mu_annualise"],
        sigma=calibration["sigma_annualise"],
        horizon=horizon_days * gbm.DAILY_DT,
        steps=horizon_days,
        n_simulations=1,
        seed=seed,
    )
    ai_closes = paths[0][1:].tolist()  # on saute s0 (= le choc, déjà enregistré)

    rng = random.Random((seed or 0) * 7919 + 3)
    prev_close = shock_close
    for i, c in enumerate(ai_closes):
        c = round(float(c), 3)
        o = prev_close
        spread = abs(c - o) * 0.2 + 0.001
        h = max(o, c) + rng.uniform(0, spread)
        l = max(min(o, c) - rng.uniform(0, spread), 0.01)
        v = max(0, round(avg_volume * rng.uniform(0.6, 1.3)))
        labels.append(f"{pre[-1].date.isoformat()} +{i + 1}j (IA)")
        opens.append(round(o, 3))
        highs.append(round(h, 3))
        lows.append(round(l, 3))
        closes.append(c)
        volumes.append(v)
        prev_close = c

    return {
        "labels": labels,
        "opens": opens,
        "highs": highs,
        "lows": lows,
        "prices": closes,
        "volumes": volumes,
        "shock_index": shock_index,
        "calibration": calibration,
    }


def score_curve(curve: list[float], initial: float) -> dict:
    final = curve[-1] if curve else initial
    peak = initial
    worst = 0.0
    for value in curve:
        peak = max(peak, value)
        worst = max(worst, (peak - value) / peak * 100)
    ret = (final / initial - 1) * 100
    return {
        "return_pct": round(ret, 2),
        "max_drawdown_pct": round(worst, 2),
        "score": round(ret - worst / 2, 2),
        "final_equity": round(final, 2),
    }
