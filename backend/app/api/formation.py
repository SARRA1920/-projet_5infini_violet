from datetime import datetime

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.models import Asset, CrisisRun, FormationScore, User, UserRole
from app.services import crisis as rooms
from app.services import formation_thematic, placement, progression

router = APIRouter(prefix="/formation", tags=["formation"])


class ThematicSubmission(BaseModel):
    # {id_question: index de l'option choisie}
    answers: dict[int, int]


@router.get("/themes")
def list_thematic_formations(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Formations thématiques (IA, Actuariat) : métadonnées + progression de l'utilisateur.

    Robustesse : si la table formation_scores n'existe pas encore (migration
    a1b2c3d4e5f6 non appliquée), la liste est quand même renvoyée, sans
    scores — mieux que de faire disparaître les formations de /formation.
    """
    scores = {}
    try:
        scores = {
            s.theme: s
            for s in db.scalars(
                select(FormationScore).where(FormationScore.user_id == user.id)
            ).all()
        }
    except SQLAlchemyError:
        # table absente : scores vides, les formations restent visibles
        db.rollback()
    return [
        {**t, "best_score": scores[t["theme"]].best_score if t["theme"] in scores else None,
         "attempts": scores[t["theme"]].attempts if t["theme"] in scores else 0}
        for t in formation_thematic.list_themes()
    ]


@router.get("/themes/{theme}/quiz")
def get_thematic_quiz(theme: str, user: User = Depends(get_current_user)):
    """Glossaire et questions d'une formation thématique (sans les réponses)."""
    try:
        return formation_thematic.public_quiz(theme)
    except formation_thematic.ThemeError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc))


@router.post("/themes/{theme}/submit")
def submit_thematic_formation(
    theme: str,
    body: ThematicSubmission,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Note une tentative de formation thématique et enregistre le meilleur score.

    Répétable : une nouvelle tentative met à jour best_score (si meilleur)
    et attempts. Aucun impact sur le niveau du joueur.
    """
    try:
        result = formation_thematic.grade(theme, body.answers)
    except formation_thematic.ThemeError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc))

    try:
        score = db.scalars(
            select(FormationScore).where(
                FormationScore.user_id == user.id, FormationScore.theme == theme
            )
        ).first()
        if score is None:
            db.add(
                FormationScore(
                    user_id=user.id,
                    theme=theme,
                    best_score=result["score"],
                    max_score=result["max_score"],
                    attempts=1,
                    last_done_at=datetime.utcnow(),
                )
            )
        else:
            score.attempts += 1
            score.best_score = max(score.best_score, result["score"])
            score.max_score = result["max_score"]
            score.last_done_at = datetime.utcnow()
        db.commit()
    except SQLAlchemyError:
        # table formation_scores absente (migration non appliquée) :
        # la correction est quand même renvoyée, seul l'enregistrement du
        # score est impossible — le frontend affiche l'information.
        db.rollback()
    return result


class PlacementSubmission(BaseModel):
    # {id_question: index de l'option choisie}
    answers: dict[int, int]


@router.post("/guide/seen")
def mark_guide_seen(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Marque le guide d'accueil comme vu (terminé ou passé). Sans effet si déjà fait."""
    if user.guide_seen_at is None:
        user.guide_seen_at = datetime.utcnow()
        db.commit()
    return {"guide_seen_at": user.guide_seen_at}


@router.get("/placement")
def get_placement(user: User = Depends(get_current_user)):
    """Glossaire et questions du QCM (sans les réponses)."""
    return {"already_done": user.level is not None, "level": user.level, **placement.public_quiz()}


@router.post("/placement")
def submit_placement(
    body: PlacementSubmission,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Note le QCM et enregistre le niveau. Une seule passation par utilisateur."""
    if user.level is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Le test de niveau a déjà été passé")
    result = placement.grade(body.answers)
    user.level = result["level"]
    user.placement_score = result["score"]
    user.placement_done_at = datetime.utcnow()
    db.commit()
    return result


@router.post("/placement/skip")
def skip_placement(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Passe le test de niveau et démarre directement en débutant.

    Contrairement a submit_placement, aucun score n'est enregistre
    (placement_score reste None) pour distinguer un skip d'un vrai 0/36.
    """
    if user.level is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Le test de niveau a déjà été passé")
    user.level = "debutant"
    user.placement_score = None
    user.placement_done_at = datetime.utcnow()
    db.commit()
    return {"level": user.level, "skipped": True}


# ---------- Salles de crise ----------
class TradeRequest(BaseModel):
    symbol: str
    side: Literal["buy", "sell"]
    quantity: float = Field(gt=0)


def _is_admin(user: User) -> bool:
    return getattr(user.role, "value", user.role) == UserRole.ADMIN.value


def _require_placed(user: User) -> None:
    if not _is_admin(user) and user.level is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Passe d'abord le test de niveau")


def _names(db: Session) -> dict[str, str]:
    return {a.symbol: a.name for a in db.scalars(select(Asset)).all()}


def _own_run(db: Session, run_id: int, user: User) -> CrisisRun:
    run = db.get(CrisisRun, run_id)
    if run is None or run.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Tentative introuvable")
    if rooms.expire_if_needed(run, datetime.utcnow()):
        db.commit()
    return run


@router.get("/rooms")
def list_rooms(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _require_placed(user)
    now = datetime.utcnow()
    runs = db.scalars(select(CrisisRun).where(CrisisRun.user_id == user.id)).all()
    for r in runs:
        rooms.expire_if_needed(r, now)
    db.commit()
    result = []
    for key in rooms.list_keys():
        crisis = rooms.load_crisis(key)
        mine = [r for r in runs if r.crisis_key == key]
        done = [r for r in mine if r.status != "active" and r.score is not None]
        validated = any(progression.is_validating(r) for r in mine)
        active = next((r for r in mine if r.status == "active"), None)
        meta = crisis["meta"]
        result.append(
            {
                "key": key,
                "name": meta["name"],
                "level": meta["level"],
                "story": meta["story"],
                "total_days": len(crisis["calendar"]),
                "time_limit_seconds": rooms.time_limit_seconds(crisis),
                "start": crisis["calendar"][0],
                "end": crisis["calendar"][-1],
                "locked": not rooms.can_enter(user.level, _is_admin(user), crisis),
                "attempts": len(done),
                "best_score": max((r.score for r in done), default=None),
                "active_run_id": active.id if active else None,
                "validated": validated,
            }
        )
    return result


@router.post("/rooms/{key}/start")
def start_room(key: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Entre dans une salle : reprend la tentative en cours, ou en crée une nouvelle."""
    _require_placed(user)
    now = datetime.utcnow()
    try:
        crisis = rooms.load_crisis(key)
    except rooms.RoomError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc))
    if not rooms.can_enter(user.level, _is_admin(user), crisis):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Cette salle est réservée à un niveau supérieur")

    actives = db.scalars(
        select(CrisisRun).where(CrisisRun.user_id == user.id, CrisisRun.status == "active")
    ).all()
    for r in actives:
        rooms.expire_if_needed(r, now)
    for r in actives:
        if r.status == "active":
            if r.crisis_key == key:
                db.commit()
                return rooms.build_state(r, now, _names(db))
            raise HTTPException(status.HTTP_409_CONFLICT, "Une autre salle est déjà en cours : termine-la d'abord")

    run = rooms.start_run(user.id, key, now)
    db.add(run)
    db.commit()
    return rooms.build_state(run, now, _names(db))


@router.get("/runs/{run_id}")
def get_run(run_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    run = _own_run(db, run_id, user)
    return rooms.build_state(run, datetime.utcnow(), _names(db))


@router.post("/runs/{run_id}/trade")
def run_trade(
    run_id: int,
    body: TradeRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    run = _own_run(db, run_id, user)
    now = datetime.utcnow()
    try:
        rooms.trade(run, body.symbol, body.side, body.quantity, now)
    except rooms.RoomError as exc:
        db.commit()
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc))
    db.commit()
    return rooms.build_state(run, now, _names(db))


@router.post("/runs/{run_id}/next")
def run_next(run_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    run = _own_run(db, run_id, user)
    now = datetime.utcnow()
    try:
        rooms.advance(run, now)
    except rooms.RoomError as exc:
        db.commit()
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc))
    promotion = None
    if run.status == "finished" and not _is_admin(user):
        all_runs = db.scalars(select(CrisisRun).where(CrisisRun.user_id == user.id)).all()
        promotion = progression.apply_promotion(user, all_runs)
    db.commit()
    state = rooms.build_state(run, now, _names(db))
    if promotion:
        state["promotion"] = promotion
    return state


@router.get("/progress")
def get_progress(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Avancement vers le niveau suivant : salles validées parmi celles du niveau actuel."""
    _require_placed(user)
    runs = db.scalars(select(CrisisRun).where(CrisisRun.user_id == user.id)).all()
    return progression.progress(user.level, runs)


@router.get("/leaderboard")
def get_leaderboard(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Classement général et par salle (tentatives terminées, tous les joueurs avec leur pseudo)."""
    return progression.leaderboard(db, user.id)

