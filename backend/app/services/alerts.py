"""Alertes de prix : création, déclenchement, protection manuelle, notifications.

Pourquoi ce module : le simulateur savait déjà *vendre automatiquement* une
position dont le stop-loss / take-profit (posés à l'achat) est atteint
(services/order_book.py), mais il ne savait ni **avertir** sans vendre, ni
surveiller un actif que l'utilisateur ne détient pas, ni raconter après coup
ce que le moteur automatique a fait. Trois manques, une même réponse : la
table PriceAlert + une passe d'évaluation branchée sur le même planificateur.

Fonctionnement (volontairement aligné sur order_book.py) :
- l'évaluation tourne dans le job `order_book_check` du planificateur
  (app.core.scheduler), toutes les 120 s : une alerte se déclenche même si
  personne n'a l'application ouverte, comme un vrai stop en bourse ;
- chaque alerte est **one-shot** : déclenchée -> active=False, elle ne
  re-tire jamais ; sa ligne devient une notification (seen=False) ;
- action "auto_sell" -> vente au dernier cours connu via place_order, la
  quantité étant bornée par la position réellement détenue au moment du
  déclenchement (si l'utilisateur a déjà vendu, on ne vend pas à découvert,
  la plateforme l'interdit) ;
- la clôture automatique d'une position par ses propres SL/TP écrit aussi
  une ligne "auto_close" (voir record_auto_close) pour alimenter la cloche.

Choix d'honnêteté : les cours de la plateforme n'avancent que par import
Twelve Data ; les alertes ne réagissent donc pas plus vite que les cours.
"""
from __future__ import annotations

import logging
from datetime import datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.models import Asset, Portfolio, Position, PriceAlert
from app.services.prices import PriceUnavailableError, get_current_price
from app.services.trading import (
    InsufficientPositionError,
    TradingError,
    place_order,
)

logger = logging.getLogger("alerts")

DIRECTIONS = ("above", "below")
ACTIONS = ("notify", "auto_sell")
LABELS = ("alert", "stop_loss", "take_profit")
AUTO_CLOSE_LABEL = "auto_close"

NOTE_SOLD = "Vente automatique exécutée."
NOTE_NO_POSITION = "Déclenchée sans position détenue : aucune vente."
NOTE_AUTO_STOP = "Stop-loss atteint : position clôturée automatiquement."
NOTE_AUTO_TAKE = "Take-profit atteint : position clôturée automatiquement."


class AlertError(ValueError):
    """Erreur de validation métier d'une alerte (message affichable)."""


# ---------- Création ----------

def create_alert(
    db: Session,
    user_id: int,
    symbol: str,
    direction: str | None,
    threshold: Decimal,
    action: str = "notify",
    quantity: Decimal | None = None,
    label: str = "alert",
) -> PriceAlert:
    """Crée une alerte après validation ; ne committe pas (rôle de l'appelant).

    Pour une protection (label stop_loss / take_profit), une seule alerte
    active par (utilisateur, symbole, label) : la nouvelle remplace l'ancienne.
    """
    symbol = symbol.strip().upper()
    if not symbol:
        raise AlertError("Le symbole est obligatoire")
    if db.scalar(select(Asset).where(Asset.symbol == symbol)) is None:
        raise AlertError(f"Symbole inconnu : {symbol}")
    if threshold is None or threshold <= 0:
        raise AlertError("Le seuil doit être strictement positif")
    if action not in ACTIONS:
        raise AlertError(f"Action inconnue : {action}")
    if label not in LABELS:
        raise AlertError(f"Type d'alerte inconnu : {label}")

    # Direction : imposée pour une protection, libre mais obligatoire sinon.
    if label == "stop_loss":
        direction = "below"
    elif label == "take_profit":
        direction = "above"
    if direction not in DIRECTIONS:
        raise AlertError("Choisissez au-dessus ou en dessous du seuil")

    if action == "auto_sell" and quantity is not None and quantity <= 0:
        raise AlertError("La quantité à vendre doit être positive")

    try:
        price = get_current_price(db, symbol)
    except PriceUnavailableError as exc:
        raise AlertError(str(exc)) from None
    # Cohérence au moment de la pose (comme place_order pour un achat) :
    # un stop sous le cours, un objectif au-dessus. Les alertes libres
    # peuvent viser n'importe quel niveau.
    if label == "stop_loss" and not threshold < price:
        raise AlertError(f"Le stop loss doit être inférieur au cours actuel ({price})")
    if label == "take_profit" and not price < threshold:
        raise AlertError(f"Le take profit doit être supérieur au cours actuel ({price})")

    # Protection : remplace l'alerte active du même label.
    if label != "alert":
        existing = db.scalar(
            select(PriceAlert).where(
                PriceAlert.user_id == user_id,
                PriceAlert.symbol == symbol,
                PriceAlert.label == label,
                PriceAlert.active.is_(True),
            )
        )
        if existing is not None:
            db.delete(existing)
            db.flush()

    alert = PriceAlert(
        user_id=user_id,
        symbol=symbol,
        direction=direction,
        threshold=threshold,
        action=action,
        quantity=quantity,
        label=label,
        active=True,
        seen=False,
    )
    db.add(alert)
    db.flush()
    return alert


# ---------- Protection d'une position (mode choisi par l'utilisateur) ----------

def set_protection(
    db: Session,
    user_id: int,
    symbol: str,
    stop_loss: Decimal | None,
    take_profit: Decimal | None,
    mode: str,
) -> dict:
    """Poser / modifier / effacer la protection d'une position ouverte.

    mode "auto"   -> écrit les niveaux sur la position (vente automatique
                     par le planificateur, comportement historique) et
                     retire les alertes "notify" équivalentes ;
    mode "notify" -> efface les niveaux de la position et pose des alertes
                     stop_loss / take_profit en action "notify".

    Renvoie l'état résultant (mêmes champs que ProtectionOut).
    """
    if mode not in ("auto", "notify"):
        raise AlertError("Mode de protection inconnu : auto ou notify")

    symbol = symbol.strip().upper()
    portfolio = db.scalar(
        select(Portfolio).where(Portfolio.user_id == user_id).order_by(Portfolio.id).limit(1)
    )
    if portfolio is None:
        raise AlertError("Aucun portefeuille")
    asset = db.scalar(select(Asset).where(Asset.symbol == symbol))
    if asset is None:
        raise AlertError(f"Symbole inconnu : {symbol}")
    position = db.scalar(
        select(Position).where(
            Position.portfolio_id == portfolio.id,
            Position.asset_id == asset.id,
            Position.is_open.is_(True),
        )
    )
    if position is None:
        raise AlertError(f"Aucune position ouverte sur {symbol} à protéger")

    if stop_loss is not None:
        price = get_current_price(db, symbol)
        if not stop_loss < price:
            raise AlertError(f"Le stop loss doit être inférieur au cours actuel ({price})")
    if take_profit is not None:
        price = get_current_price(db, symbol)
        if not price < take_profit:
            raise AlertError(f"Le take profit doit être supérieur au cours actuel ({price})")

    if mode == "auto":
        # Les niveaux deviennent la responsabilité du moteur automatique.
        position.stop_loss = stop_loss
        position.take_profit = take_profit
        _remove_notify_alerts(db, user_id, symbol)
    else:
        # L'utilisateur veut être averti sans vente automatique : on retire
        # les niveaux de la position et on pose des alertes "notify".
        position.stop_loss = None
        position.take_profit = None
        for level, label in ((stop_loss, "stop_loss"), (take_profit, "take_profit")):
            if level is not None:
                create_alert(db, user_id, symbol, None, level, action="notify", label=label)
    db.flush()
    return protection_state(db, user_id, symbol)


def protection_state(db: Session, user_id: int, symbol: str) -> dict:
    """État de protection d'une position : mode + niveaux + alertes notify."""
    symbol = symbol.strip().upper()
    portfolio = db.scalar(
        select(Portfolio).where(Portfolio.user_id == user_id).order_by(Portfolio.id).limit(1)
    )
    asset = db.scalar(select(Asset).where(Asset.symbol == symbol))
    position = None
    if portfolio is not None and asset is not None:
        position = db.scalar(
            select(Position).where(
                Position.portfolio_id == portfolio.id,
                Position.asset_id == asset.id,
                Position.is_open.is_(True),
            )
        )

    alerts = db.scalars(
        select(PriceAlert).where(
            PriceAlert.user_id == user_id,
            PriceAlert.symbol == symbol,
            PriceAlert.active.is_(True),
            PriceAlert.label.in_(("stop_loss", "take_profit")),
        )
    ).all()
    stop_alert = next((a for a in alerts if a.label == "stop_loss"), None)
    take_alert = next((a for a in alerts if a.label == "take_profit"), None)

    if position is None:
        mode = "none"
    elif position.stop_loss is not None or position.take_profit is not None:
        mode = "auto"
    elif stop_alert is not None or take_alert is not None:
        mode = "notify"
    else:
        mode = "none"

    return {
        "symbol": symbol,
        "mode": mode,
        "stop_loss": position.stop_loss if position is not None else None,
        "take_profit": position.take_profit if position is not None else None,
        "stop_alert_id": stop_alert.id if stop_alert is not None else None,
        "take_alert_id": take_alert.id if take_alert is not None else None,
    }


def _remove_notify_alerts(db: Session, user_id: int, symbol: str) -> None:
    """Retire les alertes de protection actives d'un symbole (passage en auto)."""
    for alert in db.scalars(
        select(PriceAlert).where(
            PriceAlert.user_id == user_id,
            PriceAlert.symbol == symbol,
            PriceAlert.active.is_(True),
            PriceAlert.label.in_(("stop_loss", "take_profit")),
        )
    ).all():
        db.delete(alert)
    db.flush()


# ---------- Déclenchement (job du planificateur) ----------

def evaluate_alerts(db: Session) -> int:
    """Une passe sur toutes les alertes actives ; committe alerte par alerte.

    Appelée par run_order_book_check (mêmes règles que le carnet : un échec
    sur une alerte n'annule pas les autres déjà traitées).
    """
    triggered = 0
    alerts = db.scalars(select(PriceAlert).where(PriceAlert.active.is_(True))).all()
    for alert in alerts:
        try:
            price = get_current_price(db, alert.symbol)
        except PriceUnavailableError:
            continue

        hit = price >= alert.threshold if alert.direction == "above" else price <= alert.threshold
        if not hit:
            continue

        if alert.action == "auto_sell":
            # Vente d'abord (place_order ne committe pas) : en cas d'échec on
            # rouvre et on note, sans perdre les autres alertes de la passe.
            try:
                sold = _auto_sell(db, alert, price)
            except (TradingError, InsufficientPositionError) as exc:
                db.rollback()
                alert = db.scalar(select(PriceAlert).where(PriceAlert.id == alert.id))
                if alert is None:
                    continue
                alert.active = False
                alert.triggered_at = datetime.utcnow()
                alert.triggered_price = price
                alert.note = f"Échec de la vente automatique : {exc}"
                db.commit()
                triggered += 1
                logger.warning("Alerte #%s (%s %s) : échec vente auto (%s)",
                               alert.id, alert.symbol, alert.direction, exc)
                continue
            alert.executed_quantity = sold if sold > 0 else None
            alert.note = NOTE_SOLD if sold else NOTE_NO_POSITION

        alert.active = False
        alert.triggered_at = datetime.utcnow()
        alert.triggered_price = price
        db.commit()
        triggered += 1
        logger.info(
            "Alerte #%s déclenchée : %s %s %s (cours %s, action %s)",
            alert.id, alert.symbol, alert.direction, alert.threshold, price, alert.action,
        )
    return triggered


def _auto_sell(db: Session, alert: PriceAlert, price: Decimal) -> Decimal:
    """Vend au dernier cours connu, borné par la position détenue ; renvoie la quantité vendue.

    Ne committe pas : la transaction et l'alerte sont validées ensemble par
    evaluate_alerts (atomique — jamais de vente sans notification, l'inverse
    non plus).
    """
    portfolio = db.scalar(
        select(Portfolio)
        .where(Portfolio.user_id == alert.user_id)
        .order_by(Portfolio.id)
        .limit(1)
    )
    if portfolio is None:
        return Decimal("0")
    asset = db.scalar(select(Asset).where(Asset.symbol == alert.symbol))
    if asset is None:
        return Decimal("0")
    position = db.scalar(
        select(Position).where(
            Position.portfolio_id == portfolio.id,
            Position.asset_id == asset.id,
            Position.is_open.is_(True),
        )
    )
    held = position.quantity if position is not None else Decimal("0")
    if held <= 0:
        return Decimal("0")
    quantity = alert.quantity if alert.quantity is not None else held
    quantity = min(quantity, held)
    place_order(db, portfolio.id, alert.symbol, "sell", quantity)
    return quantity


def record_auto_close(db: Session, position: Position, reason: str, price: Decimal, level: Decimal) -> PriceAlert:
    """Écrit la notification de clôture automatique d'une position SL/TP.

    Appelée par order_book._check_positions_stop_loss_take_profit juste
    après place_order, AVANT le commit : l'événement et la clôture sont
    atomiques. Ne committe pas. `level` est le seuil atteint, capturé
    AVANT place_order (qui remet les SL/TP de la position à None en
    clôturant).
    """
    note = NOTE_AUTO_STOP if reason == "stop-loss" else NOTE_AUTO_TAKE
    event = PriceAlert(
        user_id=position.portfolio.user_id,
        symbol=position.asset.symbol,
        direction="below" if reason == "stop-loss" else "above",
        threshold=level,
        action="auto_sell",
        label=AUTO_CLOSE_LABEL,
        active=False,
        seen=False,
        triggered_at=datetime.utcnow(),
        triggered_price=price,
        note=note,
    )
    db.add(event)
    return event


# ---------- Lecture (cloche et page Mes alertes) ----------

def list_alerts(db: Session, user_id: int) -> list[PriceAlert]:
    """Alertes de l'utilisateur : actives d'abord, puis déclenchées récentes."""
    return list(
        db.scalars(
            select(PriceAlert)
            .where(PriceAlert.user_id == user_id)
            .order_by(PriceAlert.active.desc(), PriceAlert.triggered_at.desc().nullslast(), PriceAlert.created_at.desc())
            .limit(100)
        ).all()
    )


def notifications(db: Session, user_id: int) -> tuple[int, list[PriceAlert]]:
    """Compteur non lues + 10 derniers événements déclenchés (tous labels)."""
    from sqlalchemy import func
    unseen_count = db.scalar(
        select(func.count()).select_from(PriceAlert).where(
            PriceAlert.user_id == user_id,
            PriceAlert.active.is_(False),
            PriceAlert.seen.is_(False),
        )
    ) or 0
    items = list(
        db.scalars(
            select(PriceAlert)
            .where(PriceAlert.user_id == user_id, PriceAlert.active.is_(False))
            .order_by(PriceAlert.triggered_at.desc().nullslast())
            .limit(10)
        ).all()
    )
    return unseen_count, items


def mark_all_seen(db: Session, user_id: int) -> int:
    """Marque toutes les notifications de l'utilisateur comme lues."""
    count = 0
    for alert in db.scalars(
        select(PriceAlert).where(
            PriceAlert.user_id == user_id,
            PriceAlert.active.is_(False),
            PriceAlert.seen.is_(False),
        )
    ).all():
        alert.seen = True
        count += 1
    db.commit()
    return count


def delete_alert(db: Session, user_id: int, alert_id: int) -> None:
    """Supprime une alerte (active ou déjà déclenchée) appartenant à l'utilisateur."""
    alert = db.scalar(
        select(PriceAlert).where(PriceAlert.id == alert_id, PriceAlert.user_id == user_id)
    )
    if alert is None:
        raise AlertError("Alerte introuvable")
    db.delete(alert)
    db.commit()
