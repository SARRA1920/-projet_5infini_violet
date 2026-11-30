"""Corrélation sentiment des news ↔ rendements réels, actif par actif.

Question à laquelle répond ce module : « à quoi sert le sentiment, mesurablement ? »
Réponse : on superpose le score moyen des titres de news **par jour de
publication** aux rendements quotidiens du titre **du même jour**, et on
calcule Pearson + Spearman sur les jours communs.

Honnêteté méthodologique (assumée et affichée) :
- les flux RSS ne couvrent que quelques jours (Yahoo Finance renvoie les
  titres récents) — la corrélation porte donc sur un petit nombre de points ;
- la corrélation est **concomitante** (sentiment du jour vs rendement du
  jour) : elle montre que le sentiment CAPTE l'information du marché, pas
  qu'il la PRÉDIT. La valeur prédictive, elle, passe par le score de
  l'agent (pondération 20 %) et le backtest.
- Spearman est calculé sans scipy (rangs + Pearson des rangs) : zéro
  dépendance nouvelle.

Sources réutilisées à l'identique : `news_feed._asset_items` (flux RSS du
ticker, repli Google News, caches 20 min — aucune requête réseau nouvelle)
et le filtre par alias de `sentiment.py` (aucun titre hors sujet).
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.models import Asset, PriceHistory

from . import sentiment as sent
from . import news_feed as feed

# Nombre maximal de jours de chevauchement analysés (les RSS ne couvrent pas
# plus, et une fenêtre courte est plus honnête qu'un historique fabriqué).
_MAX_DAYS = 10
# En dessous de 3 points communs, aucune corrélation n'est présentable.
_MIN_POINTS = 3


@dataclass
class CorrelationPoint:
    day: str                 # ISO (yyyy-mm-dd)
    sentiment: float         # score moyen des titres du jour (-1..+1)
    ret: float               # rendement du jour (fraction)
    n_headlines: int


@dataclass
class CorrelationResult:
    symbol: str
    pearson: float | None
    spearman: float | None
    n_days: int
    sufficient: bool
    note: str
    points: list[CorrelationPoint] = field(default_factory=list)


def _spearman(x: list[float], y: list[float]) -> float:
    """Spearman sans scipy : rangs moyens (ex-aequo) + Pearson des rangs."""
    def _ranks(vals: np.ndarray) -> np.ndarray:
        order = np.argsort(vals, kind="mergesort")
        ranks = np.empty(len(vals), dtype=float)
        sorted_vals = vals[order]
        i = 0
        while i < len(vals):
            j = i
            while j + 1 < len(vals) and sorted_vals[j + 1] == sorted_vals[i]:
                j += 1
            ranks[order[i : j + 1]] = (i + j) / 2.0   # ex-aequo → rang moyen
            i = j + 1
        return ranks

    rx, ry = _ranks(np.asarray(x)), _ranks(np.asarray(y))
    rx -= rx.mean()
    ry -= ry.mean()
    denom = float(np.sqrt((rx ** 2).sum() * (ry ** 2).sum()))
    return float((rx * ry).sum() / denom) if denom > 0 else 0.0


def _pearson(x: list[float], y: list[float]) -> float:
    xa, ya = np.asarray(x), np.asarray(y)
    xa -= xa.mean()
    ya -= ya.mean()
    denom = float(np.sqrt((xa ** 2).sum() * (ya ** 2).sum()))
    return float((xa * ya).sum() / denom) if denom > 0 else 0.0


def sentiment_return_correlation(db: Session, symbol: str) -> CorrelationResult:
    """Corrélation concomitante sentiment (news du jour) vs rendement du jour."""
    sym = symbol.strip().upper()
    asset = db.scalar(select(Asset).where(Asset.symbol == sym))
    if asset is None:
        raise ValueError(f"Actif inconnu : {symbol}")

    # 1. Titres datés du flux de l'actif (cache news_feed partagé — aucun
    #    appel réseau supplémentaire si le fil a déjà été agrégé).
    company_name = asset.name if asset else None
    raw_items: list[dict] = []
    try:
        raw_items = feed._asset_items(sym, company_name)
    except Exception:
        raw_items = []          # réseau coupé : points de news vides

    # 2. Filtrage par alias (identique à sentiment.fetch_headlines).
    aliases = sent._aliases_for(sym, company_name)
    patterns = (
        [re.compile(rf"\b{re.escape(a)}s?\b") for a in aliases] if aliases else None
    )
    daily_scores: dict[date, list[float]] = defaultdict(list)
    for entry in raw_items:
        title = (entry.get("title") or "").strip()
        published = entry.get("published")
        if not title or published is None:
            continue
        if patterns is not None:
            norm = sent._strip_accents(title.lower())
            if not any(p.search(norm) for p in patterns):
                continue
        day = published.date()
        daily_scores[day].append(sent.analyze_sentiment(title).score)

    # 3. Rendements quotidiens réels (les ~15 derniers jours suffisent).
    rows = db.execute(
        select(PriceHistory.date, PriceHistory.close)
        .where(PriceHistory.asset_id == asset.id)
        .order_by(PriceHistory.date.desc())
        .limit(_MAX_DAYS + 5)
    ).all()
    series = sorted([(r.date, float(r.close)) for r in rows])
    returns_by_day: dict[date, float] = {}
    for i in range(1, len(series)):
        day, prev = series[i][0], series[i - 1][1]
        if prev > 0:
            returns_by_day[day] = series[i][1] / prev - 1.0

    # 4. Chevauchement : jours avec des news ET un rendement.
    common = sorted(set(daily_scores) & set(returns_by_day))[-_MAX_DAYS:]
    points = [
        CorrelationPoint(
            day=d.isoformat(),
            sentiment=float(np.mean(daily_scores[d])),
            ret=returns_by_day[d],
            n_headlines=len(daily_scores[d]),
        )
        for d in common
    ]

    if len(points) < _MIN_POINTS:
        return CorrelationResult(
            symbol=sym,
            pearson=None,
            spearman=None,
            n_days=len(points),
            sufficient=False,
            note=(
                f"Pas assez de jours de chevauchement entre les news datées et les cours "
                f"({len(points)} point(s), minimum {_MIN_POINTS}). Les flux RSS ne couvrent "
                "que quelques jours : relancez après quelques sessions d'utilisation — "
                "le fil des actus enrichit l'échantillon au fil du temps."
            ),
            points=points,
        )

    xs = [p.sentiment for p in points]
    ys = [p.ret for p in points]
    pearson = _pearson(xs, ys)
    spearman = _spearman(xs, ys)
    strength = (
        "forte" if abs(spearman) >= 0.6
        else "modérée" if abs(spearman) >= 0.3
        else "faible"
    )
    direction = "positive" if spearman >= 0 else "négative"
    note = (
        f"Corrélation {strength} {direction} sur {len(points)} jours communs : le sentiment "
        "des news CAPTE l'information du jour (relation concomitante). C'est ce qui justifie "
        "sa pondération (20 %) dans l'agent — la valeur PRÉDICTIVE, elle, se mesure au "
        "backtest walk-forward et à la page Précision."
    )
    return CorrelationResult(
        symbol=sym,
        pearson=pearson,
        spearman=spearman,
        n_days=len(points),
        sufficient=True,
        note=note,
        points=points,
    )
