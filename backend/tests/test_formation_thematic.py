"""Formations thématiques (IA / Actuariat) : contenus, notation et persistance des scores."""
from datetime import datetime

import pytest

from app.models.models import FormationScore, User
from app.services import formation_thematic


def test_deux_themes_disponibles():
    themes = formation_thematic.list_themes()
    assert [t["theme"] for t in themes] == ["ia", "actuariat"]
    assert all(t["questions"] == 12 and t["terms"] >= 10 for t in themes)


def test_le_client_ne_recoit_pas_les_reponses():
    for theme in formation_thematic.THEMES:
        pub = formation_thematic.public_quiz(theme)
        assert "answer" not in str(pub)
        for q in pub["questions"]:
            assert "answer" not in q and "explanation" not in q


def test_theme_inconnu_leve_erreur():
    with pytest.raises(formation_thematic.ThemeError):
        formation_thematic.load_quiz("astronomie")


def test_notation_tout_juste():
    for theme in formation_thematic.THEMES:
        quiz = formation_thematic.load_quiz(theme)
        answers = {q["id"]: q["answer"] for q in quiz["questions"]}
        r = formation_thematic.grade(theme, answers)
        assert r["score"] == r["max_score"] > 0
        assert r["correct"] == r["total"] == 12
        assert all(d["correct"] for d in r["details"])


def test_notation_aucune_reponse():
    r = formation_thematic.grade("ia", {})
    assert r["score"] == 0 and r["correct"] == 0
    assert all(not d["correct"] and d["chosen"] is None for d in r["details"])


def test_notation_mauvaise_reponse():
    quiz = formation_thematic.load_quiz("ia")
    q0 = quiz["questions"][0]
    wrong = (q0["answer"] + 1) % len(q0["options"])
    r = formation_thematic.grade("ia", {q0["id"]: wrong})
    assert r["score"] == 0 and r["correct"] == 0
    assert r["details"][0]["explanation"]  # l'explication pédagogique est renvoyée


def test_persistance_meilleur_score(db):
    """Deux tentatives : on garde le meilleur score, on incrémente les essais."""
    user = User(email="a@b.co", username="a", hashed_password="x")
    db.add(user)
    db.commit()

    quiz = formation_thematic.load_quiz("ia")
    all_right = {q["id"]: q["answer"] for q in quiz["questions"]}
    half = {q["id"]: q["answer"] for q in quiz["questions"][:6]}

    # 1re tentative : 6 bonnes réponses
    r1 = formation_thematic.grade("ia", half)
    db.add(
        FormationScore(
            user_id=user.id, theme="ia",
            best_score=r1["score"], max_score=r1["max_score"],
            attempts=1, last_done_at=datetime.utcnow(),
        )
    )
    db.commit()

    # 2e tentative (meilleure) : simule la logique de l'endpoint
    r2 = formation_thematic.grade("ia", all_right)
    score = db.query(FormationScore).filter_by(user_id=user.id, theme="ia").one()
    score.attempts += 1
    score.best_score = max(score.best_score, r2["score"])
    db.commit()

    assert score.attempts == 2
    assert score.best_score == r2["score"] == r2["max_score"]
