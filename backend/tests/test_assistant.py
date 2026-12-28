"""Tests de l'agent conversationnel : la logique (perimetre, limites, erreurs),
pas la qualite des reponses de Mistral (hors de portee de tests automatises).
L'appel HTTP reel est toujours simule - aucun test ne depend d'une vraie cle API.
"""
import pytest
from fastapi.testclient import TestClient

from app.core.security import create_access_token
from app.models.models import User, UserRole
from app.services import assistant


# ---------- app.services.assistant ----------
def test_ask_refuse_message_vide():
    with pytest.raises(assistant.AssistantError):
        assistant.ask("   ")


def test_ask_refuse_message_trop_long():
    with pytest.raises(assistant.AssistantError):
        assistant.ask("a" * (assistant.MAX_MESSAGE_LENGTH + 1))


def test_ask_signale_cle_api_manquante(monkeypatch):
    monkeypatch.delenv("MISTRAL_API_KEY", raising=False)
    with pytest.raises(assistant.AssistantUnavailable):
        assistant.ask("Comment fonctionne le stop-loss ?")


def test_ask_appelle_mistral_et_renvoie_la_reponse(monkeypatch):
    monkeypatch.setenv("MISTRAL_API_KEY", "cle-de-test")

    captured = {}

    class FakeResponse:
        status_code = 200

        def json(self):
            return {"choices": [{"message": {"content": "  Voici la reponse.  "}}]}

    def fake_post(url, headers=None, json=None, timeout=None):
        captured["url"] = url
        captured["headers"] = headers
        captured["json"] = json
        return FakeResponse()

    monkeypatch.setattr(assistant.httpx, "post", fake_post)

    reply = assistant.ask(
        "Comment fonctionne le stop-loss ?",
        history=[{"role": "user", "content": "Bonjour"}, {"role": "assistant", "content": "Salut !"}],
    )

    assert reply == "Voici la reponse."
    assert captured["headers"]["Authorization"] == "Bearer cle-de-test"
    roles = [m["role"] for m in captured["json"]["messages"]]
    assert roles[0] == "system"
    assert roles[-1] == "user"
    assert captured["json"]["messages"][-1]["content"] == "Comment fonctionne le stop-loss ?"


def test_ask_erreur_401_renvoie_message_clair(monkeypatch):
    monkeypatch.setenv("MISTRAL_API_KEY", "cle-invalide")

    class FakeResponse:
        status_code = 401

        def json(self):
            return {}

    monkeypatch.setattr(assistant.httpx, "post", lambda *a, **k: FakeResponse())

    with pytest.raises(assistant.AssistantUnavailable):
        assistant.ask("Question")


# ---------- app.api.assistant (endpoint) ----------
def test_chat_endpoint_exige_authentification(monkeypatch):
    import app.main as main_module

    client = TestClient(main_module.app)
    r = client.post("/assistant/chat", json={"message": "Bonjour"})
    assert r.status_code in (401, 403)


def test_chat_endpoint_appelle_l_assistant(monkeypatch, db):
    import app.main as main_module
    from app.core.database import get_db

    def _override_get_db():
        yield db
    main_module.app.dependency_overrides[get_db] = _override_get_db

    u = User(email="assistant-test@test.com", username="assistant_test", hashed_password="x", role=UserRole.USER)
    db.add(u)
    db.commit()
    token = create_access_token(u.id, u.role.value)

    monkeypatch.setattr(assistant, "ask", lambda message, history=None: "Reponse simulee")

    client = TestClient(main_module.app)
    r = client.post(
        "/assistant/chat",
        json={"message": "Comment acheter une action ?"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert r.status_code == 200, r.text
    assert r.json() == {"reply": "Reponse simulee"}

    main_module.app.dependency_overrides.clear()
