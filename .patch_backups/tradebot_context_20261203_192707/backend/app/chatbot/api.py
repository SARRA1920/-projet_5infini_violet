"""Routes du chatbot, sous /api/chatbot.

Toutes les routes exigent un utilisateur connecté (même JWT que le reste
de la plateforme). Le POST /message ne lève jamais : il renvoie toujours
une réponse utilisable par le widget.

Mémoire de conversation : le POST /message accepte un champ ``history``
optionnel (derniers échanges renvoyés par le widget). Aucune borne ne
rejette le contenu : message vide → invitation à reformuler, message trop
long → tronqué, historique trop fourni → le moteur ne garde que les 8
derniers tours (500 caractères max chacun). Résultat : un 422 sur le
CONTENU est impossible — le serveur reste sans état (stateless).
"""

from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.models import User

from . import engine, knowledge

router = APIRouter(prefix="/api/chatbot", tags=["chatbot"])

MODULES_COVERED = [
    "Trading et portefeuille", "Gestion du risque",
    "Analyse fondamentale (screener, ratios, verdict)",
    "Formation", "IA (prédiction, agent, sentiment, backtest, précision)",
    "Backtest de stratégies (hold, SMA, RSI, MACD)",
    "Stress testing (SHAP)", "Actuariat", "Salles de jeu", "Classement",
    "Administration", "Architecture & Docker",
]


class ChatTurnIn(BaseModel):
    """Un échange passé, renvoyé par le widget pour la mémoire multi-tours.

    Volontairement SANS borne de longueur : une borne ici rejetterait en 422
    des échanges légitimes (une réponse du bot dépasse largement 500
    caractères — bug v2 corrigé en v4). Le moteur tronque lui-même chaque
    tour à 500 caractères et ne garde que les 8 derniers.
    """

    role: Literal["user", "bot"]
    text: str = ""


class ChatMessageIn(BaseModel):
    message: str = Field(
        ...,
        description="Question de l'utilisateur (tronquée côté serveur, jamais rejetée)",
    )
    history: list[ChatTurnIn] | None = Field(
        default=None,
        description="Derniers échanges — le moteur ne garde que les 8 derniers",
    )
    page: str | None = Field(
        default=None,
        max_length=120,
        description="Route de l'interface où se trouve l'utilisateur (ex. « /ia ») — "
                    "permet « c'est quoi ce graphique ? » et le re-classement contextuel",
    )
    context: str | None = Field(
        default=None,
        description="Texte visible à l'écran (extrait de l'interface capturé par le "
                    "widget) — le LLM « lit » ce que l'utilisateur voit ; tronqué "
                    "côté serveur, jamais rejeté",
    )

    def historique(self) -> list[dict]:
        return [{"role": t.role, "text": t.text} for t in (self.history or [])]


class ChatReplyOut(BaseModel):
    answer: str
    sources: list[str] = []
    suggestions: list[str] = []
    mode: str = "local"  # "local" | "llm" | "erreur"


class ChatStatusOut(BaseModel):
    module: str = "TradeBot"
    version: str = "1.4"
    llm_configure: bool
    n_topics: int
    n_docs_sections: int
    docs_sources: list[str]
    n_tools: int
    modules: list[str]


_MESSAGE_MAX_CHARS = 2000  # au-delà : tronqué, jamais rejeté


@router.post("/message", response_model=ChatReplyOut)
def chat_message(
    body: ChatMessageIn,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Pose une question à l'assistant (avec la mémoire de conversation du widget).

    Jamais de 422 sur le contenu : message vide → invitation à reformuler,
    message trop long → tronqué avant le moteur.
    """
    propre = body.message.strip()[:_MESSAGE_MAX_CHARS]
    if not propre:
        return ChatReplyOut(
            answer="Écris ta question et je m'occupe du reste 🙂",
            suggestions=knowledge.suggestions()[:4],
        )
    ecran = " ".join((body.context or "").split())[:2000]  # tronqué, jamais rejeté
    return engine.answer(db, current_user, propre, body.historique(),
                         page=body.page, ecran=ecran)


@router.get("/status", response_model=ChatStatusOut)
def chat_status(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """État du chatbot : LLM configuré ? Combien de fiches et de docs ?"""
    s = knowledge.stats()
    return ChatStatusOut(
        llm_configure=engine.llm_configure(),
        n_topics=s["n_topics"],
        n_docs_sections=s["n_docs_sections"],
        docs_sources=s["docs_sources"],
        n_tools=len(engine.tools.TOOLS) + 1,  # + outil de prédiction IA
        modules=MODULES_COVERED,
    )


@router.get("/suggestions")
def chat_suggestions(
    current_user: User = Depends(get_current_user),
):
    """Questions d'exemple pour démarrer la conversation."""
    return {"suggestions": knowledge.suggestions()}
