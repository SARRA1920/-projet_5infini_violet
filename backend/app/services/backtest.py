"""Moteur de backtest : rejoue une stratégie sur une plage de dates de price_history.

Les indicateurs et la simulation viennent de services/analysis.py ; ce module
choisit la stratégie, découpe la période et renvoie les résultats.
"""
from datetime import date

from app.services.analysis import (
    crossover_signal,
    macd_signal,
    rsi_signal,
    simulate,
)

# Nom de la stratégie -> libellé affiché
STRATEGIES = {
    "hold": "Acheter et garder",
    "sma_cross": "Croisement de moyennes mobiles",
    "rsi": "RSI (achat < seuil bas, vente > seuil haut)",
    "macd": "MACD (croisement ligne / signal)",
}


class BacktestError(ValueError):
    """Paramètres ou historique qui ne permettent pas de lancer le backtest."""


def _signal_and_warmup(strategy: str, closes: list[float], params: dict) -> tuple[list[bool | None], int]:
    """Renvoie le signal de la stratégie et le nombre de jours de « chauffe » des indicateurs."""
    if strategy == "hold":
        return [True] * len(closes), 0
    if strategy == "sma_cross":
        short, long_ = params.get("short", 20), params.get("long", 50)
        if short >= long_:
            raise BacktestError("La moyenne courte doit être plus petite que la moyenne longue")
        return crossover_signal(closes, short, long_), long_ - 1
    if strategy == "rsi":
        period = params.get("rsi_period", 14)
        low, high = params.get("rsi_low", 30), params.get("rsi_high", 70)
        if low >= high:
            raise BacktestError("Le seuil bas du RSI doit être plus petit que le seuil haut")
        return rsi_signal(closes, period, low, high), period
    if strategy == "macd":
        fast, slow, sig = params.get("fast", 12), params.get("slow", 26), params.get("signal", 9)
        if fast >= slow:
            raise BacktestError("L'EMA rapide doit être plus courte que l'EMA lente")
        return macd_signal(closes, fast, slow, sig), slow + sig - 2
    raise BacktestError(f"Stratégie inconnue : {strategy}")


def run_backtest(
    dates: list[date],
    closes: list[float],
    strategy: str,
    start_date: date | None = None,
    end_date: date | None = None,
    params: dict | None = None,
    capital: float = 10000.0,
) -> dict:
    """Rejoue `strategy` entre `start_date` et `end_date`.

    Les indicateurs sont calculés sur tout l'historique disponible jusqu'à
    `end_date` : le signal est donc déjà défini au premier jour de la période,
    sans utiliser de cours futurs.
    """
    params = params or {}
    if end_date is not None:
        keep = [i for i, d in enumerate(dates) if d <= end_date]
        dates, closes = [dates[i] for i in keep], [closes[i] for i in keep]

    signal, warmup = _signal_and_warmup(strategy, closes, params)

    start = warmup
    if start_date is not None:
        first_in_range = next((i for i, d in enumerate(dates) if d >= start_date), len(dates))
        start = max(start, first_in_range)
    if len(closes) < start + 2:
        raise BacktestError("Historique insuffisant sur cette période pour cette stratégie")

    out = simulate(closes, signal, start, capital)
    return {
        "strategy": strategy,
        "label": STRATEGIES[strategy],
        "dates": dates[start:],
        "curve": out["curve"],
        "final_capital": out["curve"][-1],
        "return_pct": out["return_pct"],
        "max_drawdown_pct": out["max_drawdown_pct"],
        "win_rate_pct": out["win_rate_pct"],
        "trades": out["trades"],
        "time_in_market_pct": out["time_in_market_pct"],
    }