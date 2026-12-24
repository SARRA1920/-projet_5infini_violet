"""Formations thématiques : IA et Actuariat.

Même esprit que le QCM de placement (`services/placement.py`) mais :
- répétables : on peut repasser une formation autant de fois qu'on veut ;
- purement pédagogiques : aucun impact sur le niveau du joueur ;
- chaque thème (ia, actuariat) a son propre fichier JSON : glossaire de
  définitions + questions à choix multiples avec explications ;
- les bonnes réponses ne quittent jamais le serveur (public_quiz les retire).

Les scores sont enregistrés dans `formation_scores` pour afficher la
meilleure tentative dans la liste des formations.
"""
import json
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
THEMES: dict[str, str] = {"ia": "Formation IA", "actuariat": "Formation Actuariat"}


class ThemeError(Exception):
    """Thème inconnu (message affichable)."""


def _quiz_path(theme: str) -> Path:
    if theme not in THEMES:
        raise ThemeError("Thème de formation inconnu")
    return DATA_DIR / f"formation_{theme}.json"


def load_quiz(theme: str) -> dict:
    with open(_quiz_path(theme), encoding="utf-8") as f:
        return json.load(f)


def public_quiz(theme: str) -> dict:
    """Glossaire + questions du thème, sans les réponses ni les explications.

    Les questions emportent leur `hint` pédagogique (un coup de pouce qui
    oriente la réflexion sans jamais révéler la réponse), le glossaire passe
    tel quel (chapitres, analogies, exemples TradeLab) et les métadonnées
    (`objectives`, `minutes`) alimentent l'écran d'introduction.
    """
    quiz = load_quiz(theme)
    questions = [
        {
            "id": q["id"],
            "points": q["points"],
            "prompt": q["prompt"],
            "options": q["options"],
            "hint": q.get("hint", ""),
        }
        for q in quiz["questions"]
    ]
    return {
        "theme": theme,
        "title": THEMES[theme],
        "glossary": quiz["glossary"],
        "questions": questions,
        "max_score": sum(q["points"] for q in quiz["questions"]),
        "objectives": quiz.get("objectives", []),
        "minutes": quiz.get("minutes", 10),
    }


def list_themes() -> list[dict]:
    """Métadonnées des formations thématiques, pour la liste sur /formation."""
    out = []
    for theme in THEMES:
        quiz = load_quiz(theme)
        out.append(
            {
                "theme": theme,
                "title": THEMES[theme],
                "story": quiz["story"],
                "terms": len(quiz["glossary"]),
                "questions": len(quiz["questions"]),
                "max_score": sum(q["points"] for q in quiz["questions"]),
                "minutes": quiz["minutes"],
            }
        )
    return out


def grade(theme: str, answers: dict[int, int]) -> dict:
    """Note les réponses {id_question: index_choisi}. Question sans réponse = 0 point."""
    quiz = load_quiz(theme)
    score = 0
    correct = 0
    details = []
    for q in quiz["questions"]:
        chosen = answers.get(q["id"])
        ok = chosen == q["answer"]
        if ok:
            score += q["points"]
            correct += 1
        details.append(
            {
                "id": q["id"],
                "correct": ok,
                "chosen": chosen,
                "answer": q["answer"],
                "explanation": q["explanation"],
            }
        )
    max_score = sum(q["points"] for q in quiz["questions"])
    return {
        "theme": theme,
        "score": score,
        "max_score": max_score,
        "correct": correct,
        "total": len(quiz["questions"]),
        "details": details,
    }
