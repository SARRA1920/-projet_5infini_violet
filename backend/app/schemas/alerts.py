"""Schémas des alertes de prix et de la protection des positions."""
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field


class AlertCreate(BaseModel):
    """Création d'une alerte (page Marchés ou protection manuelle).

    direction est facultative pour les protections : stop_loss -> "below",
    take_profit -> "above". Une alerte libre (label "alert") doit choisir
    sa direction explicitement.
    """
    symbol: str = Field(min_length=1, max_length=20)
    direction: Literal["above", "below"] | None = None
    threshold: Decimal = Field(gt=0, max_digits=18, decimal_places=4)
    action: Literal["notify", "auto_sell"] = "notify"
    quantity: Decimal | None = Field(default=None, gt=0, max_digits=18, decimal_places=6)
    label: Literal["alert", "stop_loss", "take_profit"] = "alert"


class AlertOut(BaseModel):
    id: int
    symbol: str
    direction: str
    threshold: Decimal
    action: str
    quantity: Decimal | None = None
    label: str
    active: bool
    seen: bool
    triggered_at: datetime | None = None
    triggered_price: Decimal | None = None
    executed_quantity: Decimal | None = None
    note: str | None = None
    created_at: datetime


class NotificationsOut(BaseModel):
    """Réponse de la cloche : compteur + derniers événements déclenchés."""
    unseen: int
    items: list[AlertOut]


class ProtectionRequest(BaseModel):
    """Protection d'une position : niveaux + mode choisi par l'utilisateur.

    mode "auto"   -> écrit stop_loss / take_profit sur la position
                     (le planificateur vend tout seul au seuil) ;
    mode "notify" -> pose des alertes "Me notifier" aux mêmes niveaux
                     (aucune vente automatique).
    stop_loss / take_profit à None effacent le niveau correspondant.
    """
    stop_loss: Decimal | None = Field(default=None, gt=0, max_digits=18, decimal_places=4)
    take_profit: Decimal | None = Field(default=None, gt=0, max_digits=18, decimal_places=4)
    mode: Literal["auto", "notify"]


class ProtectionOut(BaseModel):
    symbol: str
    mode: str                      # "auto" | "notify" | "none"
    stop_loss: Decimal | None = None
    take_profit: Decimal | None = None
    stop_alert_id: int | None = None
    take_alert_id: int | None = None
