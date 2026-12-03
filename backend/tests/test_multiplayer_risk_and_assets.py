"""Tests pour les 3 ajouts demandes sur la salle Type 4 :
1) choisir l'actif (et le lister group par type) avant de creer la salle ;
2) stop-loss / take-profit par joueur, verifie a chaque avancee du jour commun ;
3) le portefeuille du joueur (position, valeur) est bien expose dans l'etat renvoye."""
from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest

from app.models.models import Asset, AssetType, PriceHistory, User, UserRole
from app.services import multiplayer_room as mp
from app.services import shock_timeline as shared


def _seed_prices(db, symbol="TEST4", n_days=80, start_price=100.0, asset_type=AssetType.STOCK):
    asset = Asset(symbol=symbol, name=f"Actif {symbol}", asset_type=asset_type)
    db.add(asset)
    db.flush()
    price = start_price
    base_date = date(2024, 1, 1)
    for i in range(n_days):
        price *= 1.001
        db.add(PriceHistory(
            asset_id=asset.id,
            date=base_date + timedelta(days=i),
            open=Decimal(str(round(price * 0.999, 3))),
            high=Decimal(str(round(price * 1.01, 3))),
            low=Decimal(str(round(price * 0.99, 3))),
            close=Decimal(str(round(price, 3))),
            volume=100000,
        ))
    db.flush()
    return asset


def _make_user(db, email, username):
    u = User(email=email, username=username, hashed_password="x", role=UserRole.USER)
    db.add(u)
    db.flush()
    return u


def test_list_eligible_assets_includes_asset_type(db):
    _seed_prices(db, symbol="ACT1", asset_type=AssetType.STOCK)
    _seed_prices(db, symbol="OR1", asset_type=AssetType.COMMODITY)
    assets = shared.list_eligible_assets(db)
    types = {a["symbol"]: a["asset_type"] for a in assets}
    assert types["ACT1"] == "stock"
    assert types["OR1"] == "commodity"


def test_create_room_with_chosen_symbol(db):
    _seed_prices(db, symbol="ACT1")
    _seed_prices(db, symbol="OR1", asset_type=AssetType.COMMODITY)
    host = _make_user(db, "h@test.com", "h1")
    now = datetime(2024, 6, 1)

    room, participant = mp.create_room(db, host.id, now, symbol="OR1")
    db.flush()
    assert room.symbol == "OR1"


def test_stop_loss_triggers_and_clears_position(db, monkeypatch):
    _seed_prices(db, symbol="DOWN", start_price=100.0)
    host = _make_user(db, "h2@test.com", "h2")
    now = datetime(2024, 6, 1)

    room, participant = mp.create_room(db, host.id, now, symbol="DOWN", tick_seconds=1)
    db.flush()

    # Achete une petite quantite puis fixe un stop-loss juste en dessous du prix courant.
    mp.trade(db, room, participant, "buy", 100, now)
    db.flush()
    timeline = mp._timeline(db, room)
    current_price = timeline["prices"][room.day_index]
    stop_price = current_price - 1  # tres proche : le bruit journalier va forcement le toucher ou pas

    mp.set_risk_thresholds(db, room, participant, stop_loss_price=round(current_price * 0.5, 2), take_profit_price=round(current_price * 2, 2))
    db.flush()
    assert participant.stop_loss_price is not None

    # On force manuellement le declenchement en appelant directement la fonction interne
    # avec un prix fictif en dessous du seuil, pour tester le mecanisme sans dependre du hasard.
    held_before = participant.positions.get("DOWN", 0)
    assert held_before == 100
    mp._auto_close_on_risk_thresholds(db, room, participant, price=current_price * 0.1, day_index=room.day_index, now=now)
    db.flush()

    assert participant.positions.get("DOWN", 0) == 0
    assert participant.stop_loss_price is None
    assert participant.take_profit_price is None

    from app.models.models import RoomTradeEvent
    events = db.query(RoomTradeEvent).filter(RoomTradeEvent.room_id == room.id).order_by(RoomTradeEvent.id).all()
    assert len(events) == 2  # l'achat initial + la vente automatique
    assert events[-1].note == "stop-loss"
    assert events[-1].side == "sell"


def test_take_profit_triggers(db):
    _seed_prices(db, symbol="UP")
    host = _make_user(db, "h3@test.com", "h3")
    now = datetime(2024, 6, 1)

    room, participant = mp.create_room(db, host.id, now, symbol="UP", tick_seconds=1)
    db.flush()
    mp.trade(db, room, participant, "buy", 50, now)
    db.flush()
    timeline = mp._timeline(db, room)
    current_price = timeline["prices"][room.day_index]

    mp.set_risk_thresholds(db, room, participant, stop_loss_price=round(current_price * 0.5, 2), take_profit_price=round(current_price * 1.5, 2))
    db.flush()

    mp._auto_close_on_risk_thresholds(db, room, participant, price=current_price * 2, day_index=room.day_index, now=now)
    db.flush()

    assert participant.positions.get("UP", 0) == 0
    from app.models.models import RoomTradeEvent
    events = db.query(RoomTradeEvent).filter(RoomTradeEvent.room_id == room.id).all()
    assert events[-1].note == "take-profit"


def test_cannot_set_threshold_without_position(db):
    _seed_prices(db, symbol="NOPOS")
    host = _make_user(db, "h4@test.com", "h4")
    now = datetime(2024, 6, 1)
    room, participant = mp.create_room(db, host.id, now, symbol="NOPOS")
    db.flush()

    with pytest.raises(mp.RoomError):
        mp.set_risk_thresholds(db, room, participant, stop_loss_price=1.0, take_profit_price=None)


def test_stop_must_be_below_take(db):
    _seed_prices(db, symbol="RANGE")
    host = _make_user(db, "h5@test.com", "h5")
    now = datetime(2024, 6, 1)
    room, participant = mp.create_room(db, host.id, now, symbol="RANGE")
    db.flush()
    mp.trade(db, room, participant, "buy", 10, now)
    db.flush()

    with pytest.raises(mp.RoomError):
        mp.set_risk_thresholds(db, room, participant, stop_loss_price=100.0, take_profit_price=50.0)


def test_build_room_state_exposes_portfolio_breakdown(db):
    _seed_prices(db, symbol="PORT")
    host = _make_user(db, "h6@test.com", "h6")
    now = datetime(2024, 6, 1)
    room, participant = mp.create_room(db, host.id, now, symbol="PORT")
    db.flush()
    mp.trade(db, room, participant, "buy", 20, now)
    db.flush()

    state = mp.build_room_state(db, room, participant, "Actif de test")
    assert state["quantity"] == 20
    assert state["position_value"] == round(20 * state["price"], 2)
    assert "stop_loss_price" in state
    assert "take_profit_price" in state
