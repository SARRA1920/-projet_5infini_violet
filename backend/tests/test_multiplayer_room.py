"""Tests pour la salle Type 4 (multijoueur) : logique partagee avec la salle Type 3
via shock_timeline, mais trajectoire UNIQUE partagee par tous les participants, et
avancee par un minuteur (pas de clic individuel)."""
from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest

from app.models.models import Asset, AssetType, PriceHistory, User, UserRole
from app.services import ai_room, multiplayer_room as mp


def _seed_prices(db, symbol="TEST", n_days=80, start_price=100.0):
    asset = Asset(symbol=symbol, name="Actif de test", asset_type=AssetType.STOCK)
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


def _make_user(db, email="p@test.com", username="p1"):
    u = User(email=email, username=username, hashed_password="x", role=UserRole.USER)
    db.add(u)
    db.flush()
    return u


def test_ai_room_solo_unchanged(db):
    """Verifie que le refactor de ai_room.py (delegation vers shock_timeline) n'a pas
    casse le comportement existant de la salle Type 3."""
    _seed_prices(db)
    user = _make_user(db)
    now = datetime(2024, 6, 1)

    run = ai_room.start_run(db, user.id, now, symbol="TEST")
    db.add(run)
    db.flush()

    assert run.day_index == 0
    assert ai_room.SHOCK_DAY_MIN <= run.shock_day <= ai_room.SHOCK_DAY_MAX

    state = ai_room.build_state(db, run, "Actif de test")
    assert state["shock_revealed"] is False
    assert state["shock_pct"] is None
    assert state["day"] == 1

    # on avance jusqu'au jour JUSTE AVANT le choc (choc pas encore atteint)
    for _ in range(run.shock_day - 2):
        ai_room.advance(db, run, now)
    state = ai_room.build_state(db, run, "Actif de test")
    assert state["shock_revealed"] is False, "le choc ne doit pas etre revele avant d'arriver dessus"

    ai_room.advance(db, run, now)  # on atteint le jour du choc
    state = ai_room.build_state(db, run, "Actif de test")
    assert state["shock_revealed"] is True
    assert state["shock_pct"] == run.shock_pct
    assert state["history"][-1]["kind"] == "choc"

    # on va jusqu'au bout (+1 : le dernier advance() constate qu'on est au bout et finalise)
    for _ in range(ai_room.HORIZON_DAYS + 1):
        ai_room.advance(db, run, now)
    assert run.status == "finished"
    assert run.score is not None


def test_create_and_join_room(db):
    _seed_prices(db)
    host = _make_user(db, "host@test.com", "host")
    guest = _make_user(db, "guest@test.com", "guest")
    now = datetime(2024, 6, 1)

    room, host_participant = mp.create_room(db, host.id, now, symbol="TEST", tick_seconds=15)
    db.flush()

    assert room.status == "active"
    assert room.day_index == 0
    assert len(room.code) == 6
    assert host_participant.cash == mp.INITIAL_CASH

    guest_participant = mp.join_room(db, room, guest.id, now)
    db.flush()
    assert guest_participant.cash == mp.INITIAL_CASH
    assert guest_participant.room_id == room.id

    # rejoindre deux fois ne duplique pas le participant
    same = mp.join_room(db, room, guest.id, now)
    assert same.id == guest_participant.id


def test_shared_timeline_identical_for_all_participants(db):
    """Le point cle du Type 4 : tous les joueurs voient EXACTEMENT le meme choc, au meme
    jour, avec la meme suite IA (seed = room.id, pas user.id)."""
    _seed_prices(db)
    host = _make_user(db, "host2@test.com", "host2")
    guest = _make_user(db, "guest2@test.com", "guest2")
    now = datetime(2024, 6, 1)

    room, host_p = mp.create_room(db, host.id, now, symbol="TEST")
    db.flush()
    guest_p = mp.join_room(db, room, guest.id, now)
    db.flush()

    state_host = mp.build_room_state(db, room, host_p, "Actif de test")
    state_guest = mp.build_room_state(db, room, guest_p, "Actif de test")

    assert state_host["day"] == state_guest["day"]
    assert state_host["assets"] == state_guest["assets"]
    assert state_host["shock_revealed"] == state_guest["shock_revealed"]
    assert len(state_host["leaderboard"]) == 2


def test_room_tick_advances_everyone_together(db):
    _seed_prices(db)
    host = _make_user(db, "host3@test.com", "host3")
    now = datetime(2024, 6, 1)

    room, host_p = mp.create_room(db, host.id, now, symbol="TEST", tick_seconds=15)
    db.flush()

    assert room.day_index == 0
    # le minuteur n'est pas encore echu
    changed = mp.advance_room_tick(db, room, now)
    assert changed is False
    assert room.day_index == 0

    later = now + timedelta(seconds=16)
    changed = mp.advance_room_tick(db, room, later)
    assert changed is True
    assert room.day_index == 1
    assert room.next_tick_at == later + timedelta(seconds=15)


def test_trade_creates_event_visible_in_feed(db):
    _seed_prices(db)
    host = _make_user(db, "host4@test.com", "host4")
    guest = _make_user(db, "guest4@test.com", "guest4")
    now = datetime(2024, 6, 1)

    room, host_p = mp.create_room(db, host.id, now, symbol="TEST")
    db.flush()
    guest_p = mp.join_room(db, room, guest.id, now)
    db.flush()

    mp.trade(db, room, host_p, "TEST", "buy", 10, now)
    db.flush()

    state_guest = mp.build_room_state(db, room, guest_p, "Actif de test")
    assert len(state_guest["trade_feed"]) == 1
    assert state_guest["trade_feed"][0]["user_name"] == "host4"
    assert state_guest["trade_feed"][0]["side"] == "buy"

    with pytest.raises(mp.RoomError):
        mp.trade(db, room, host_p, "TEST", "buy", 10_000_000, now)  # cash insuffisant


def test_room_finishes_and_scores_every_participant(db):
    _seed_prices(db)
    host = _make_user(db, "host5@test.com", "host5")
    guest = _make_user(db, "guest5@test.com", "guest5")
    now = datetime(2024, 6, 1)

    room, host_p = mp.create_room(db, host.id, now, symbol="TEST", tick_seconds=1)
    db.flush()
    guest_p = mp.join_room(db, room, guest.id, now)
    db.flush()

    total_steps = room.shock_day + mp.DEFAULT_TICK_SECONDS  # large borne haute
    t = now
    for _ in range(total_steps + 5):
        if room.status != "active":
            break
        t = t + timedelta(seconds=2)
        mp.advance_room_tick(db, room, t)

    assert room.status == "finished"
    assert host_p.score is not None
    assert guest_p.score is not None
