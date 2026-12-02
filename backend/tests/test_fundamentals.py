"""Tests de l'analyse fondamentale. Toutes les sociétés et tous les chiffres sont fictifs."""
from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_current_user
from app.core.database import get_db
from app.import_fundamentals import import_rows
from app.main import app
from app.models.models import Asset, AssetType, FinancialStatement, PriceHistory, User, UserRole
from app.services.fundamentals import compute_ratios, growth_pct, valuation_verdict


def _statement(**overrides) -> FinancialStatement:
    values = dict(
        asset_id=1, fiscal_year=2025, sector="Banques",
        revenue=Decimal("1000000"), net_income=Decimal("200000"),
        total_equity=Decimal("2000000"), total_debt=Decimal("500000"),
        shares_outstanding=100000, dividend_per_share=Decimal("1"),
    )
    values.update(overrides)
    return FinancialStatement(**values)


# ---------- Ratios ----------
class TestRatios:
    def test_example_from_the_course(self):
        """Cours 20, bénéfice par action 2 -> P/E = 10."""
        r = compute_ratios(_statement(), price=20.0)
        assert r.eps == pytest.approx(2.0)
        assert r.pe == pytest.approx(10.0)

    def test_book_value_and_pb(self):
        """Capitaux propres 2 000 000 / 100 000 actions = 20 par action ; cours 20 -> P/B = 1."""
        r = compute_ratios(_statement(), price=20.0)
        assert r.book_value_per_share == pytest.approx(20.0)
        assert r.pb == pytest.approx(1.0)

    def test_roe_margin_debt_yield(self):
        r = compute_ratios(_statement(), price=20.0)
        assert r.roe_pct == pytest.approx(10.0)          # 200 000 / 2 000 000
        assert r.net_margin_pct == pytest.approx(20.0)   # 200 000 / 1 000 000
        assert r.debt_to_equity == pytest.approx(0.25)   # 500 000 / 2 000 000
        assert r.dividend_yield_pct == pytest.approx(5.0)  # 1 / 20
        assert r.market_cap == pytest.approx(2_000_000)

    def test_loss_gives_no_pe(self):
        r = compute_ratios(_statement(net_income=Decimal("-50000")), price=20.0)
        assert r.eps < 0
        assert r.pe is None

    def test_missing_optional_fields(self):
        r = compute_ratios(_statement(total_debt=None, dividend_per_share=None), price=20.0)
        assert r.debt_to_equity is None
        assert r.dividend_yield_pct is None


# ---------- Verdict et croissance ----------
class TestVerdict:
    def test_cheaper_than_sector(self):
        assert "sous-évaluée" in valuation_verdict(10, 15, peers=3)

    def test_more_expensive_than_sector(self):
        assert "surévaluée" in valuation_verdict(20, 15, peers=3)

    def test_within_band(self):
        assert "moyenne" in valuation_verdict(15.5, 15, peers=3)

    def test_not_enough_peers(self):
        assert "Pas assez" in valuation_verdict(10, 15, peers=1)

    def test_negative_earnings(self):
        assert "négatif" in valuation_verdict(None, 15, peers=3)


class TestGrowth:
    def test_simple_growth(self):
        assert growth_pct(Decimal("110"), Decimal("100")) == pytest.approx(10.0)

    def test_loss_reduced_is_positive(self):
        """Perte de -10 réduite à -5 : amélioration de 50 %."""
        assert growth_pct(Decimal("-5"), Decimal("-10")) == pytest.approx(50.0)

    def test_no_previous_year(self):
        assert growth_pct(Decimal("100"), None) is None


# ---------- Import CSV ----------
def _add_asset(db, symbol: str, price: str) -> Asset:
    asset = Asset(symbol=symbol, name=f"Société {symbol}", asset_type=AssetType.STOCK)
    db.add(asset)
    db.flush()
    p = Decimal(price)
    db.add(PriceHistory(asset_id=asset.id, date=date(2026, 6, 30), open=p, high=p, low=p, close=p, volume=1))
    db.flush()
    return asset


ROW = {
    "symbol": "BQA", "fiscal_year": "2025", "sector": "Banques", "revenue": "1000000",
    "net_income": "200000", "total_equity": "2000000", "total_debt": "",
    "shares_outstanding": "100000", "dividend_per_share": "1,5",
}


class TestImport:
    def test_create_then_update(self, db):
        _add_asset(db, "BQA", "20")
        assert import_rows(db, [ROW])["created"] == 1
        result = import_rows(db, [{**ROW, "net_income": "250000"}])
        assert result["updated"] == 1
        st = db.query(FinancialStatement).one()
        assert st.net_income == Decimal("250000")
        assert st.dividend_per_share == Decimal("1.5")   # virgule décimale acceptée
        assert st.total_debt is None

    def test_unknown_symbol_is_reported(self, db):
        result = import_rows(db, [{**ROW, "symbol": "ZZZ"}])
        assert result["created"] == 0
        assert "symbole inconnu" in result["errors"][0]

    def test_missing_column_is_reported(self, db):
        _add_asset(db, "BQA", "20")
        result = import_rows(db, [{**ROW, "net_income": ""}])
        assert "net_income" in result["errors"][0]


# ---------- Endpoints ----------
@pytest.fixture
def client(db):
    # Trois banques fictives : P/E 10, 15 et 20 ; une assurance seule dans son secteur.
    for symbol, price, net_income in [("BQA", "20", "200000"), ("BQB", "30", "200000"), ("BQC", "40", "200000")]:
        asset = _add_asset(db, symbol, price)
        db.add(_statement(asset_id=asset.id, net_income=Decimal(net_income)))
    ass = _add_asset(db, "ASSUR", "50")
    db.add(_statement(asset_id=ass.id, sector="Assurances"))
    # Un exercice plus ancien pour BQA, pour l'historique.
    bqa = db.query(Asset).filter_by(symbol="BQA").one()
    db.add(_statement(asset_id=bqa.id, fiscal_year=2024, net_income=Decimal("160000"), revenue=Decimal("900000")))
    _add_asset(db, "NODATA", "10")

    user = User(email="f@example.com", username="fund", hashed_password="x", role=UserRole.USER)
    db.add(user)
    db.flush()
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: user
    yield TestClient(app)
    app.dependency_overrides.clear()


class TestEndpoints:
    def test_cheapest_bank_is_undervalued(self, client):
        body = client.get("/api/fundamentals/bqa").json()
        assert body["fiscal_year"] == 2025
        assert body["ratios"]["pe"] == pytest.approx(10.0)
        assert body["sector"]["name"] == "Banques"
        assert sorted(body["sector"]["peers"]) == ["BQB", "BQC"]
        assert body["sector"]["median_pe"] == pytest.approx(17.5)   # médiane de 15 et 20
        assert "sous-évaluée" in body["verdict"]

    def test_history_and_growth(self, client):
        history = client.get("/api/fundamentals/BQA").json()["history"]
        assert [y["fiscal_year"] for y in history] == [2024, 2025]
        assert history[0]["net_income_growth_pct"] is None
        assert history[1]["net_income_growth_pct"] == pytest.approx(25.0)   # 160 000 -> 200 000

    def test_alone_in_sector(self, client):
        body = client.get("/api/fundamentals/ASSUR").json()
        assert body["sector"]["peers"] == []
        assert "Pas assez" in body["verdict"]

    def test_no_data_404(self, client):
        assert client.get("/api/fundamentals/NODATA").status_code == 404
        assert client.get("/api/fundamentals/INCONNU").status_code == 404

    def test_screener(self, client):
        rows = client.get("/api/fundamentals").json()
        assert [r["symbol"] for r in rows] == ["ASSUR", "BQA", "BQB", "BQC"]
        banks = client.get("/api/fundamentals", params={"sector": "banques"}).json()
        assert len(banks) == 3