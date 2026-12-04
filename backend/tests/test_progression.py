from datetime import datetime

from app.models.models import CrisisRun, User, UserRole
from app.services import progression

NOW = datetime(2026, 11, 12, 12, 0, 0)


def run(db, user, key, score, status="finished"):
    r = CrisisRun(
        user_id=user.id, crisis_key=key, status=status, started_at=NOW, finished_at=NOW,
        day_index=10, cash=100000.0, positions={}, equity_curve=[], score=score,
        return_pct=score, max_drawdown_pct=1.0,
    )
    db.add(r)
    db.flush()
    return r


def player(db, name, level="debutant", role=UserRole.USER):
    u = User(email=f"{name}@x.com", username=name, hashed_password="x", role=role, level=level)
    db.add(u)
    db.flush()
    return u


def test_salle_validee_seulement_si_terminee_et_score_au_moins_3(db, seed_data):
    u = seed_data["user"]
    runs = [
        run(db, u, "covid_2020", 3.0),                      # juste au seuil : validée
        run(db, u, "brexit_2016", 2.9),                     # trop bas
        run(db, u, "euro_debt_2011", 50.0, status="timeout"),  # temps écoulé : ne valide pas
    ]
    assert progression.validated_keys(runs) == {"covid_2020"}


def test_progression_un_sur_deux(db, seed_data):
    u = seed_data["user"]
    u.level = "debutant"
    p = progression.progress(u.level, [run(db, u, "covid_2020", 8.0)])
    assert (p["done"], p["required"], p["next_level"]) == (1, 2, "intermediaire")


def test_montee_de_niveau_quand_les_deux_salles_sont_validees(db, seed_data):
    u = seed_data["user"]
    u.level = "debutant"
    runs = [run(db, u, "covid_2020", 5.0)]
    assert progression.apply_promotion(u, runs) is None
    assert u.level == "debutant"
    runs.append(run(db, u, "brexit_2016", 4.0))
    promo = progression.apply_promotion(u, runs)
    assert promo["from"] == "debutant" and promo["to"] == "intermediaire"
    assert u.level == "intermediaire"


def test_le_niveau_pro_est_le_maximum(db, seed_data):
    u = seed_data["user"]
    u.level = "pro"
    runs = [run(db, u, k, 10.0) for k in ("crisis_2008", "rates_2022")]
    assert progression.apply_promotion(u, runs) is None
    assert progression.progress("pro", runs)["next_level"] is None


def test_classement_meilleur_score_par_joueur_et_admin_exclu(db, seed_data):
    a = seed_data["user"]          # testuser
    b = player(db, "bob")
    admin = player(db, "boss", level=None, role=UserRole.ADMIN)
    run(db, a, "covid_2020", 5.0)
    run(db, a, "covid_2020", 9.0)             # meilleur essai de testuser
    run(db, b, "covid_2020", 7.0)
    run(db, admin, "covid_2020", 99.0)        # admin : exclu
    run(db, b, "brexit_2016", 20.0, status="timeout")  # incomplet : ne compte pas
    board = progression.leaderboard(db, me_id=a.id)

    covid = next(r for r in board["rooms"] if r["key"] == "covid_2020")["entries"]
    assert [(e["username"], e["score"], e["rank"]) for e in covid] == [("testuser", 9.0, 1), ("bob", 7.0, 2)]
    assert covid[0]["is_me"] and not covid[1]["is_me"]

    brexit = next(r for r in board["rooms"] if r["key"] == "brexit_2016")["entries"]
    assert brexit == []

    assert [(e["username"], e["total"]) for e in board["overall"]] == [("testuser", 9.0), ("bob", 7.0)]


def test_egalite_meme_rang(db, seed_data):
    a = seed_data["user"]
    b = player(db, "bob")
    run(db, a, "covid_2020", 6.0)
    run(db, b, "covid_2020", 6.0)
    entries = next(r for r in progression.leaderboard(db, a.id)["rooms"] if r["key"] == "covid_2020")["entries"]
    assert [e["rank"] for e in entries] == [1, 1]


def _event_run(db, user, score, status="finished"):
    from app.models.models import EventRun

    r = EventRun(
        user_id=user.id, event_key="covid_2020", status=status, started_at=NOW, finished_at=NOW,
        day_index=10, cash=100000.0, positions={}, equity_curve=[], score=score,
        return_pct=score, max_drawdown_pct=1.0,
    )
    db.add(r)
    db.flush()
    return r


def _ai_run(db, user, score, status="finished"):
    from datetime import date

    from app.models.models import AiRun

    r = AiRun(
        user_id=user.id, symbol="TEST", window_start=date(2024, 1, 1), shock_pct=0.2, shock_day=15,
        status=status, started_at=NOW, finished_at=NOW, day_index=10, cash=100000.0, positions={},
        equity_curve=[], score=score, return_pct=score, max_drawdown_pct=1.0,
    )
    db.add(r)
    db.flush()
    return r


def _multiplayer_participant(db, user, score, room_status="finished"):
    from datetime import date

    from app.models.models import MultiplayerRoom, RoomParticipant

    room = MultiplayerRoom(
        code="ABC123", host_id=user.id, market="stock", symbol="TEST", watchlist=[],
        window_start=date(2024, 1, 1), shock_pct=0.2, shock_day=15, status=room_status,
        started_at=NOW, day_index=20, tick_seconds=15,
    )
    db.add(room)
    db.flush()
    p = RoomParticipant(
        room_id=room.id, user_id=user.id, joined_at=NOW, cash=100000.0, positions={},
        equity_curve=[], score=score, return_pct=score, max_drawdown_pct=1.0,
    )
    db.add(p)
    db.flush()
    return p


def test_games_leaderboard_classe_par_type_de_salle_pas_par_formation(db, seed_data):
    """Le classement des Salles de jeu (games_leaderboard) ignore completement la
    Formation (CrisisRun) et se base sur Evenement/Strategie/IA/Temps reel."""
    a = seed_data["user"]          # testuser
    b = player(db, "bob2")
    admin = player(db, "boss2", level=None, role=UserRole.ADMIN)

    # Un bon score en Formation ne doit PAS apparaitre dans ce classement.
    run(db, a, "covid_2020", 999.0)

    _event_run(db, a, 5.0)
    _event_run(db, a, 9.0)   # meilleur essai de testuser sur Evenement
    _event_run(db, b, 7.0)
    _event_run(db, admin, 99.0)  # admin exclu

    _ai_run(db, a, 3.0)
    _multiplayer_participant(db, b, 4.0)

    board = progression.games_leaderboard(db, me_id=a.id)

    evenement = next(r for r in board["rooms"] if r["key"] == "evenement")["entries"]
    assert [(e["username"], e["score"], e["rank"]) for e in evenement] == [("testuser", 9.0, 1), ("bob2", 7.0, 2)]

    temps_reel = next(r for r in board["rooms"] if r["key"] == "temps-reel")["entries"]
    assert [(e["username"], e["score"]) for e in temps_reel] == [("bob2", 4.0)]

    totals = {e["username"]: (e["total"], e["rooms_done"]) for e in board["overall"]}
    assert totals["testuser"] == (12.0, 2)  # 9.0 (evenement) + 3.0 (ia), Formation non comptee
    assert totals["bob2"] == (11.0, 2)      # 7.0 (evenement) + 4.0 (temps reel)
    assert "boss2" not in totals


def test_games_leaderboard_ignore_les_salles_non_terminees(db, seed_data):
    a = seed_data["user"]
    _event_run(db, a, 20.0, status="active")
    _multiplayer_participant(db, a, 20.0, room_status="active")

    board = progression.games_leaderboard(db, me_id=a.id)
    assert next(r for r in board["rooms"] if r["key"] == "evenement")["entries"] == []
    assert next(r for r in board["rooms"] if r["key"] == "temps-reel")["entries"] == []
