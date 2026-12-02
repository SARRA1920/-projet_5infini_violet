"""Tests du moteur de backtest : drawdown, win rate, MACD et endpoint /api/backtest/run."""
import math
from datetime import date, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_current_user
from app.core.database import get_db
from app.main import app
from app.models.models import Asset, AssetType, PriceHistory, User, UserRole
from app.services.analysis import _max_drawdown, ema, macd, macd_signal, simulate
from app.services.backtest import BacktestError, run_backtest


# ---------- Drawdown ----------
class TestDrawdown:
    def test_peak_to_trough(self):
        """Sommet 120, creux 90 ensuite : chute de 25 %."""
        assert _max_drawdown([100, 120, 90, 110]) == pytest.approx(25.0)

    def test_only_rising_is_zero(self):
        assert _max_drawdown([100, 101, 102, 103]) == 0.0

    def test_keeps_worst_drop(self):
        """Deux chutes : -10 % puis -20 %. On garde la pire."""
        assert _max_drawdown([100, 90, 100, 80]) == pytest.approx(20.0)


# ---------- Win rate ----------
class TestWinRate:
    def test_one_winner_one_loser(self):
        """Trade 1 : achat 100, vente 110 (gagnant). Trade 2 : achat 110, vente 99 (perdant)."""
        closes = [100, 105, 110, 110, 105, 99, 99]
        signal = [True, True, False, True, True, False, False]
        out = simulate(closes, signal, start=0)
        assert out["trades"] == 2
        assert out["win_rate_pct"] == pytest.approx(50.0)

    def test_open_position_counts_at_last_price(self):
        """Toujours investi de 100 à 120 : un seul trade, gagnant."""
        out = simulate([100, 110, 120], [True, True, True], start=0)
        assert out["trades"] == 1
        assert out["win_rate_pct"] == 100.0

    def test_no_trade_gives_none(self):
        out = simulate([100, 110, 120], [False, False, False], start=0)
        assert out["trades"] == 0
        assert out["win_rate_pct"] is None


# ---------- EMA / MACD ----------
class TestMacd:
    def test_ema_starts_on_simple_average(self):
        """EMA 3 : départ = (1 + 2 + 3) / 3 = 2, puis 4 * 0.5 + 2 * 0.5 = 3."""
        assert ema([1, 2, 3, 4], 3) == [None, None, 2.0, 3.0]

    def test_macd_zero_on_flat_prices(self):
        line, signal = macd([50.0] * 60)
        assert line[-1] == pytest.approx(0.0)
        assert signal[-1] == pytest.approx(0.0)

    def test_signal_defined_after_warmup(self):
        """Ligne MACD dès le jour 26, ligne de signal 9 jours plus tard (index 33)."""
        line, signal = macd([float(i) for i in range(1, 60)])
        assert line[24] is None and line[25] is not None
        assert signal[32] is None and signal[33] is not None

    def test_invested_after_rebound(self):
        """Longue baisse puis forte hausse : le MACD repasse au-dessus du signal."""
        closes = [100 - i for i in range(40)] + [60 + 3 * i for i in range(20)]
        assert macd_signal(closes)[-1] is True


# ---------- run_backtest ----------
def _series(n: int = 300):
    start = date(2024, 1, 1)
    dates = [start + timedelta(days=i) for i in range(n)]
    closes = [100 + 10 * math.sin(i / 15) + i * 0.05 for i in range(n)]
    return dates, closes


class TestRunBacktest:
    @pytest.mark.parametrize("strategy", ["hold", "sma_cross", "rsi", "macd"])
    def test_all_strategies_run(self, strategy):
        dates, closes = _series()
        out = run_backtest(dates, closes, strategy)
        assert len(out["dates"]) == len(out["curve"])
        assert out["curve"][0] == 10000.0

    def test_date_range_is_respected(self):
        dates, closes = _series()
        out = run_backtest(dates, closes, "macd", start_date=dates[100], end_date=dates[200])
        assert out["dates"][0] == dates[100]
        assert out["dates"][-1] == dates[200]

    def test_hold_return_matches_prices(self):
        dates, closes = _series()
        out = run_backtest(dates, closes, "hold")
        assert out["return_pct"] == pytest.approx((closes[-1] / closes[0] - 1) * 100)

    def test_bad_params_raise(self):
        dates, closes = _series()
        with pytest.raises(BacktestError):
            run_backtest(dates, closes, "sma_cross", params={"short": 50, "long": 20})

    def test_too_short_history_raises(self):
        dates, closes = _series(20)
        with pytest.raises(BacktestError):
            run_backtest(dates, closes, "sma_cross")


# ---------- Endpoint ----------
@pytest.fixture
def client(db):
    asset = Asset(symbol="AAPL", name="Apple Inc.", asset_type=AssetType.STOCK)
    db.add(asset)
    db.flush()
    dates, closes = _series()
    for d, c in zip(dates, closes):
        price = Decimal(str(round(c, 4)))
        db.add(PriceHistory(asset_id=asset.id, date=d, open=price, high=price,
                            low=price, close=price, volume=1000))
    user = User(email="bt@example.com", username="btuser", hashed_password="x", role=UserRole.USER)
    db.add(user)
    db.flush()
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: user
    yield TestClient(app)
    app.dependency_overrides.clear()


class TestEndpoint:
    def test_run_macd(self, client):
        r = client.post("/api/backtest/run", json={"symbol": "aapl", "strategy": "macd"})
        assert r.status_code == 200
        body = r.json()
        assert body["symbol"] == "AAPL"
        assert len(body["dates"]) == len(body["curve"])
        assert body["trades"] >= 1
        assert 0 <= body["win_rate_pct"] <= 100

    def test_unknown_symbol_404(self, client):
        r = client.post("/api/backtest/run", json={"symbol": "ZZZ", "strategy": "hold"})
        assert r.status_code == 404

    def test_unknown_strategy_422(self, client):
        r = client.post("/api/backtest/run", json={"symbol": "AAPL", "strategy": "magic"})
        assert r.status_code == 422

    def test_bad_dates_422(self, client):
        r = client.post("/api/backtest/run", json={
            "symbol": "AAPL", "strategy": "hold",
            "start_date": "2024-06-01", "end_date": "2024-01-01",
        })
        assert r.status_code == 422