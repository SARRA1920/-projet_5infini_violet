"""Tests de la v4 du module IA : baseline excédentaire, stratégies nommées,
suivi de précision, résumé d'actualités, corrélation sentiment-rendement.

Complète la suite existante (test_ia_prediction, test_ia_backtest_walkforward,
test_ia_improvements, test_ia_api) sans la modifier : les contrats v3 restent
validés tels quels, la v4 ne change que le FOND de l'entraînement (cible
excédentaire, poids temporels) et AJOUTE des fonctionnalités.
"""

import json
from datetime import date, datetime, timedelta
from decimal import Decimal

import numpy as np
import pytest
from sqlalchemy import select

from app.models.models import Asset, AssetType, PriceHistory
from app.ia import agent as agent_mod
from app.ia import features as F
from app.ia import news_feed as feed
from app.ia import precision as precision_mod
from app.ia import correlation as corr_mod
from app.ia import prediction as pred

sklearn_available = pytest.importorskip("sklearn")


def _seed_long_history(db, symbol="AAPL", n=150, start=100.0):
    """Injecte un actif + n jours d'historique (tendance + bruit à graine fixe)."""
    asset = Asset(symbol=symbol, name=f"Test {symbol}", asset_type=AssetType.STOCK)
    db.add(asset)
    db.flush()
    rng = np.random.default_rng(123)
    price = start
    today = date.today()
    for i in range(n):
        price *= 1.0 + 0.0005 + rng.normal(0, 0.015)
        db.add(PriceHistory(
            asset_id=asset.id,
            date=today - timedelta(days=n - 1 - i),
            open=Decimal(str(round(price * 0.99, 4))),
            high=Decimal(str(round(price * 1.01, 4))),
            low=Decimal(str(round(price * 0.98, 4))),
            close=Decimal(str(round(price, 4))),
            volume=int(rng.integers(500000, 2000000)),
        ))
    db.flush()
    return asset


@pytest.fixture(autouse=True)
def _isolate(tmp_path, monkeypatch):
    """Cache modèles vide + log de précision redirigé vers tmp (jamais le dépôt)."""
    pred.clear_cache()
    precision_mod.reset_log()
    monkeypatch.setattr(precision_mod, "_LOG_PATH", tmp_path / "precision_log.jsonl")
    yield
    pred.clear_cache()
    precision_mod.reset_log()


class TestRecentBaseline:
    """La baseline de drift récent : passée uniquement, jamais de fuite."""

    def test_shape_and_first_valid(self):
        prices = [100.0 + i for i in range(60)]
        horizon, window = 5, 20
        baseline = F.recent_return_baseline(prices, horizon, window)
        assert len(baseline) == 60
        # Premier indice valide : t >= horizon + window - 1.
        assert np.all(np.isnan(baseline[: horizon + window - 1]))
        assert np.isfinite(baseline[horizon + window - 1])

    def test_matches_manual_computation(self):
        prices = [100.0, 102.0, 104.0, 101.0, 103.0, 106.0, 108.0, 107.0,
                  110.0, 112.0, 111.0, 115.0, 114.0, 116.0, 118.0, 120.0,
                  119.0, 122.0, 124.0, 123.0, 126.0, 128.0, 127.0, 130.0,
                  132.0, 131.0, 134.0, 136.0, 135.0, 138.0]
        horizon, window = 3, 4
        baseline = F.recent_return_baseline(prices, horizon, window)
        t = 10  # fenêtre k ∈ [t-h-hb+1, t-h] = [3, 6]
        manual = np.mean([
            prices[k + horizon] / prices[k] - 1.0 for k in range(t - horizon - window + 1, t - horizon + 1)
        ])
        assert np.isclose(baseline[t], manual)

    def test_never_uses_future_prices(self):
        """PROPRIÉTÉ ANTI-FUITE : changer les prix APRÈS t ne change pas baseline[t]."""
        base = [100.0 * (1.0 + 0.001 * i) for i in range(40)]
        modified = list(base)
        for i in range(20, 40):
            modified[i] *= 3.0     # explosion des cours dans le futur
        b_base = F.recent_return_baseline(base, 5, 10)
        b_mod = F.recent_return_baseline(modified, 5, 10)
        for t in range(0, 20):
            if np.isfinite(b_base[t]):
                assert np.isclose(b_base[t], b_mod[t]), f"fuite : baseline[{t}] a vu le futur"

    def test_short_series_all_nan(self):
        assert np.all(np.isnan(F.recent_return_baseline([100.0, 101.0], 5, 20)))


class TestNamedStrategy:
    """Cahier §3.4 : chaque décision porte un nom de stratégie + explication."""

    def test_blocked_buy_in_downtrend_is_defensive_wait(self):
        name, detail = agent_mod._named_strategy(
            "HOLD", 0.4, True, last_rsi=55, last_sma20=100.0, last_sma50=110.0, sent_score=0.1
        )
        assert name == "Attente défensive"
        assert "SMA20" in detail

    def test_uptrend_buy_is_trend_following(self):
        name, detail = agent_mod._named_strategy(
            "BUY", 0.5, False, last_rsi=55, last_sma20=110.0, last_sma50=100.0, sent_score=0.1
        )
        assert name == "Suivi de tendance (momentum)"
        assert detail

    def test_oversold_buy_is_mean_reversion(self):
        name, _ = agent_mod._named_strategy(
            "BUY", 0.3, False, last_rsi=25, last_sma20=100.0, last_sma50=102.0, sent_score=0.1
        )
        assert name == "Retour à la moyenne (survente)"

    def test_neutral_score_is_observation(self):
        name, detail = agent_mod._named_strategy(
            "HOLD", 0.05, False, last_rsi=50, last_sma20=100.0, last_sma50=100.5, sent_score=0.05
        )
        assert name == "Observation neutre"
        assert "seuil" in detail

    def test_sentiment_dominant_neutral_score(self):
        # Score composite neutre mais négatif, sentiment négatif marqué :
        # même direction → la stratégie qualifie le momentum de sentiment.
        name, _ = agent_mod._named_strategy(
            "HOLD", -0.1, False, last_rsi=50, last_sma20=100.0, last_sma50=100.0, sent_score=-0.5
        )
        assert name == "Momentum de sentiment"

    def test_decide_always_names_a_strategy(self, db):
        _seed_long_history(db, "AAPL", n=150)
        decision = agent_mod.decide(db, "AAPL", horizon=5)
        assert decision.strategy, "la stratégie nommée ne doit jamais être vide"
        assert decision.strategy_detail
        # L'explication est une phrase : au moins quelques mots.
        assert len(decision.strategy_detail.split()) >= 5


class TestExcessTargetTraining:
    """Le fond v4 : entraînement sur cible excédentaire, API inchangée."""

    def test_baseline_stored_in_cache(self, db):
        _seed_long_history(db, "AAPL", n=150)
        pred.predict(db, "AAPL", horizon=5)
        cached = pred._model_cache["AAPL:5"]
        # Série à drift positif (+0,05 %/jour) → le drift récent 5-jour > 0.
        assert cached.baseline_last > 0
        # ~ 5 × 0.05 % avec du bruit : ordre de grandeur plausible.
        assert 0.0 < cached.baseline_last < 0.05

    def test_predict_contract_unchanged(self, db):
        _seed_long_history(db, "AAPL", n=150)
        result = pred.predict(db, "AAPL", horizon=5)
        # Contrats v3 conservés (les anciens tests continuent de valider).
        assert result.interval_low <= result.predicted_return <= result.interval_high
        assert result.predicted_close == result.last_close * (1.0 + result.predicted_return)
        # Sur une série à drift positif, la prédiction brute reste positive
        # (excès ≈ 0 + baseline positive) — le biais n'est plus STRUCTUREL :
        # il vient du drift réel, pas de la moyenne de la cible.
        assert result.predicted_return > 0

    def test_time_decay_weights_shape(self):
        w = pred._time_decay_weights([10, 11, 12, 20])
        assert w.shape == (4,)
        assert w[-1] == pytest.approx(1.0)          # le plus récent pèse 1
        assert np.all(np.diff(w) > 0)               # croissant avec l'indice


class TestPrecisionTracking:
    """Log JSONL + résolution paresseuse contre les cours réels."""

    def _rows(self):
        return precision_mod._read_rows()

    def test_log_and_dedup_per_day(self, db):
        _seed_long_history(db, "AAPL", n=150)
        assert precision_mod.log_prediction(db, "AAPL", 5, 0.01, 100.0) is True
        # Même jour, même symbole/horizon → pas de doublon (anti-spam).
        assert precision_mod.log_prediction(db, "AAPL", 5, 0.01, 100.0) is False
        # Autre horizon → nouvelle ligne.
        assert precision_mod.log_prediction(db, "AAPL", 1, 0.005, 100.0) is True
        assert len(self._rows()) == 2
        row = self._rows()[0]
        assert row["resolved_at"] is None and row["actual_return"] is None

    def test_resolve_uses_real_prices(self, db):
        _seed_long_history(db, "AAPL", n=150)
        asset = db.scalar(select(Asset).where(Asset.symbol == "AAPL"))
        # Ligne datée de 10 jours avant le dernier cours : J+5 est disponible.
        price_date = date.today() - timedelta(days=10)
        close_at = db.scalar(
            select(PriceHistory.close).where(
                PriceHistory.asset_id == asset.id,
                PriceHistory.date == price_date,
            )
        )
        assert close_at is not None
        precision_mod._LOG_PATH.write_text(
            json.dumps({
                "id": "test0001", "symbol": "AAPL", "horizon": 5,
                "price_date": price_date.isoformat(),
                "predicted_return": 0.10, "last_close": float(close_at),
                "created_at": datetime.now().isoformat(),
                "resolved_at": None, "actual_return": None, "correct": None,
            }) + "\n",
            encoding="utf-8",
        )
        resolved = precision_mod.resolve_pending(db)
        assert resolved == 1
        row = self._rows()[0]
        target = price_date + timedelta(days=5)
        close_target = db.scalar(
            select(PriceHistory.close).where(
                PriceHistory.asset_id == asset.id,
                PriceHistory.date == target,
            )
        )
        assert row["actual_return"] == pytest.approx(float(close_target) / float(close_at) - 1.0)
        # Signes : haussier prédit (+10 %) vs réel (série montante) → correct.
        assert row["correct"] is True

    def test_stats_aggregate(self, db):
        _seed_long_history(db, "AAPL", n=150)
        price_date = date.today() - timedelta(days=10)
        precision_mod._LOG_PATH.write_text(
            json.dumps({
                "id": "r1", "symbol": "AAPL", "horizon": 5,
                "price_date": price_date.isoformat(),
                "predicted_return": 0.02, "last_close": 100.0,
                "created_at": datetime.now().isoformat(),
                "resolved_at": None, "actual_return": None, "correct": None,
            }) + "\n"
            + json.dumps({
                "id": "r2", "symbol": "AAPL", "horizon": 5,
                "price_date": (date.today() - timedelta(days=11)).isoformat(),
                "predicted_return": -0.01, "last_close": 99.0,
                "created_at": datetime.now().isoformat(),
                "resolved_at": None, "actual_return": None, "correct": None,
            }) + "\n",
            encoding="utf-8",
        )
        stats = precision_mod.precision_stats(db)
        assert stats["n_logged"] == 2
        assert stats["n_resolved"] == 2
        assert stats["n_pending"] == 0
        assert 0.0 <= stats["hit_rate"] <= 1.0
        assert stats["mean_abs_error"] >= 0
        assert stats["hit_rate"] is not None
        # Filtre par horizon inexistant → vide.
        empty = precision_mod.precision_stats(db, horizon=21)
        assert empty["n_logged"] == 0

    def test_log_survives_unknown_symbol(self, db):
        # Symbole inconnu → pas d'exception, pas de ligne.
        assert precision_mod.log_prediction(db, "ZZZZZ", 5, 0.01, 100.0) is False
        assert self._rows() == []


class TestNewsDigest:
    """Résumé quotidien : décomptes, thèmes, titres dominants, repli global."""

    def _item(self, title, score, label, symbols=None):
        return feed.NewsItem(
            id=title[:12], title=title, link=None,
            symbols=symbols or [], score=score, label=label, source="lexicon",
            published=datetime.now(),
        )

    def test_counts_and_theme(self):
        items = [
            self._item("Apple beats earnings expectations", 0.5, "positif", ["AAPL"]),
            self._item("Apple stock plunges on supply fears", -0.6, "négatif", ["AAPL"]),
            self._item("Fed holds interest rates steady", 0.0, "neutre", []),
        ]
        digest = feed.news_digest(items, symbol="AAPL")
        assert digest.symbol == "AAPL"
        assert digest.scope == "pour AAPL"
        assert digest.total == 2
        assert digest.n_positive == 1 and digest.n_negative == 1 and digest.n_neutral == 0
        themes = dict(digest.themes)
        assert themes.get("Résultats & bénéfices") == 1
        assert digest.summary
        assert "2 actualités" in digest.summary
        assert digest.top_positive[0].score > 0
        assert digest.top_negative[0].score < 0

    def test_fallback_to_global_when_symbol_absent(self):
        items = [self._item("Market rallies on Fed hopes", 0.4, "positif", [])]
        digest = feed.news_digest(items, symbol="ZZZ")
        assert digest.scope == "sur le marché"
        assert digest.total == 1

    def test_empty_feed(self):
        digest = feed.news_digest([], symbol=None)
        assert digest.total == 0
        assert digest.summary  # reste lisible même à vide


class TestSentimentReturnCorrelation:
    """Corrélation concomitante : points journaliers, Pearson/Spearman bornés."""

    def test_correlation_on_seeded_days(self, db, monkeypatch):
        asset = _seed_long_history(db, "AAPL", n=30)
        # Titres datés des 5 derniers jours. Le titre mentionne le TICKER :
        # c'est lui l'alias garanti (le nom « Test AAPL » ne contient pas
        # « Apple », contrairement au vrai actif de production).
        def fake_items(symbol, company_name=None):
            return [
                {"title": "AAPL rallies on strong results", "link": None,
                 "published": datetime.now() - timedelta(days=k)}
                for k in range(5)
            ]
        monkeypatch.setattr(feed, "_asset_items", fake_items)
        result = corr_mod.sentiment_return_correlation(db, "AAPL")
        assert result.symbol == "AAPL"
        assert result.n_days == len(result.points) >= 1
        for p in result.points:
            assert p.n_headlines == 1
            assert -1.0 <= p.sentiment <= 1.0
            assert -1.0 <= p.ret <= 1.0
        if result.sufficient:
            assert -1.0 <= result.pearson <= 1.0
            assert -1.0 <= result.spearman <= 1.0
        else:
            assert result.note    # explication honnête quand insuffisant

    def test_offline_yields_insufficient_with_note(self, db, monkeypatch):
        _seed_long_history(db, "AAPL", n=150)
        def no_network(symbol, company_name=None):
            raise OSError("réseau coupé")
        monkeypatch.setattr(feed, "_asset_items", no_network)
        result = corr_mod.sentiment_return_correlation(db, "AAPL")
        assert result.sufficient is False
        assert result.pearson is None
        assert "chevauchement" in result.note

    def test_unknown_symbol_raises(self, db):
        with pytest.raises(ValueError, match="Actif inconnu"):
            corr_mod.sentiment_return_correlation(db, "ZZZZZ")

    def test_spearman_helper_bounded(self):
        x = [0.1, 0.4, -0.2, 0.3, 0.5, -0.1, 0.2, 0.0]
        y = [0.2, 0.3, -0.1, 0.1, 0.4, 0.0, 0.3, -0.2]
        assert -1.0 <= corr_mod._spearman(x, y) <= 1.0
        assert corr_mod._spearman(x, x) == pytest.approx(1.0)
