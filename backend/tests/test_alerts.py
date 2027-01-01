"""Tests des alertes de prix : création, déclenchement, protection, notifications.

Couvre les trois promesses du module :
- avertir sans vendre (action "notify") ;
- vendre automatiquement au seuil (action "auto_sell"), borné par la
  position réellement détenue ;
- raconter les clôtures automatiques SL/TP du carnet d'ordre (auto_close).
"""
from datetime import date, timedelta
from decimal import Decimal

from app.models.models import PriceAlert, PriceHistory, Transaction, TransactionSide
from app.services.alerts import (
    NOTE_NO_POSITION,
    NOTE_SOLD,
    NOTE_AUTO_STOP,
    AlertError,
    create_alert,
    delete_alert,
    evaluate_alerts,
    list_alerts,
    mark_all_seen,
    notifications,
    protection_state,
    set_protection,
)
from app.services.order_book import _check_positions_stop_loss_take_profit
from app.services.trading import place_order


def set_price(db, asset, close, days_ahead=1):
    """Ajoute un cours plus récent : get_current_price lit le dernier connu."""
    value = Decimal(str(close))
    db.add(
        PriceHistory(
            asset_id=asset.id,
            date=date.today() + timedelta(days=days_ahead),
            open=value, high=value, low=value, close=value, volume=1000,
        )
    )
    db.flush()


def transactions_count(db):
    return len(db.query(Transaction).all())


class TestCreation:
    def test_create_notify_alert(self, db, seed_data):
        alert = create_alert(db, seed_data["user"].id, "AAPL", "above", Decimal("180"))
        db.commit()
        assert alert.active is True
        assert alert.action == "notify"
        assert alert.direction == "above"
        assert alert.label == "alert"
        assert alert.seen is False

    def test_unknown_symbol_rejected(self, db, seed_data):
        try:
            create_alert(db, seed_data["user"].id, "ZZZZ", "above", Decimal("10"))
            raise AssertionError("AlertError attendue")
        except AlertError as exc:
            assert "Symbole inconnu" in str(exc)

    def test_free_alert_requires_direction(self, db, seed_data):
        try:
            create_alert(db, seed_data["user"].id, "AAPL", None, Decimal("180"))
            raise AssertionError("AlertError attendue")
        except AlertError:
            pass

    def test_stop_loss_must_be_below_price(self, db, seed_data):
        """AAPL cote 172 : un stop-loss à 180 est refusé (comme à l'achat)."""
        try:
            create_alert(db, seed_data["user"].id, "AAPL", None, Decimal("180"), label="stop_loss")
            raise AssertionError("AlertError attendue")
        except AlertError as exc:
            assert "inférieur au cours" in str(exc)

    def test_protection_replaces_previous_alert(self, db, seed_data):
        """Une seule alerte de protection active par (utilisateur, symbole, label)."""
        create_alert(db, seed_data["user"].id, "AAPL", None, Decimal("160"), label="stop_loss")
        create_alert(db, seed_data["user"].id, "AAPL", None, Decimal("155"), label="stop_loss")
        actives = [a for a in list_alerts(db, seed_data["user"].id) if a.active]
        stops = [a for a in actives if a.label == "stop_loss"]
        assert len(stops) == 1
        assert stops[0].threshold == Decimal("155")


class TestTriggerNotify:
    def test_notify_triggered_without_selling(self, db, seed_data):
        """Alerte « préviens-moi sous 160 » : cours à 155 -> notification, zéro vente."""
        create_alert(db, seed_data["user"].id, "AAPL", "below", Decimal("160"))
        db.commit()
        set_price(db, seed_data["aapl"], "155")
        n = evaluate_alerts(db)
        assert n == 1
        alert = list_alerts(db, seed_data["user"].id)[0]
        assert alert.active is False
        assert alert.triggered_price == Decimal("155")
        assert transactions_count(db) == 0  # rien vendu, rien acheté
        unseen, items = notifications(db, seed_data["user"].id)
        assert unseen == 1
        assert items[0].id == alert.id

    def test_not_triggered_when_price_stays(self, db, seed_data):
        create_alert(db, seed_data["user"].id, "AAPL", "above", Decimal("180"))
        db.commit()
        set_price(db, seed_data["aapl"], "175")
        assert evaluate_alerts(db) == 0
        assert list_alerts(db, seed_data["user"].id)[0].active is True

    def test_one_shot_never_retriggers(self, db, seed_data):
        """Déclenchée -> active=False : les passes suivantes l'ignorent."""
        create_alert(db, seed_data["user"].id, "AAPL", "below", Decimal("160"))
        db.commit()
        set_price(db, seed_data["aapl"], "155")
        assert evaluate_alerts(db) == 1
        assert evaluate_alerts(db) == 0  # déjà inactive


class TestTriggerAutoSell:
    def test_auto_sell_full_position(self, db, seed_data):
        """Alerte « vends tout au-dessus de 180 » : cours 185 -> position clôturée."""
        pid = seed_data["portfolio"].id
        place_order(db, pid, "AAPL", TransactionSide.BUY, Decimal("10"))
        create_alert(db, seed_data["user"].id, "AAPL", "above", Decimal("180"), action="auto_sell")
        db.commit()
        set_price(db, seed_data["aapl"], "185")

        assert evaluate_alerts(db) == 1

        seed_data["portfolio"] = db.merge(seed_data["portfolio"])
        portfolio = seed_data["portfolio"]
        assert portfolio.cash_balance == Decimal("100130.00")  # 100000 - 1720 + 1850
        sells = db.query(Transaction).filter(Transaction.side == TransactionSide.SELL).all()
        assert len(sells) == 1
        assert sells[0].quantity == Decimal("10")
        assert sells[0].realized_pnl == Decimal("130.00")  # (185 - 172) x 10
        alert = [a for a in list_alerts(db, seed_data["user"].id) if not a.active][0]
        assert alert.executed_quantity == Decimal("10")
        assert alert.note == NOTE_SOLD

    def test_auto_sell_partial_quantity(self, db, seed_data):
        """Quantité limitée à 4 : la position garde 6 unités après la vente."""
        pid = seed_data["portfolio"].id
        place_order(db, pid, "AAPL", TransactionSide.BUY, Decimal("10"))
        create_alert(
            db, seed_data["user"].id, "AAPL", "above", Decimal("180"),
            action="auto_sell", quantity=Decimal("4"),
        )
        db.commit()
        set_price(db, seed_data["aapl"], "185")
        evaluate_alerts(db)

        sells = db.query(Transaction).filter(Transaction.side == TransactionSide.SELL).all()
        assert len(sells) == 1
        assert sells[0].quantity == Decimal("4")
        alert = [a for a in list_alerts(db, seed_data["user"].id) if not a.active][0]
        assert alert.executed_quantity == Decimal("4")

    def test_auto_sell_without_position(self, db, seed_data):
        """Alerte de vente sans position détenue : déclenchée, notée, aucune vente."""
        create_alert(db, seed_data["user"].id, "AAPL", "above", Decimal("180"), action="auto_sell")
        db.commit()
        set_price(db, seed_data["aapl"], "185")
        assert evaluate_alerts(db) == 1
        assert transactions_count(db) == 0
        alert = [a for a in list_alerts(db, seed_data["user"].id) if not a.active][0]
        assert alert.note == NOTE_NO_POSITION
        assert alert.executed_quantity is None


class TestAutoCloseEvent:
    def test_auto_close_records_notification(self, db, seed_data):
        """SL/TP automatique : la clôture écrit l'événement que la cloche affichera."""
        pid = seed_data["portfolio"].id
        place_order(db, pid, "AAPL", TransactionSide.BUY, Decimal("10"),
                    stop_loss=Decimal("165"))
        db.commit()
        set_price(db, seed_data["aapl"], "160")
        assert _check_positions_stop_loss_take_profit(db) == 1

        events = db.query(PriceAlert).filter(PriceAlert.label == "auto_close").all()
        assert len(events) == 1
        event = events[0]
        assert event.user_id == seed_data["user"].id
        assert event.symbol == "AAPL"
        assert event.threshold == Decimal("165")
        assert event.triggered_price == Decimal("160")
        assert event.note == NOTE_AUTO_STOP
        assert event.seen is False


class TestProtection:
    def test_auto_mode_writes_position_levels(self, db, seed_data):
        pid = seed_data["portfolio"].id
        place_order(db, pid, "AAPL", TransactionSide.BUY, Decimal("10"))
        state = set_protection(
            db, seed_data["user"].id, "AAPL", Decimal("160"), Decimal("190"), "auto"
        )
        db.commit()
        from app.models.models import Position as Pos
        portfolio = seed_data["portfolio"]
        pos = db.query(Pos).filter(Pos.portfolio_id == portfolio.id).one()
        assert pos.stop_loss == Decimal("160")
        assert pos.take_profit == Decimal("190")
        assert state["mode"] == "auto"

    def test_notify_mode_creates_alerts_and_clears_position(self, db, seed_data):
        pid = seed_data["portfolio"].id
        place_order(db, pid, "AAPL", TransactionSide.BUY, Decimal("10"))
        set_protection(db, seed_data["user"].id, "AAPL", Decimal("160"), Decimal("190"), "auto")
        state = set_protection(db, seed_data["user"].id, "AAPL", Decimal("160"), Decimal("190"), "notify")
        db.commit()

        from app.models.models import Position as Pos
        pos = db.query(Pos).filter(Pos.portfolio_id == seed_data["portfolio"].id).one()
        assert pos.stop_loss is None  # la vente automatique est retirée
        assert pos.take_profit is None
        alerts = [a for a in list_alerts(db, seed_data["user"].id) if a.active]
        assert {a.label for a in alerts} == {"stop_loss", "take_profit"}
        assert all(a.action == "notify" for a in alerts)
        stop = next(a for a in alerts if a.label == "stop_loss")
        assert stop.direction == "below"
        assert state["mode"] == "notify"

    def test_notify_alert_triggers_without_selling(self, db, seed_data):
        """La protection « notify » avertit sans vendre (choix de l'utilisateur)."""
        pid = seed_data["portfolio"].id
        place_order(db, pid, "AAPL", TransactionSide.BUY, Decimal("10"))
        set_protection(db, seed_data["user"].id, "AAPL", Decimal("160"), None, "notify")
        db.commit()
        set_price(db, seed_data["aapl"], "155")
        evaluate_alerts(db)

        from app.models.models import Position as Pos
        pos = db.query(Pos).filter(Pos.portfolio_id == seed_data["portfolio"].id).one()
        assert pos.is_open is True  # toujours ouverte : avertissement seulement
        assert pos.quantity == Decimal("10")

    def test_switching_back_to_auto_removes_alerts(self, db, seed_data):
        pid = seed_data["portfolio"].id
        place_order(db, pid, "AAPL", TransactionSide.BUY, Decimal("10"))
        set_protection(db, seed_data["user"].id, "AAPL", Decimal("160"), Decimal("190"), "notify")
        set_protection(db, seed_data["user"].id, "AAPL", Decimal("160"), Decimal("190"), "auto")
        db.commit()
        actives = [a for a in list_alerts(db, seed_data["user"].id) if a.active]
        assert actives == []
        from app.models.models import Position as Pos
        pos = db.query(Pos).filter(Pos.portfolio_id == seed_data["portfolio"].id).one()
        assert pos.stop_loss == Decimal("160")

    def test_clear_protection(self, db, seed_data):
        pid = seed_data["portfolio"].id
        place_order(db, pid, "AAPL", TransactionSide.BUY, Decimal("10"))
        set_protection(db, seed_data["user"].id, "AAPL", Decimal("160"), Decimal("190"), "auto")
        state = set_protection(db, seed_data["user"].id, "AAPL", None, None, "auto")
        db.commit()
        assert state["mode"] == "none"
        from app.models.models import Position as Pos
        pos = db.query(Pos).filter(Pos.portfolio_id == seed_data["portfolio"].id).one()
        assert pos.stop_loss is None
        assert pos.take_profit is None

    def test_protection_requires_open_position(self, db, seed_data):
        try:
            set_protection(db, seed_data["user"].id, "AAPL", Decimal("160"), None, "auto")
            raise AssertionError("AlertError attendue")
        except AlertError as exc:
            assert "Aucune position ouverte" in str(exc)


class TestNotifications:
    def test_unseen_count_and_mark_all_seen(self, db, seed_data):
        create_alert(db, seed_data["user"].id, "AAPL", "below", Decimal("160"))
        create_alert(db, seed_data["user"].id, "TLT", "above", Decimal("99"))
        db.commit()
        set_price(db, seed_data["aapl"], "155")
        set_price(db, seed_data["tlt"], "100")
        evaluate_alerts(db)

        unseen, items = notifications(db, seed_data["user"].id)
        assert unseen == 2
        assert len(items) == 2

        assert mark_all_seen(db, seed_data["user"].id) == 2
        unseen, items = notifications(db, seed_data["user"].id)
        assert unseen == 0
        assert len(items) == 2  # l'historique reste consultable

    def test_delete_alert(self, db, seed_data):
        alert = create_alert(db, seed_data["user"].id, "AAPL", "above", Decimal("180"))
        db.commit()
        delete_alert(db, seed_data["user"].id, alert.id)
        assert list_alerts(db, seed_data["user"].id) == []
        try:
            delete_alert(db, seed_data["user"].id, alert.id)
            raise AssertionError("AlertError attendue")
        except AlertError:
            pass

    def test_alerts_of_other_users_are_isolated(self, db, seed_data):
        """On ne voit ni ne supprime les alertes d'un autre utilisateur."""
        alert = create_alert(db, seed_data["user"].id, "AAPL", "above", Decimal("180"))
        db.commit()
        try:
            delete_alert(db, alert.user_id + 999, alert.id)
            raise AssertionError("AlertError attendue")
        except AlertError:
            pass
        assert len(list_alerts(db, seed_data["user"].id)) == 1
