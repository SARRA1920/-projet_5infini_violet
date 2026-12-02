import os

import redis

from app.core.security import REFRESH_TOKEN_EXPIRE_DAYS

REFRESH_TTL_SECONDS = REFRESH_TOKEN_EXPIRE_DAYS * 24 * 3600

_client: redis.Redis | None = None


def get_redis() -> redis.Redis:
    """Client Redis unique (créé au premier usage)."""
    global _client
    if _client is None:
        _client = redis.Redis.from_url(
            os.getenv("REDIS_URL", "redis://redis:6379/0"),
            decode_responses=True,
        )
    return _client


def _token_key(jti: str) -> str:
    return f"refresh:{jti}"


def _user_key(user_id: int) -> str:
    return f"user_refresh:{user_id}"


def store_refresh_token(user_id: int, jti: str) -> None:
    """Enregistre un refresh token actif (expire tout seul après 7 jours)."""
    pipe = get_redis().pipeline()
    pipe.set(_token_key(jti), str(user_id), ex=REFRESH_TTL_SECONDS)
    pipe.sadd(_user_key(user_id), jti)
    pipe.expire(_user_key(user_id), REFRESH_TTL_SECONDS)
    pipe.execute()


def consume_refresh_token(user_id: int, jti: str) -> bool:
    """Marque le jeton comme utilisé. Renvoie False s'il n'était plus actif.

    DEL est atomique : si deux requêtes présentent le même jeton, une seule réussit.
    """
    r = get_redis()
    if r.delete(_token_key(jti)) == 1:
        r.srem(_user_key(user_id), jti)
        return True
    return False


def revoke_all_user_tokens(user_id: int) -> None:
    """Invalide toutes les sessions d'un utilisateur."""
    r = get_redis()
    jtis = r.smembers(_user_key(user_id))
    if jtis:
        r.delete(*[_token_key(j) for j in jtis])
    r.delete(_user_key(user_id))