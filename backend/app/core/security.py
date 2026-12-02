import os
import uuid
from datetime import datetime, timedelta, timezone

import jwt
from pwdlib import PasswordHash

password_hash = PasswordHash.recommended()
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "15"))
REFRESH_TOKEN_EXPIRE_DAYS = int(os.getenv("REFRESH_TOKEN_EXPIRE_DAYS", "7"))


def hash_password(password: str) -> str:
    """Hache un mot de passe avec Argon2."""
    return password_hash.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    """Vérifie un mot de passe. Un hash invalide compte comme un échec."""
    try:
        return password_hash.verify(password, hashed)
    except Exception:
        return False


def _jwt_secret() -> str:
    secret = os.getenv("JWT_SECRET")
    if not secret:
        raise RuntimeError("JWT_SECRET manquant : ajoutez-le dans le fichier .env")
    return secret


def create_access_token(user_id: int, role: str) -> str:
    """Jeton d'identité, valable 15 minutes. Il ne contient ni cash ni positions."""
    expire = datetime.now(timezone.utc) + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    payload = {"sub": str(user_id), "role": role, "type": "access", "exp": expire}
    return jwt.encode(payload, _jwt_secret(), algorithm=ALGORITHM)


def create_refresh_token(user_id: int) -> str:
    """Jeton de renouvellement, valable 7 jours.

    Le "jti" est un identifiant unique : il servira à révoquer ce jeton (rotation).
    Il ne contient pas le rôle, qui est relu en base à chaque renouvellement.
    """
    expire = datetime.now(timezone.utc) + timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS)
    payload = {
        "sub": str(user_id),
        "type": "refresh",
        "jti": uuid.uuid4().hex,
        "exp": expire,
    }
    return jwt.encode(payload, _jwt_secret(), algorithm=ALGORITHM)


def decode_access_token(token: str) -> dict:
    """Décode un jeton d'accès. Lève jwt.PyJWTError s'il est invalide, expiré ou d'un autre type."""
    payload = jwt.decode(token, _jwt_secret(), algorithms=[ALGORITHM])
    if payload.get("type") != "access":
        raise jwt.InvalidTokenError("Type de jeton invalide")
    return payload


def decode_refresh_token(token: str) -> dict:
    """Décode un refresh token. Lève jwt.PyJWTError s'il est invalide, expiré ou d'un autre type."""
    payload = jwt.decode(token, _jwt_secret(), algorithms=[ALGORITHM])
    if payload.get("type") != "refresh":
        raise jwt.InvalidTokenError("Type de jeton invalide")
    return payload