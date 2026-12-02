
from datetime import datetime, timezone
from decimal import Decimal

import jwt
import pytest
from fastapi import FastAPI, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials
from fastapi.testclient import TestClient
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded

from app.api.deps import get_current_user, require_admin
from app.core import rate_limit, security
from app.models.models import User, UserRole
from app.services import audit

SECRET = "secret-de-test-uniquement-0123456789-abcdefghij"


@pytest.fixture(autouse=True)
def jwt_secret(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", SECRET)


# ---------- Jetons ----------
def test_access_token_valable_15_minutes():
    payload = security.decode_access_token(
        security.create_access_token(1, "user")
    )
    remaining = payload["exp"] - datetime.now(timezone.utc).timestamp()
    assert 14 * 60 < remaining <= 15 * 60


def test_access_token_expire(monkeypatch):
    monkeypatch.setattr(security, "ACCESS_TOKEN_EXPIRE_MINUTES", -1)
    token = security.create_access_token(1, "user")
    with pytest.raises(jwt.ExpiredSignatureError):
        security.decode_access_token(token)


def test_refresh_token_refuse_comme_access_token():
    refresh_token = security.create_refresh_token(1)
    with pytest.raises(jwt.PyJWTError):
        security.decode_access_token(refresh_token)


# ---------- Contrôle d'accès ----------
def test_non_admin_refuse():
    with pytest.raises(HTTPException) as exc:
        require_admin(User(role=UserRole.USER))
    assert exc.value.status_code == 403


def test_admin_accepte():
    admin = User(role=UserRole.ADMIN)
    assert require_admin(admin) is admin


class FakeDb:
    def __init__(self, user):
        self.user = user

    def get(self, model, pk):
        return self.user


def test_compte_bloque_refuse_avec_un_jeton_valide():
    token = security.create_access_token(1, "user")
    credentials = HTTPAuthorizationCredentials(
        scheme="Bearer",
        credentials=token
    )
    blocked = User(id=1, role=UserRole.USER, is_blocked=True)

    with pytest.raises(HTTPException) as exc:
        get_current_user(credentials=credentials, db=FakeDb(blocked))

    assert exc.value.status_code == 401


# ---------- Rate limiting ----------
class FakeRedis:
    def __init__(self):
        self.keys = set()

    def set(self, key, value, nx=False, ex=None):
        if nx and key in self.keys:
            return None

        self.keys.add(key)
        return True


def test_rate_limit_renvoie_429_et_ecrit_une_seule_fois_dans_l_audit(monkeypatch):
    events = []

    # Une seule instance partagée pendant tout le test
    fake_redis = FakeRedis()

    monkeypatch.setattr(
        rate_limit,
        "log_event",
        lambda *args, **kwargs: events.append(args)
    )

    monkeypatch.setattr(
        rate_limit,
        "get_redis",
        lambda: fake_redis
    )

    limiter = Limiter(
        key_func=rate_limit.client_ip,
        storage_uri="memory://"
    )

    app = FastAPI()
    app.state.limiter = limiter

    app.add_exception_handler(
        RateLimitExceeded,
        rate_limit.rate_limit_exceeded_handler
    )

    @app.get("/ping")
    @limiter.limit("3/minute")
    def ping(request: Request):
        return {"ok": True}

    client = TestClient(app)

    codes = [
        client.get("/ping").status_code
        for _ in range(5)
    ]

    assert codes == [200, 200, 200, 429, 429]
    assert len(events) == 1
    assert events[0][0] == audit.AuditOp.RATE_LIMITED


# ---------- Journal d'audit ----------
class FakeSession:
    def __init__(self):
        self.added = []
        self.committed = False
        self.rolled_back = False
        self.closed = False

    def add(self, obj):
        self.added.append(obj)

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled_back = True

    def close(self):
        self.closed = True


def test_log_event_ecrit_une_ligne_et_masque_les_secrets(monkeypatch):
    fake = FakeSession()
    monkeypatch.setattr(audit, "SessionLocal", lambda: fake)

    audit.log_event(
        audit.AuditOp.LOGIN_FAILED,
        user_id=7,
        details={
            "email": "a@b.c",
            "password": "motdepasse123",
            "amount": Decimal("12.50")
        },
    )

    assert fake.committed and fake.closed

    row = fake.added[0]
    assert row.operation_type == "LOGIN_FAILED"
    assert row.user_id == 7
    assert row.details["password"] == "***"
    assert row.details["amount"] == "12.50"


def test_log_event_ne_leve_jamais_d_exception(monkeypatch):
    class BrokenSession(FakeSession):
        def commit(self):
            raise RuntimeError("base indisponible")

    fake = BrokenSession()
    monkeypatch.setattr(audit, "SessionLocal", lambda: fake)

    audit.log_event(audit.AuditOp.LOGIN, user_id=1)

    assert fake.rolled_back and fake.closed


# ---------- En-têtes HTTP et CORS ----------
def test_en_tetes_de_securite():
    from app.main import app

    response = TestClient(app).get("/health")

    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert "max-age" in response.headers["strict-transport-security"]
    assert response.headers["referrer-policy"] == "no-referrer"


def test_cors_refuse_une_origine_inconnue():
    from app.main import app

    client = TestClient(app)
    preflight = {"Access-Control-Request-Method": "GET"}

    refused = client.options(
        "/health",
        headers={
            "Origin": "http://evil.example",
            **preflight
        }
    )

    assert "access-control-allow-origin" not in refused.headers

    allowed = client.options(
        "/health",
        headers={
            "Origin": "http://localhost:3000",
            **preflight
        }
    )

    assert allowed.headers["access-control-allow-origin"] == "http://localhost:3000"
