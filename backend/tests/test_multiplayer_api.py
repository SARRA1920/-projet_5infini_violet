"""Test d'integration bout en bout de la salle Type 4 via l'API HTTP reelle (FastAPI
TestClient), pas seulement la logique pure : verifie l'auth, les endpoints REST, et
qu'un deuxieme joueur qui rejoint via le code voit bien la meme trajectoire."""
from datetime import date, timedelta
from decimal import Decimal

from fastapi.testclient import TestClient

from app.core.database import Base
from app.core.security import create_access_token
from app.models.models import Asset, AssetType, PriceHistory, User, UserRole


def _seed_prices(db, symbol="TEST4", n_days=80, start_price=100.0):
    asset = Asset(symbol=symbol, name="Actif multijoueur de test", asset_type=AssetType.STOCK)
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
    db.commit()
    return asset


def test_room_create_join_trade_via_api(db, monkeypatch):
    import app.main as main_module

    # Le TestClient doit utiliser la MEME session que la fixture 'db' (sqlite en memoire).
    def _override_get_db():
        yield db
    from app.core.database import get_db
    main_module.app.dependency_overrides[get_db] = _override_get_db

    _seed_prices(db)
    host = User(email="apihost@test.com", username="apihost", hashed_password="x", role=UserRole.USER)
    guest = User(email="apiguest@test.com", username="apiguest", hashed_password="x", role=UserRole.USER)
    db.add_all([host, guest])
    db.commit()

    host_token = create_access_token(host.id, host.role.value)
    guest_token = create_access_token(guest.id, guest.role.value)

    client = TestClient(main_module.app)

    r = client.post(
        "/salles-de-jeu/multijoueur/rooms",
        json={"tick_seconds": 15},
        headers={"Authorization": f"Bearer {host_token}"},
    )
    assert r.status_code == 200, r.text
    room_state = r.json()
    code = room_state["code"]
    room_id = room_state["room_id"]
    assert room_state["shock_revealed"] is False

    r = client.post(
        "/salles-de-jeu/multijoueur/rooms/join",
        json={"code": code},
        headers={"Authorization": f"Bearer {guest_token}"},
    )
    assert r.status_code == 200, r.text
    guest_state = r.json()
    assert guest_state["room_id"] == room_id
    assert guest_state["assets"] == room_state["assets"]

    r = client.post(
        f"/salles-de-jeu/multijoueur/rooms/{room_id}/trade",
        json={"symbol": room_state["symbol"], "side": "buy", "quantity": 5},
        headers={"Authorization": f"Bearer {host_token}"},
    )
    assert r.status_code == 200, r.text
    assert len(r.json()["trade_feed"]) == 1

    r = client.get(
        f"/salles-de-jeu/multijoueur/rooms/{room_id}",
        headers={"Authorization": f"Bearer {guest_token}"},
    )
    assert r.status_code == 200
    assert len(r.json()["trade_feed"]) == 1
    assert r.json()["trade_feed"][0]["user_name"] == "apihost"

    main_module.app.dependency_overrides.clear()
