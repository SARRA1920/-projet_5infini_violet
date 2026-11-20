import logging
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Any

from fastapi import Request

from app.core.database import SessionLocal
from app.models.models import AuditLog

logger = logging.getLogger(__name__)


class AuditOp:
    """Types d'opérations tracées."""
    LOGIN = "LOGIN"
    LOGIN_FAILED = "LOGIN_FAILED"
    LOGIN_BLOCKED = "LOGIN_BLOCKED"
    ORDER_BUY = "ORDER_BUY"
    ORDER_SELL = "ORDER_SELL"
    ADMIN_CONFIG_CHANGE = "ADMIN_CONFIG_CHANGE"
    ADMIN_ROLE_CHANGE = "ADMIN_ROLE_CHANGE"
    ADMIN_USER_BLOCK = "ADMIN_USER_BLOCK"
    ADMIN_USER_UNBLOCK = "ADMIN_USER_UNBLOCK"
    REFRESH_REUSE = "REFRESH_REUSE"
    RATE_LIMITED = "RATE_LIMITED"


# Toute clé qui contient l'un de ces mots est masquée dans les détails.
_SENSITIVE_WORDS = ("password", "passwd", "token", "secret", "authorization", "api_key")


def _clean(value: Any) -> Any:
    """Rend les détails JSON-compatibles (Decimal, dates, enums) et masque les secrets."""
    if isinstance(value, dict):
        return {
            str(k): "***" if any(w in str(k).lower() for w in _SENSITIVE_WORDS) else _clean(v)
            for k, v in value.items()
        }
    if isinstance(value, (list, tuple, set)):
        return [_clean(v) for v in value]
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, (Decimal, datetime, date)):
        return str(value)
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def get_client_ip(request: Request | None) -> str | None:
    if request is None:
        return None
    forwarded = request.headers.get("x-forwarded-for")  # présent derrière un proxy
    if forwarded:
        return forwarded.split(",")[0].strip()[:45]
    return request.client.host if request.client else None


def log_event(
    operation_type: str,
    user_id: int | None = None,
    details: dict | None = None,
    request: Request | None = None,
) -> None:
    """Écrit une ligne dans audit_log.

    - Utilise sa propre session : le log est conservé même si la transaction
      de la route est annulée (ordre refusé, par exemple).
    - Ne lève jamais d'exception : un souci d'audit ne doit pas casser la requête.
    """
    db = SessionLocal()
    try:
        db.add(
            AuditLog(
                user_id=user_id,
                operation_type=operation_type,
                details=_clean(details) if details else None,
                ip_address=get_client_ip(request),
            )
        )
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("Échec de l'écriture dans audit_log (%s)", operation_type)
    finally:
        db.close()