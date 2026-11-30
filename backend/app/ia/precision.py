"""Suivi de précision des prédictions : « votre IA est fiable à combien ? »

Chaque appel à /predict est **logué** (symbole, horizon, rendement prédit,
cours du jour), puis **résolu** dès que le prix réel à J+horizon existe dans
price_history : rendement réalisé, signe prédit correct ou non. La page
Précision agrège ensuite le taux de réussite directionnel, l'erreur moyenne
absolue et le coefficient d'information (Spearman prédit/réel).

Stockage : **JSONL** (`backend/app/ia/data/predictions_log.jsonl`), une ligne
JSON par prédiction. Choix délibéré : aucune migration Alembic à coordonner
avec les autres modules, et le volume docker `./backend:/app` persiste le
fichier sur la machine hôte. Résolution **paresseuse** : à chaque lecture des
stats, les prédictions arrivées à échéance sont comparées aux cours — aucun
scheduler à démarrer, aucun ordre d'appel à garantir.

Anti-spam : une seule ligne par (symbole, horizon, jour de prédiction) —
rafraîchir dix fois la page Prédiction ne crée qu'un point de mesure.

Conventions identiques au reste du module : rendements en fractions
(0.023 = +2,3 %), signe = direction. « correct » = signe(prédit) ==
signe(réel) et rendement prédit non nul (sinon None : pas de pari directionnel).
"""

from __future__ import annotations

import json
import os
import threading
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.models import Asset, PriceHistory

# Fichier de log (une ligne JSON par prédiction). Surchargable pour les tests.
_LOG_PATH = Path(
    os.getenv(
        "IA_PRECISION_LOG",
        str(Path(__file__).parent / "data" / "predictions_log.jsonl"),
    )
)
_MAX_ROWS = 5000            # garde-fou taille : ~5 ans de prédictions quotidiennes
_LOCK = threading.Lock()    # FastAPI sert les routes sync dans un thread pool


# ---------------------------------------------------------------------------
# Lecture / écriture atomique du JSONL
# ---------------------------------------------------------------------------


def _read_rows() -> list[dict]:
    if not _LOG_PATH.exists():
        return []
    rows: list[dict] = []
    try:
        with _LOG_PATH.open("r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    continue    # ligne tronquée (crash) : on ignore, pas fatal
    except OSError:
        return []
    return rows


def _write_rows(rows: list[dict]) -> None:
    """Écriture atomique : tmp + rename (jamais de fichier à moitié écrit)."""
    _LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = _LOG_PATH.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    os.replace(tmp, _LOG_PATH)


def reset_log() -> None:
    """Vide le log (utilisé par les tests)."""
    with _LOCK:
        if _LOG_PATH.exists():
            _LOG_PATH.unlink()


# ---------------------------------------------------------------------------
# Journalisation (appelée par l'endpoint /predict) et résolution paresseuse
# ---------------------------------------------------------------------------


def log_prediction(
    db: Session,
    symbol: str,
    horizon: int,
    predicted_return: float,
    last_close: float,
) -> bool:
    """Logue une prédiction (une seule par symbole/horizon/jour).

    Renvoie True si une ligne a été créée, False si un point de mesure
    existait déjà pour ce jour (rafraîchissement de page). Ne lève jamais :
    le suivi ne doit JAMAIS faire échouer une prédiction.
    """
    try:
        asset = db.scalar(select(Asset).where(Asset.symbol == symbol.strip().upper()))
        if asset is None:
            return False
        price_date = db.scalar(
            select(PriceHistory.date)
            .where(PriceHistory.asset_id == asset.id)
            .order_by(PriceHistory.date.desc())
            .limit(1)
        )
        if price_date is None:
            return False
        today = date.today().isoformat()
        with _LOCK:
            rows = _read_rows()
            for row in rows:
                if (
                    row.get("symbol") == asset.symbol
                    and row.get("horizon") == horizon
                    and str(row.get("created_at", "")).startswith(today)
                ):
                    return False
            rows.append({
                "id": uuid.uuid4().hex[:12],
                "symbol": asset.symbol,
                "horizon": int(horizon),
                "price_date": price_date.isoformat(),
                "predicted_return": float(predicted_return),
                "last_close": float(last_close),
                "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
                "resolved_at": None,
                "actual_return": None,
                "correct": None,
            })
            _write_rows(rows[-_MAX_ROWS:])
        return True
    except Exception:
        return False


def resolve_pending(db: Session) -> int:
    """Résout les prédictions arrivées à échéance contre les cours réels.

    Une prédiction est résolue dès que price_history contient un cours à (ou
    après) price_date + horizon jours ouvrés approximés par jours calendaires
    — on prend le premier cours DISPONIBLE à cette date ou après (week-ends,
    jours fériés). Renvoie le nombre de lignes résolues lors de cet appel.
    """
    resolved = 0
    with _LOCK:
        rows = _read_rows()
        pending = [r for r in rows if r.get("resolved_at") is None]
        if not pending:
            return 0
        # Cache des séries (date → close) par symbole, une seule requête/symbole.
        series_cache: dict[str, list[tuple[date, float]]] = {}
        for row in pending:
            symbol = row.get("symbol")
            if symbol not in series_cache:
                asset = db.scalar(select(Asset).where(Asset.symbol == symbol))
                if asset is None:
                    continue
                series_cache[symbol] = [
                    (r.date, float(r.close))
                    for r in db.execute(
                        select(PriceHistory.date, PriceHistory.close)
                        .where(PriceHistory.asset_id == asset.id)
                        .order_by(PriceHistory.date)
                    ).all()
                ]
            series = series_cache[symbol]
            if not series:
                continue
            try:
                price_date = date.fromisoformat(row["price_date"])
            except (KeyError, ValueError):
                # Ligne corrompue : marquée résolue sans résultat pour ne pas
                # bloquer le fichier indéfiniment.
                row["resolved_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
                resolved += 1
                continue
            target = price_date + timedelta(days=int(row.get("horizon", 5)))
            close_at = _close_on_or_before(series, price_date)
            close_target = _close_on_or_after(series, target)
            if close_at is None or close_target is None or close_at <= 0:
                continue    # pas encore de cours : résolution plus tard
            actual = close_target / close_at - 1.0
            predicted = float(row.get("predicted_return", 0.0))
            row["actual_return"] = actual
            row["correct"] = (
                (predicted > 0 and actual > 0) or (predicted < 0 and actual < 0)
            ) if predicted != 0.0 else None
            row["resolved_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
            resolved += 1
        if resolved:
            _write_rows(rows)
    return resolved


def _close_on_or_before(series: list[tuple[date, float]], day: date) -> float | None:
    """Dernier cours connu à `day` ou avant (le jour de prédiction est ouvré)."""
    best: float | None = None
    for d, close in series:
        if d <= day:
            best = close
        else:
            break
    return best


def _close_on_or_after(series: list[tuple[date, float]], day: date) -> float | None:
    """Premier cours disponible à `day` ou après (week-ends, jours fériés)."""
    for d, close in series:
        if d >= day:
            return close
    return None


# ---------------------------------------------------------------------------
# Statistiques agrégées pour la page « Précision »
# ---------------------------------------------------------------------------


def precision_stats(
    db: Session,
    symbol: str | None = None,
    horizon: int | None = None,
) -> dict:
    """Résout ce qui peut l'être puis agrège les métriques de précision.

    - **hit_rate** : part de prédictions dont le SIGNE était correct — la
      seule promesse honnête d'un modèle (prédire la direction, pas le centime) ;
    - **mean_abs_error** : erreur moyenne absolue en points de pourcentage
      d'écart (|prédit − réel|), pour situer l'amplitude ;
    - **information_coefficient** : Spearman(prédit, réel) sur les résolues —
      positif = le modèle CLASSE correctement les jours, même si le niveau
      est décalé ;
    - **by_symbol** : taux de réussite par actif (où l'agent marche-t-il ?).
    """
    resolve_pending(db)
    with _LOCK:
        rows = _read_rows()
    if symbol:
        rows = [r for r in rows if r.get("symbol") == symbol.upper()]
    if horizon:
        rows = [r for r in rows if r.get("horizon") == int(horizon)]

    resolved = [r for r in rows if r.get("actual_return") is not None]
    n_total, n_res = len(rows), len(resolved)

    hit_rate = None
    if n_res:
        judged = [r for r in resolved if r.get("correct") is not None]
        if judged:
            hit_rate = sum(1 for r in judged if r["correct"]) / len(judged)

    mae = None
    avg_predicted = avg_actual = None
    preds, actuals = [], []
    if n_res:
        errors = [abs(float(r["predicted_return"]) - float(r["actual_return"])) for r in resolved]
        mae = float(np.mean(errors))
        avg_predicted = float(np.mean([float(r["predicted_return"]) for r in resolved]))
        avg_actual = float(np.mean([float(r["actual_return"]) for r in resolved]))
        preds = [float(r["predicted_return"]) for r in resolved]
        actuals = [float(r["actual_return"]) for r in resolved]

    ic = None
    if len(preds) >= 5 and np.std(preds) > 0 and np.std(actuals) > 0:
        ic = _spearman(preds, actuals)

    by_symbol: dict[str, dict] = {}
    for r in resolved:
        entry = by_symbol.setdefault(r["symbol"], {"n_resolved": 0, "n_correct": 0})
        entry["n_resolved"] += 1
        if r.get("correct"):
            entry["n_correct"] += 1
    by_symbol_list = [
        {
            "symbol": sym,
            "n_resolved": e["n_resolved"],
            "hit_rate": e["n_correct"] / e["n_resolved"] if e["n_resolved"] else None,
        }
        for sym, e in sorted(by_symbol.items())
    ]

    rows_sorted = sorted(rows, key=lambda r: r.get("created_at", ""), reverse=True)
    return {
        "symbol": symbol.upper() if symbol else None,
        "horizon": horizon,
        "n_logged": n_total,
        "n_resolved": n_res,
        "n_pending": n_total - n_res,
        "hit_rate": hit_rate,
        "mean_abs_error": mae,
        "information_coefficient": ic,
        "avg_predicted": avg_predicted,
        "avg_actual": avg_actual,
        "by_symbol": by_symbol_list,
        "recent": rows_sorted[:30],
    }


def _spearman(x: list[float], y: list[float]) -> float:
    """Spearman sans dépendance scipy : rangs + Pearson sur les rangs."""
    def _ranks(vals: list[float]) -> np.ndarray:
        order = np.argsort(vals)
        ranks = np.empty(len(vals), dtype=float)
        ranks[order] = np.arange(len(vals), dtype=float)
        return ranks

    rx, ry = _ranks(x), _ranks(y)
    rx -= rx.mean()
    ry -= ry.mean()
    denom = float(np.sqrt((rx ** 2).sum() * (ry ** 2).sum()))
    return float((rx * ry).sum() / denom) if denom > 0 else 0.0
