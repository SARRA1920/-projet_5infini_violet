"""API des alertes de prix et de la protection des positions.

Préfixe /trading/alerts (et non /alerts) : le proxy Vite du frontend route
déjà ^/trading/ vers le backend — aucune configuration nouvelle côté frontend.

Pages servies :
- cloche de notifications (AppShell) : GET /notifications, POST /seen-all ;
- page Marchés : POST / (créer), GET / (liste), DELETE /{id} ;
- page Portefeuille : GET /protection, PATCH /protection/{symbol}.
"""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.models import User
from app.schemas.alerts import (
    AlertCreate,
    AlertOut,
    NotificationsOut,
    ProtectionOut,
    ProtectionRequest,
)
from app.services.alerts import (
    AlertError,
    create_alert,
    delete_alert,
    list_alerts,
    mark_all_seen,
    notifications,
    protection_state,
    set_protection,
)
from app.services.prices import PriceUnavailableError

router = APIRouter(prefix="/trading/alerts", tags=["alerts"])


def _alert_out(alert) -> AlertOut:
    return AlertOut(
        id=alert.id,
        symbol=alert.symbol,
        direction=alert.direction,
        threshold=alert.threshold,
        action=alert.action,
        quantity=alert.quantity,
        label=alert.label,
        active=alert.active,
        seen=alert.seen,
        triggered_at=alert.triggered_at,
        triggered_price=alert.triggered_price,
        executed_quantity=alert.executed_quantity,
        note=alert.note,
        created_at=alert.created_at,
    )


@router.post("", response_model=AlertOut, status_code=status.HTTP_201_CREATED)
def create_price_alert(
    body: AlertCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Crée une alerte de prix (avertir ou vendre automatiquement au seuil)."""
    try:
        alert = create_alert(
            db,
            current_user.id,
            body.symbol,
            body.direction,
            body.threshold,
            action=body.action,
            quantity=body.quantity,
            label=body.label,
        )
    except AlertError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from None
    except PriceUnavailableError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from None
    db.commit()
    db.refresh(alert)
    return _alert_out(alert)


@router.get("", response_model=list[AlertOut])
def list_price_alerts(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Toutes les alertes de l'utilisateur : actives d'abord, puis déclenchées."""
    return [_alert_out(alert) for alert in list_alerts(db, current_user.id)]


@router.delete("/{alert_id}")
def remove_price_alert(
    alert_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Supprime une alerte (active ou déjà déclenchée)."""
    try:
        delete_alert(db, current_user.id, alert_id)
    except AlertError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from None
    return {"deleted": True}


@router.get("/notifications", response_model=NotificationsOut)
def get_notifications(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Cloche : compteur de non lues + 10 derniers événements déclenchés."""
    unseen, items = notifications(db, current_user.id)
    return NotificationsOut(unseen=unseen, items=[_alert_out(alert) for alert in items])


@router.post("/seen-all")
def mark_notifications_seen(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Marque toutes les notifications de l'utilisateur comme lues."""
    count = mark_all_seen(db, current_user.id)
    return {"unseen": 0, "marked": count}


@router.get("/protection", response_model=list[ProtectionOut])
def list_protection(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """État de protection de chaque position ouverte (mode + niveaux + alertes)."""
    from sqlalchemy import select
    from app.models.models import Asset, Portfolio, Position

    portfolio = db.scalar(
        select(Portfolio)
        .where(Portfolio.user_id == current_user.id)
        .order_by(Portfolio.id)
        .limit(1)
    )
    if portfolio is None:
        return []
    rows = db.execute(
        select(Asset.symbol)
        .join(Position, Position.asset_id == Asset.id)
        .where(Position.portfolio_id == portfolio.id, Position.is_open.is_(True))
        .order_by(Asset.symbol)
    ).scalars().all()
    return [ProtectionOut(**protection_state(db, current_user.id, symbol)) for symbol in rows]


@router.patch("/protection/{symbol}", response_model=ProtectionOut)
def update_protection(
    symbol: str,
    body: ProtectionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Pose, modifie ou efface la protection (stop-loss / take-profit) d'une position.

    mode "auto" : vente automatique au seuil (moteur historique du carnet).
    mode "notify" : simple avertissement — l'utilisateur garde la main.
    """
    try:
        state = set_protection(
            db, current_user.id, symbol, body.stop_loss, body.take_profit, body.mode
        )
    except AlertError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from None
    except PriceUnavailableError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from None
    db.commit()
    return ProtectionOut(**state)
