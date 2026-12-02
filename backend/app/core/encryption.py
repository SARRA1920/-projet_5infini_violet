
import os
from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from sqlalchemy import String
from sqlalchemy.types import TypeDecorator


@lru_cache(maxsize=1)
def _fernet() -> MultiFernet:
    """Construit le chiffreur à partir de ENCRYPTION_KEY."""

    raw = os.getenv("ENCRYPTION_KEY", "")
    keys = [key.strip() for key in raw.split(",") if key.strip()]

    if not keys:
        raise RuntimeError(
            "ENCRYPTION_KEY manquant : ajoutez-le dans le fichier .env"
        )

    return MultiFernet([Fernet(key.encode("utf-8")) for key in keys])


class EncryptedString(TypeDecorator):
    """Colonne texte chiffrée avec Fernet."""

    impl = String
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None

        if not isinstance(value, str):
            raise TypeError("EncryptedString accepte uniquement des chaînes.")

        return _fernet().encrypt(value.encode("utf-8")).decode("utf-8")

    def process_result_value(self, value, dialect):
        if value is None:
            return None

        try:
            return _fernet().decrypt(value.encode("utf-8")).decode("utf-8")
        except InvalidToken as exc:
            raise ValueError(
                "Déchiffrement impossible : ENCRYPTION_KEY incorrecte "
                "ou donnée corrompue."
            ) from exc
