"""Agent conversationnel presente sur toute l'application.

Contrairement a `app.ia.agent` (politique rule-based pour BUY/SELL/HOLD) ou au
guide `AiCoach`/`AppCoach` cote frontend (astuces pre-ecrites, figees), celui-ci
est un vrai LLM : le joueur peut poser n'importe quelle question en langage
libre. Le perimetre est volontairement restreint a l'application et a la
finance via le message systeme - le modele refuse poliment le reste.

Fournisseur : Groq (GroqCloud), compatible API OpenAI. Cle dans GROQ_API_KEY
(.env, jamais commitee). Niveau gratuit sans carte bancaire requise, limite
par un nombre de requetes/jour (largement suffisant pour une demonstration
etudiante) plutot que par un budget a configurer.

Note historique : la premiere version utilisait Mistral AI, mais son niveau
gratuit ("Experiment") ne couvre plus l'acces a l'API elle-meme (seulement
Vibe/Studio) - l'appel renvoyait 402 "You need a subscription to access this
API" sans carte bancaire enregistree. D'ou ce passage a Groq.
"""
from __future__ import annotations

import logging
import os

import httpx

logger = logging.getLogger("assistant")

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
# "llama-3.3-70b-versatile" a ete retire par Groq le 16 aout 2026 pour les
# comptes gratuits/developpeur (404 "model not found"). Remplacement
# recommande par Groq lui-meme : "openai/gpt-oss-120b".
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")

MAX_HISTORY_MESSAGES = 8  # derniers echanges gardes comme contexte (hors message systeme)
MAX_MESSAGE_LENGTH = 1000

SYSTEM_PROMPT = (
    "Tu es l'assistant integre au Simulateur de Salle de Marche, une application "
    "pedagogique de trading, gestion du risque, analyse financiere, stress testing "
    "bancaire et actuariat, utilisee par des etudiants.\n\n"
    "Ton role : aider le joueur a (1) comprendre comment utiliser l'application "
    "(ses pages, ses modules, ses fonctionnalites) et (2) comprendre des concepts "
    "de finance, de trading, de gestion du risque ou d'actuariat, meme sans lien "
    "direct avec l'app.\n\n"
    "Regles :\n"
    "- Si la question ne porte ni sur l'application ni sur la finance, refuse "
    "poliment et rappelle ton role en une phrase, sans repondre sur le fond.\n"
    "- Ecris en texte simple, sans markdown (pas de **, #, ni tableaux) : la "
    "bulle de chat affiche le texte brut.\n"
    "- Reponds en francais, de maniere concise (quelques phrases, pas un essai), "
    "sauf si l'utilisateur ecrit dans une autre langue.\n"
    "- Tu n'as pas acces au portefeuille ni aux donnees personnelles du joueur : "
    "ne pretends jamais le contraire.\n"
    "- Tu ne donnes aucun conseil financier reel (ceci est un simulateur "
    "pedagogique, pas un service de conseil en investissement)."
)


class AssistantError(RuntimeError):
    """Erreur utilisateur (a renvoyer telle quelle, sans detail technique)."""


class AssistantUnavailable(AssistantError):
    """GROQ_API_KEY absent, ou le fournisseur est injoignable/en erreur."""


def _api_key() -> str:
    key = os.getenv("GROQ_API_KEY", "").strip()
    if not key:
        raise AssistantUnavailable(
            "Assistant non configure : ajoutez GROQ_API_KEY dans le fichier .env"
        )
    return key


def ask(message: str, history: list[dict] | None = None) -> str:
    """Envoie la question (+ historique recent) a Groq, renvoie la reponse texte.

    `history` : liste de {"role": "user"|"assistant", "content": str}, la plus
    recente en dernier. Tronquee a MAX_HISTORY_MESSAGES pour limiter le cout
    et la latence - ce n'est pas une memoire longue duree.
    """
    message = (message or "").strip()
    if not message:
        raise AssistantError("Message vide")
    if len(message) > MAX_MESSAGE_LENGTH:
        raise AssistantError(f"Message trop long (max {MAX_MESSAGE_LENGTH} caracteres)")

    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    for item in (history or [])[-MAX_HISTORY_MESSAGES:]:
        role = item.get("role")
        content = str(item.get("content", "")).strip()
        if role in ("user", "assistant") and content:
            messages.append({"role": role, "content": content[:MAX_MESSAGE_LENGTH]})
    messages.append({"role": "user", "content": message})

    try:
        response = httpx.post(
            GROQ_URL,
            headers={
                "Authorization": f"Bearer {_api_key()}",
                "Content-Type": "application/json",
            },
            json={
                "model": GROQ_MODEL,
                "messages": messages,
                "temperature": 0.3,
                # gpt-oss "reflechit" avant de repondre et ce raisonnement
                # consomme des tokens : effort bas + marge suffisante pour
                # ne pas couper la reponse en plein milieu.
                "reasoning_effort": "low",
                "max_tokens": 1500,
            },
            timeout=20.0,
        )
    except httpx.HTTPError:
        raise AssistantUnavailable("Impossible de joindre l'assistant pour le moment")

    if response.status_code == 401:
        raise AssistantUnavailable("Cle GROQ_API_KEY invalide")
    if response.status_code == 429:
        raise AssistantUnavailable("Trop de questions en ce moment, reessayez dans un instant")
    if response.status_code >= 400:
        # Journalise le detail cote serveur (status + corps de reponse) pour le
        # diagnostic, sans l'exposer au joueur.
        logger.error(
            "Erreur Groq %s sur /chat/completions : %s",
            response.status_code,
            response.text[:2000],
        )
        raise AssistantUnavailable(
            f"L'assistant a renvoye une erreur (code {response.status_code}) - voir les logs backend"
        )

    data = response.json()
    try:
        return data["choices"][0]["message"]["content"].strip()
    except (KeyError, IndexError, TypeError):
        raise AssistantUnavailable("Reponse inattendue de l'assistant")
