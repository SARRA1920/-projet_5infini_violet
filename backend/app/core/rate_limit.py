import os

from fastapi import Request
from fastapi.responses import JSONResponse
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded

from app.core.token_store import get_redis
from app.services.audit import AuditOp, get_client_ip, log_event

# Limites par IP. Modifie-les ici, elles s'appliquent partout.
LOGIN_LIMIT = "5/minute"
REGISTER_LIMIT = "10/hour"
RESET_PASSWORD_LIMIT = "3/hour"
ASSISTANT_LIMIT = "10/minute"  # agent conversationnel (cout API, abus)


def client_ip(request: Request) -> str:
    return get_client_ip(request) or "unknown"


limiter = Limiter(
    key_func=client_ip,
    storage_uri=os.getenv("REDIS_URL", "redis://redis:6379/0"),
    # Si Redis est indisponible, on bascule en mémoire plutôt que de renvoyer une erreur 500.
    in_memory_fallback_enabled=True,
    # Permet de désactiver la limitation dans les tests (RATE_LIMIT_ENABLED=false).
    enabled=os.getenv("RATE_LIMIT_ENABLED", "true").lower() != "false",
)


def rate_limit_exceeded_handler(request: Request, exc: RateLimitExceeded) -> JSONResponse:
    """Répond 429 et trace l'événement dans audit_log."""
    ip = client_ip(request)

    # Un seul log par IP, par route et par minute : sans cela, un attaquant qui insiste
    # remplirait audit_log d'une ligne par requête bloquée.
    try:
        first = bool(get_redis().set(f"rl_logged:{ip}:{request.url.path}", "1", nx=True, ex=60))
    except Exception:
        first = True

    if first:
        log_event(
            AuditOp.RATE_LIMITED,
            details={"path": request.url.path, "limit": exc.detail},
            request=request,
        )

    return JSONResponse(
        status_code=429,
        content={"detail": "Trop de tentatives. Réessayez dans quelques instants."},
    )