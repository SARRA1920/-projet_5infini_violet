from fastapi.testclient import TestClient
from app.core.security import create_access_token
from app.models.models import User, UserRole


def test_classement_endpoint_reachable(db):
    import app.main as main_module
    from app.core.database import get_db

    def _override_get_db():
        yield db
    main_module.app.dependency_overrides[get_db] = _override_get_db

    u = User(email="t2@test.com", username="t2", hashed_password="x", role=UserRole.USER)
    db.add(u)
    db.commit()
    token = create_access_token(u.id, u.role.value)
    client = TestClient(main_module.app)
    r = client.get("/salles-de-jeu/classement", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200, r.text
    assert set(r.json().keys()) == {"overall", "rooms"}
    assert {room["key"] for room in r.json()["rooms"]} == {"evenement", "strategie", "ia", "temps-reel"}

    main_module.app.dependency_overrides.clear()
