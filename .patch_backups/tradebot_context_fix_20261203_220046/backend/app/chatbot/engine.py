"""Moteur de réponse du chatbot (v7 : intentions multiples, glossaire, conseils).

Pipeline (tout en français, tolérant aux accents) :
1. petits échanges (bonjour, salut, merci, « ça marche pas »…) → réponses dédiées ;
2. détection d'un symbole d'actif + intention « prédire » → prédiction IA live ;
3. glossaire : définition d'un terme (« c'est quoi le P/E ? », « VaR ») ;
4. conseil guidé : plan d'action construit sur les données réelles du portefeuille ;
5. intention « explication » (« comment marche… ») → base de connaissances ;
6. score des outils « live » (portefeuille, ordres, actus, fondamentales…) ;
7. base de connaissances : réponse composée (fiche principale ciblée, les
   suivantes résumées) + clarification si deux sujets sont ex æquo ;
8. à défaut : prédiction si un symbole traînait, sinon aperçu + pistes.

Mémoire multi-tours : le widget renvoie l'historique récent (optionnel,
validé et borné côté API). Le moteur s'en sert pour :
- réutiliser le dernier symbole discuté (« et maintenant ? » après
  « prédis-moi AAPL » rejoue la prédiction sur AAPL) ;
- compléter une question vague avec le dernier sujet (« plus de détails »).
L'historique est aussi passé au LLM optionnel (conversation cohérente).

LLM optionnel : si CHATBOT_LLM_API_KEY est défini, la réponse locale est
ENRICHIE par un modèle OpenAI-compatible (prompt ancré sur la base de
connaissances et les données live, timeout 25 s, repli silencieux sur la
réponse locale en cas d'erreur). Sans clé, tout fonctionne en 100 % local.
"""

from __future__ import annotations

import difflib
import json
import logging
import os
import re
import unicodedata

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.models import Asset, User

from . import knowledge, pages, tools

# LLM optionnel (aucun appel réseau tant que la clé n'est pas fournie).
_LLM_API_KEY = os.getenv("CHATBOT_LLM_API_KEY", "").strip()
_LLM_BASE_URL = os.getenv("CHATBOT_LLM_BASE_URL", "https://api.openai.com/v1").rstrip("/")
_LLM_MODEL = os.getenv("CHATBOT_LLM_MODEL", "gpt-4o-mini")
_LLM_TIMEOUT = 25.0

# Journal : toute erreur interne atterrit avec son traceback dans les logs du
# conteneur (`docker compose logs backend`) — une panne reste diagnostiquable.
logger = logging.getLogger("chatbot")

# Mots du message à ne JAMAIS traiter comme un symbole d'actif.
_SYMBOL_BLACKLIST = {"IA", "SL", "TP", "PRM", "USD", "BVMT", "SHAP", "IC", "VAR"}

# Bornes de l'historique renvoyé par le client (redondant avec la validation
# Pydantic : le moteur reste sûr même appelé directement).
_HISTORY_MAX_TURNS = 8
_HISTORY_MAX_CHARS = 500

# Tournures de relance : « et maintenant ? », « plus de détails », « pour lui ? »
_FOLLOWUP_MARKERS = (
    "et pour", "et maintenant", "et ca", "et ça", "et lui", "pour lui", "pour elle",
    "lui aussi", "elle aussi", "encore", "plus de details", "plus de details",
    "explique mieux", "ca donne quoi", "ça donne quoi", "et alors", "detaille",
    "et le prix", "et la prediction", "continue",
)

# Tournures qui demandent une EXPLICATION : la base de connaissances répond
# alors AVANT les outils live — « Comment marche le carnet d'ordres ? » doit
# expliquer le mécanisme, pas montrer un carnet vide.
_EXPLICATION_PREFIXES = (
    "comment marche", "comment ca marche", "comment ça marche",
    "comment fonctionne", "c'est quoi", "cest quoi", "qu'est ce que",
    "quest ce que", "explique", "a quoi sert", "pourquoi", "what is",
    "what are", "how does", "how do", "explain", "quand utiliser",
)


def _norm(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in nfkd if not unicodedata.combining(c))


def _detect_symbol(db: Session, message: str) -> str | None:
    """Symbole d'actif présent dans la phrase (ex. « prédis-moi AAPL »)."""
    symbols = set(db.scalars(select(Asset.symbol)).all())
    upper_message = message.upper()
    for sym in symbols:
        if len(sym) >= 3 and re.search(rf"\b{re.escape(sym)}\b", upper_message):
            return sym
    # Sigles courts (2 lettres) seulement s'ils sont tapés en majuscules.
    for match in re.findall(r"\b[A-Z]{2,6}\b", message):
        if match in symbols and match not in _SYMBOL_BLACKLIST:
            return match
    # Tolérance de frappe sur les majuscules : « APPL » → AAPL, « TSLQ » → TSLA.
    for match in re.findall(r"\b[A-Z]{4,6}\b", message):
        if match in _SYMBOL_BLACKLIST or match in symbols:
            continue
        proches = difflib.get_close_matches(match, sorted(symbols), n=1, cutoff=0.75)
        if proches:
            return proches[0]
    return None


# ---------------------------------------------------------------------------
# Mémoire de conversation (historique renvoyé par le widget)
# ---------------------------------------------------------------------------


def _sanitize_history(history) -> list[dict]:
    """Nettoie et borne l'historique : [{'role': 'user'|'bot', 'text': str}]."""
    if not history:
        return []
    propre: list[dict] = []
    for turn in history[-_HISTORY_MAX_TURNS:]:
        role = turn.get("role") if isinstance(turn, dict) else getattr(turn, "role", None)
        text = turn.get("text") if isinstance(turn, dict) else getattr(turn, "text", None)
        if role not in ("user", "bot") or not isinstance(text, str) or not text.strip():
            continue
        propre.append({"role": role, "text": text.strip()[:_HISTORY_MAX_CHARS]})
    return propre


def _last_user_text(history: list[dict]) -> str:
    for turn in reversed(history):
        if turn["role"] == "user":
            return turn["text"]
    return ""


def _last_symbol_in_history(db: Session, history: list[dict]) -> str | None:
    """Dernier symbole d'actif discuté (messages utilisateur, du plus récent)."""
    for turn in reversed(history):
        if turn["role"] == "user":
            symbol = _detect_symbol(db, turn["text"])
            if symbol:
                return symbol
    return None


def _is_followup(norm: str) -> bool:
    """Message de relance : « et pour TLT ? », « plus de détails »…"""
    if any(marker in norm for marker in _FOLLOWUP_MARKERS):
        return True
    # Très court et interrogatif : « et ? », « pour lui ? »
    return len(norm.split()) <= 3 and "?" in norm


# ---------------------------------------------------------------------------
# Réponses dédiées (petits échanges)
# ---------------------------------------------------------------------------

# Réponse empathique commune aux messages « ça bloque » : résume le dépannage
# et demande la précision manquante (le repli n'invente rien).
_EMPATHIE = (
    "Désolé pour ce blocage ! Les cas les plus fréquents :\n\n"
    + knowledge.TOPICS_BY_ID["depannage"]["texte"]
    + "\n\nSi ce n'est pas ça, décris-moi exactement ce que tu vois (page, bouton, "
      "message d'erreur) et je te débloque.",
    ["Que peux-tu me demander ?", "Comment se connecter ?", "C'est quoi l'erreur 422 ?"],
)

_REPLIES = {
    "bonjour": (
        "Bonjour ! Je suis TradeBot, l'assistant de TradeLab. Je connais chaque module "
        "(trading, IA, stress testing, actuariat…) et je peux te donner des données live : "
        "portefeuille, ordres, actus, prédiction sur un actif… Que veux-tu savoir ?",
        ["Combien j'ai de liquidités ?", "Explique-moi la prédiction IA"],
    ),
    "qui es tu": (
        "Je suis TradeBot, le chatbot de la plateforme. Je m'appuie sur une base de "
        "connaissances couvrant tous les modules et interfaces, et sur des outils en "
        "lecture seule branchés sur la base (portefeuille, classement, IA…). Je peux "
        "aussi utiliser un modèle de langage si l'équipe l'a configuré.",
        ["Que sais-tu faire ?", "Aide-moi sur le trading"],
    ),
    "que sais tu faire": (
        "Quatre choses : (1) expliquer chaque module et chaque page de la plateforme ; "
        "(2) interroger tes données en lecture seule — portefeuille, ordres en attente, "
        "classement, sessions de jeu, précision de l'IA, actus, ratios fondamentaux ; "
        "(3) lancer une prédiction IA (« prédis-moi AAPL ») puis enchaîner (« et pour "
        "TLT ? ») grâce à la mémoire de conversation ; (4) reformuler tout cela avec un "
        "modèle de langage si l'équipe l'a configuré. Essaie !",
        knowledge.suggestions(),
    ),
    "merci": (
        "Avec plaisir ! N'hésite pas si tu as une autre question sur la plateforme.",
        knowledge.suggestions(),
    ),
    "salut": (
        "Salut ! Je suis TradeBot. Demande tes données (« mes positions », « le top du "
        "classement »), une explication (« comment marche le backtest ? ») ou une "
        "prédiction (« prédis-moi AAPL »).",
        knowledge.suggestions()[:3],
    ),
    "bonsoir": (
        "Bonsoir ! Je suis TradeBot. Demande tes données (« mes positions »), une "
        "explication (« comment marche le carnet d'ordres ? ») ou une définition "
        "(« c'est quoi la VaR ? »).",
        knowledge.suggestions()[:3],
    ),
    "hello": (
        "Hello! Je réponds en français comme en anglais : données live (« mes "
        "positions »), explications (« what is the backtest ? »), définitions "
        "(« what is VaR ? ») et prédictions (« prédis-moi AAPL »).",
        knowledge.suggestions()[:3],
    ),
    "coucou": (
        "Coucou ! Que veux-tu savoir sur la plateforme ?",
        knowledge.suggestions()[:3],
    ),
    "au revoir": (
        "Bonne séance de trading ! Je reste disponible sur toutes les pages, reviens "
        "quand tu veux.",
        ["Que peux-tu me demander ?", "C'est quoi l'actuariat ?"],
    ),
    "bye": (
        "Bonne séance de trading ! Je reste disponible sur toutes les pages, reviens "
        "quand tu veux.",
        ["Que peux-tu me demander ?", "C'est quoi l'actuariat ?"],
    ),
    "bonne journee": (
        "Bonne journée à toi ! Reviens quand tu veux pour ton portefeuille, une "
        "explication ou une prédiction.",
        ["Que peux-tu me demander ?"],
    ),
    "parfait": (
        "Content que ça t'aide ! Une autre question ?",
        knowledge.suggestions()[:3],
    ),
    "genial": (
        "Content que ça t'aide ! Une autre question ?",
        knowledge.suggestions()[:3],
    ),
    "nickel": (
        "Content que ça t'aide ! Une autre question ?",
        knowledge.suggestions()[:3],
    ),
    "marche pas": _EMPATHIE,
    "ca plante": _EMPATHIE,
    "plante": _EMPATHIE,
    "bug": _EMPATHIE,
    "beug": _EMPATHIE,
    "injoignable": _EMPATHIE,
    "erreur 401": _EMPATHIE,
    "erreur 422": _EMPATHIE,
    "401": _EMPATHIE,
    "403": _EMPATHIE,
    "422": _EMPATHIE,
}

# Mots d'intention « parler du cours/prédiction » d'un actif.
_PREDICTION_WORDS = ["predi", "previ", "prix", "cours", "forecast", "va aller"]

# Tournures qui demandent un CONSEIL sur quoi faire (« je fais quoi maintenant ? »,
# « dois-je acheter ? ») : réponse construite sur les données réelles du
# portefeuille — pas une fiche générique, pas un conseil financier.
_ADVICE_MARKERS = (
    "je fais quoi", "que dois je", "que dois-je", "dois je", "dois-je",
    "un conseil", "des conseils", "should i", "ou investir",
)


def _reponse_conseil(db: Session, user: User) -> tuple[str, list[str], list[str]] | None:
    """Plan d'action construit sur le portefeuille réel (outil portefeuille) ;
    renvoie None si aucune donnée (le moteur passera aux fiches)."""
    try:
        result = tools.portefeuille(db, user)
    except Exception:
        result = None
    if not result:
        return None
    lignes = result["lignes"]
    cash_line = next((l for l in lignes if l.startswith("Liquidités")), None)
    pos_lines = [l for l in lignes if l.startswith("•") and "Aucune position" not in l]
    notes: list[str] = [
        "Voici un plan d'action construit sur TON portefeuille (données live) :"
    ]
    if cash_line:
        notes.append("• " + cash_line + " → ta réserve, à déployer quand un signal est confirmé.")
    pnls: list[tuple[float, str]] = []
    for ligne in pos_lines:
        m = re.search(r"P&L latent ([+-][\d ,]+)", ligne)
        if m:
            try:
                pnls.append((float(m.group(1).replace(" ", "").replace(",", ".")), ligne))
            except ValueError:
                pass
    if pnls:
        pire, meilleure = min(pnls), max(pnls)
        if pire[0] < 0:
            notes.append(
                "• En perte : " + pire[1].lstrip("• ")
                + " → protège-la (stop-loss) ou réduis-la si ta thèse a changé."
            )
        if meilleure[0] > 0 and meilleure[1] != pire[1]:
            notes.append(
                "• En gain : " + meilleure[1].lstrip("• ")
                + " → sécurise une partie (take-profit) si tu veux verrouiller."
            )
    elif pos_lines:
        notes.append("• " + pos_lines[0].lstrip("• "))
    notes.append(
        "Méthode pédagogique (ce n'est pas un conseil financier) : 1) demande une "
        "prédiction IA sur l'actif visé ; 2) vérifie le sentiment des actus et l'agent "
        "de trading ; 3) teste la résistance de ton portefeuille (stress testing, VaR "
        "actuariat) ; 4) passe l'ordre avec un stop-loss sur la page Trading."
    )
    notes.append(
        "Si tu parlais plutôt des conseils de stratégie dans les salles de jeu, "
        "demande « comment marche une salle de stratégie »."
    )
    return "\n".join(notes), ["données live (Ton portefeuille)", "conseil guidé"], [
        "Prédis-moi AAPL", "Explique-moi le stress testing", "Comment passer un ordre ?",
    ]


def _format_tool(result: dict) -> str:
    return result["titre"] + "\n" + "\n".join(result["lignes"])


def _extraire_phrases(texte: str, toks: list[str], max_phrases: int = 3) -> str:
    """Phrases les plus pertinentes d'une fiche, dans l'ordre d'origine — la
    première est toujours gardée : elle pose le contexte. Une question ciblée
    (« comment marche le stop-loss ? ») mérite 3 phrases ciblées, pas 6
    paragraphes."""
    phrases = [p.strip() for p in re.split(r"(?<=[.!?])\s+|\n+", texte) if p.strip()]
    if len(phrases) <= max_phrases:
        return " ".join(phrases)

    def poids(phrase: str) -> int:
        # Sous-chaîne simple (pas de frontière de mot) : pour CHOISIR des
        # phrases dans une fiche déjà pertinente, le rappel prime —
        # « stop » doit reconnaître « stop_loss », « cours » reconnaître « courbes ».
        p = knowledge._norm(phrase)
        return sum(1 for t in toks if t in p)

    notees = sorted(
        ((poids(p), i) for i, p in enumerate(phrases) if poids(p) > 0),
        reverse=True,
    )[:max_phrases - 1]
    garde = {0} | {i for _, i in notees}
    return " ".join(phrases[i] for i in sorted(garde))


def _format_docs(message: str, hits: list[dict]) -> tuple[str, list[str]]:
    """Réponse composée : la fiche principale ciblée (phrases pertinentes),
    les suivantes résumées à leur première phrase — plus lisible que trois
    fiches entières collées. Dédoublonne les sources."""
    toks = knowledge.tokens(message)
    sources: list[str] = []
    premiere, reste = hits[0], hits[1:]
    sources.append(premiere["source"])
    parts = [f"▸ {premiere['titre']}\n{_extraire_phrases(premiere['texte'], toks)}"]
    for hit in reste:
        sources.append(hit["source"])
        phrase1 = re.split(r"(?<=[.!?])\s+|\n+", hit["texte"])[0].strip()
        if len(phrase1) > 170:  # une phrase d'appoint ne doit pas devenir un mur
            phrase1 = phrase1[:170].rsplit(" ", 1)[0].rstrip(",;:") + "…"
        parts.append(f"▸ {hit['titre']} : {phrase1}")
    return "\n".join(parts), list(dict.fromkeys(sources))


def _peut_clarifier(message: str, hits: list[dict],
                    boost: list[str] | None = None) -> tuple[str, list[str], list[str]] | None:
    """Deux sujets quasi ex æquo et match faible → demander plutôt que deviner.
    Sur un match franc (≥ 7 : titre + mots-clés) on répond directement : la
    clarification ne doit jamais transformer une question claire en
    questionnaire. Le boost de page est passé aussi : on juge le même
    classement que celui qui produira la réponse."""
    scores = knowledge.scores_top(message, boost_fiches=boost)
    if len(scores) < 2 or scores[0] >= 7 or scores[0] - scores[1] > 1:
        return None
    a, b = hits[0], hits[1]
    texte = (
        "Ta question peut viser deux sujets — dis-moi lequel :\n"
        f"• {a['titre']}\n• {b['titre']}"
    )
    return texte, [a["source"], b["source"]], [a["titre"], b["titre"]]


def _reponse_connaissances(message: str, hits: list[dict],
                           boost: list[str] | None = None) -> tuple[str, list[str], list[str]]:
    """Réponse depuis les fiches : clarification si ambigu, sinon composition."""
    clarif = _peut_clarifier(message, hits, boost)
    if clarif:
        return clarif
    texte, sources = _format_docs(message, hits)
    return texte, sources, knowledge.suggestions()[:3]


# Tournures « déictiques » : elles parlent de CE QUI EST À L'ÉCRAN. Le widget
# indique la page actuelle et le registre pages.py fournit l'explication.
_PAGE_MARKERS = (
    "cette page", "cet ecran", "ce graphique", "cette courbe", "cette figure",
    "ce chiffre", "cette jauge", "cette colonne", "ce tableau", "cette carte",
    "c'est quoi ce graphique", "c'est quoi cette courbe", "c'est quoi cette page",
    "c'est quoi cet ecran", "c'est quoi ce chiffre", "c'est quoi cette figure",
    "que montre ce graphique", "que montre cette courbe", "que montre cette page",
    "que montre cette figure", "what is this page", "what is this graph",
    "what is this chart", "what does this show", "explain this page",
    "explain this screen", "explain this figure", "a quoi sert cette page",
    "ca sert a quoi ici", "ou suis je", "ou suis-je", "quelle page",
    "je suis sur quelle",
)

# Signaux de débutant : visite guidée de la page actuelle, mots simples.
_NOVICE_MARKERS = (
    "je debute", "debutant", "je comprends rien", "je suis nouveau",
    "je suis nouvelle", "premiere fois", "par ou commencer", "par ou demarrer",
    "guide moi", "je sais pas quoi faire", "c'est quoi tout ca",
    "explique moi cette page", "trop de choses",
)


def _reponse_page(page: str | None, norm: str) -> tuple[str, list[str], list[str]] | None:
    """Explication de l'écran courant : « c'est quoi ce graphique ? », « je
    débute, c'est quoi tout ça ? », « où suis-je ? ». Renvoie None sans page
    connue ou sans tournure de page — les autres intentions prennent le relais."""
    entree = pages.page_entry(page)
    if not entree:
        return None
    deictique = any(m in norm for m in _PAGE_MARKERS)
    novice = any(m in norm for m in _NOVICE_MARKERS)
    if not (deictique or novice):
        return None
    if "ou suis je" in norm or "ou suis-je" in norm or "quelle page" in norm \
            or "je suis sur quelle" in norm:
        return (
            f"Tu es sur la page « {entree['nom']} » ({entree['route']}). "
            f"{entree['resume']}",
            ["contexte de page"],
            entree["suggestions"],
        )
    parties = [f"Tu es sur « {entree['nom']} » — voilà ce que tu as sous les yeux :"]
    parties.extend(f"• {titre} : {desc}" for titre, desc in entree["figures"])
    if novice:
        parties.append("Pas de panique : " + entree["debutant"])
    return "\n".join(parties), ["contexte de page"], entree["suggestions"]


def _local_answer(db: Session, user: User, message: str,
                  history: list[dict],
                  page: str | None = None) -> tuple[str, list[str], list[str]]:
    """Réponse 100 % locale (sans LLM) : (réponse, sources, suggestions).

    ``page`` : route de l'interface où se trouve l'utilisateur (envoyée par
    le widget) — explication de l'écran courant, guide débutant et
    re-classement contextuel des fiches et outils."""
    norm = _norm(message)
    boost = pages.fiches_boost(page)
    outil_page = pages.outil_de(page)

    # 1. Petits échanges.
    for key, (texte, sugg) in _REPLIES.items():
        if key in norm:
            return texte, ["réponses dédiées"], sugg

    # 2. Prédiction IA : symbole du message, sinon dernier symbole discuté
    #    (relance « et maintenant ? » / « et pour lui ? »).
    symbol = _detect_symbol(db, message)
    interroge_le_cours = any(w in norm for w in _PREDICTION_WORDS)
    if symbol is None and (interroge_le_cours or _is_followup(norm)):
        symbol = _last_symbol_in_history(db, history)
    if symbol and (interroge_le_cours or _is_followup(norm)):
        result = tools.prediction_ia(db, user, symbol)
        if result:
            return _format_tool(result), [f"module IA ({result['titre']})"], result["suggestions"]

    # 2 bis. Contexte de page : « c'est quoi ce graphique ? », « je débute,
    #        c'est quoi tout ça ? », « où suis-je ? » — l'explication de CE
    #        qui est à l'écran, pas une fiche générique.
    reponse_page = _reponse_page(page, norm)
    if reponse_page:
        return reponse_page

    # 3. Glossaire : définition d'un terme (« c'est quoi le P/E ? », « VaR ») —
    #    plus précis qu'une recherche par fiches pour une définition.
    terme = knowledge.glossaire(message)
    if terme:
        texte = f"{terme['terme']} : {terme['definition']}"
        if terme.get("voir"):
            texte += f"\n(Voir aussi : {terme['voir']}.)"
        return texte, ["glossaire"], knowledge.suggestions()[:3]

    # 4. Conseil guidé : « je fais quoi maintenant ? » — plan construit sur les
    #    données réelles du portefeuille (pas une fiche générique).
    if any(m in norm for m in _ADVICE_MARKERS):
        reponse = _reponse_conseil(db, user)
        if reponse:
            return reponse

    # 5. Intention « explication » : la base de connaissances répond AVANT les
    #    outils live. Sans fiche, on ira jusqu'au repli sans données live —
    #    elles ne répondent pas à un « comment ça marche ».
    veut_explication = any(p in norm for p in _EXPLICATION_PREFIXES)
    if veut_explication:
        hits = knowledge.search(message, k=3, boost_fiches=boost)
        if hits:
            return _reponse_connaissances(message, hits, boost)

    # 6. Outils live : le meilleur score d'intention gagne.
    if not veut_explication:
        best_id, best_score = None, 0
        for tool_id, spec in tools.TOOLS.items():
            score = sum(1 for w in spec["mots"] if _norm(w) in norm)
            if score > 0 and tool_id == outil_page:
                score += 1  # contexte de page : départage favorable — un outil
                # sans mot-clé ne doit jamais surgir pour une phrase vague
            if score > best_score:
                best_id, best_score = tool_id, score
        if best_id is not None:
            try:
                result = tools.TOOLS[best_id]["fn"](db, user)
            except Exception:
                result = None
            if result:
                return (
                    _format_tool(result),
                    [f"données live ({result['titre']})"],
                    result["suggestions"],
                )

    # 7. Base de connaissances (demandes de données restantes). En relance
    #    (« plus de détails », « et maintenant ? »), les mots du message seul
    #    sont trop faibles : on fusionne avec le dernier sujet — UNIQUEMENT
    #    pour une vraie relance ; une question vague nouvelle mérite un repli
    #    honnête, pas les fiches du sujet précédent.
    hits = knowledge.search(message, k=3, boost_fiches=boost)
    if history and _is_followup(norm):
        dernier = _last_user_text(history)
        if dernier:
            fusion = knowledge.search(dernier + " " + message, k=3, boost_fiches=boost)
            if fusion:
                hits = fusion
    if hits:
        return _reponse_connaissances(message, hits, boost)

    # 8. Rien trouvé : si un symbole a été repéré malgré tout (« what is
    #    APPL »), propose la prédiction plutôt qu'un repli sec. Sinon,
    #    aperçu + pistes « tu pensais peut-être à… ».
    if symbol:
        result = tools.prediction_ia(db, user, symbol)
        if result:
            return _format_tool(result), [f"module IA ({result['titre']})"], result["suggestions"]
    pistes = knowledge.sujets_proches(message)
    piste_txt = "Tu pensais peut-être à : " + " ; ".join(pistes) + " ?\n\n" if pistes else ""
    # Contexte de page : même en repli, les chips proposés sont ceux de
    # l'interface où se trouve l'utilisateur (pas une liste générique).
    entree_page = pages.page_entry(page)
    sugg = entree_page["suggestions"] if entree_page else knowledge.suggestions()
    return (
        "Je n'ai pas trouvé de réponse précise à ça.\n\n" + piste_txt
        + "Voici ce que je connais le mieux :\n"
        + knowledge.overview()
        + "\nReformule avec un nom de module (ex. « backtest », « actuariat », "
        "« salles de jeu ») ou demande une donnée live (ex. « mes positions »).",
        [],
        sugg,
    )


# ---------------------------------------------------------------------------
# Enrichissement LLM optionnel
# ---------------------------------------------------------------------------

_SYSTEM_PROMPT = (
    "Tu es TradeBot, l'assistant officiel de la plateforme TradeLab (simulateur de "
    "salle de marché universitaire). Réponds dans la langue de l'utilisateur. Règles strictes :\n"
    "1. Réponds clairement et de façon concise (environ 12 lignes si possible).\n"
    "2. Sujet : TradeLab, les marchés et la finance pédagogique. Une question "
    "générale (finance, économie, vocabulaire) mérite une réponse simple et "
    "pédagogique, reliée à TradeLab quand c'est pertinent — jamais de refus sec.\n"
    "3. Ne JAMAIS inventer de chiffres : utilise uniquement le CONTEXTE fourni "
    "(base de connaissances, données live, écran). S'il manque une donnée, dis-le.\n"
    "4. Si le contexte contient des données live de l'utilisateur, cite-les telles quelles.\n"
    "5. L'historique de conversation est fourni : tiens-en compte pour les relances "
    "courtes (« et pour TLT ? » reprend l'actif dont on venait de parler).\n"
    "6. Réponds à TOUTE question, même vague, mal formulée ou en anglais : "
    "reformule-la en une phrase, donne ta meilleure réponse à partir du CONTEXTE, "
    "puis propose 1-2 pistes concrètes. Ne renvoie JAMAIS l'utilisateur sans réponse.\n"
    "7. L'utilisateur est sur UNE page précise : PAGE ACTUELLE, TEXTE VISIBLE et "
    "IMAGE DE L'ÉCRAN décrivent son interface. Pour « c'est quoi ça ? », « ce "
    "graphique ? », « que montre cette figure ? », inspecte d'abord l'image, lis "
    "les titres, axes, légendes, valeurs et unités réellement visibles, puis relie "
    "l'explication aux données textuelles. Ne prétends jamais voir un détail absent.\n"
    "8. Réponds dans la langue du dernier message de l'utilisateur (français, anglais "
    "ou arabe). Explique les termes techniques comme à un débutant, sans jargon "
    "inutile, avec un exemple simple si cela aide.\n"
    "9. Aide aussi sur les questions générales raisonnables, même hors trading. "
    "Si la demande est hors périmètre de la plateforme, réponds normalement sans "
    "inventer de fonctions de TradeLab.\n"
    "10. Termine par une suggestion d'action quand c'est utile."
)


def _user_message_content(message: str, image_data_url: str | None = None):
    """Construit un message OpenAI-compatible texte + image si disponible."""
    if image_data_url and image_data_url.startswith((
        "data:image/jpeg;base64,", "data:image/png;base64,", "data:image/webp;base64,"
    )):
        return [
            {"type": "text", "text": message[:2000]},
            {"type": "image_url", "image_url": {"url": image_data_url, "detail": "high"}},
        ]
    return message[:2000]


def _llm_enrich(db: Session, user: User, message: str,
                local: tuple[str, list[str], list[str]],
                history: list[dict],
                page: str | None = None,
                ecran: str | None = None,
                image_data_url: str | None = None) -> tuple[str, str]:
    """Essaie le LLM ; renvoie (réponse, mode). Repli = réponse locale.

    C'est ici que le bot devient « intelligent » : le LLM reçoit la page
    actuelle, le TEXTE VISIBLE À L'ÉCRAN (ce que l'utilisateur voit vraiment),
    les fiches pertinentes, les données live et l'historique — et répond à
    TOUT, y compris aux questions vagues (« c'est quoi ça ? »)."""
    if not _LLM_API_KEY:
        return local[0], "local"
    try:
        import httpx
    except ImportError:  # ne doit pas arriver : httpx est dans requirements
        return local[0], "local"

    boost = pages.fiches_boost(page)
    hits = knowledge.search(message, k=3, boost_fiches=boost)
    if history and (not hits or _is_followup(_norm(message))):
        dernier = _last_user_text(history)
        if dernier:
            fusion = knowledge.search(dernier + " " + message, k=3, boost_fiches=boost)
            if fusion:
                hits = fusion
    live: dict | None = None
    symbol = _detect_symbol(db, message) or _last_symbol_in_history(db, history)
    if symbol and (any(w in _norm(message) for w in _PREDICTION_WORDS)
                   or _is_followup(_norm(message))):
        try:
            live = tools.prediction_ia(db, user, symbol)
        except Exception:
            live = None
    context_parts = [f"APERÇU PLATEFORME :\n{knowledge.overview()}"]
    entree_page = pages.page_entry(page)
    if entree_page:
        figures = "; ".join(f"{t} ({d})" for t, d in entree_page["figures"])
        context_parts.append(
            f"PAGE ACTUELLE DE L'UTILISATEUR : {entree_page['nom']} "
            f"({entree_page['route']}) — {entree_page['resume']} "
            f"Ce qu'il voit à l'écran : {figures}."
        )
    if ecran:
        context_parts.append(
            "TEXTE VISIBLE À L'ÉCRAN DE L'UTILISATEUR (extrait de l'interface) :\n"
            + ecran
        )
    for hit in hits:
        context_parts.append(f"DOC « {hit['titre']} » ({hit['source']}) :\n{hit['texte']}")
    if live:
        context_parts.append("DONNÉES LIVE UTILISATEUR :\n" + _format_tool(live))

    # Conversation : historique recent (6 tours max) puis le nouveau message.
    messages = [{"role": "system", "content": _SYSTEM_PROMPT
                 + "\n\nCONTEXTE :\n" + "\n\n".join(context_parts)[:12000]}]
    for turn in history[-6:]:
        messages.append({
            "role": "assistant" if turn["role"] == "bot" else "user",
            "content": turn["text"],
        })
    contenu_user = _user_message_content(message, image_data_url)
    messages.append({"role": "user", "content": contenu_user})

    payload = {
        "model": _LLM_MODEL,
        "messages": messages,
        "temperature": 0.3,
        "max_tokens": 1000,
    }
    try:
        with httpx.Client(timeout=_LLM_TIMEOUT) as client:
            response = client.post(
                f"{_LLM_BASE_URL}/chat/completions",
                headers={"Authorization": f"Bearer {_LLM_API_KEY}"},
                json=payload,
            )
            response.raise_for_status()
            content = response.json()["choices"][0]["message"]["content"]
            return str(content).strip() or local[0], "llm"
    except Exception:
        return local[0], "local"


# ---------------------------------------------------------------------------
# Mode AGENT (v10) : le LLM choisit et enchaîne des OUTILS réels, puis conclut
# ---------------------------------------------------------------------------

_AGENT_MAX_ETAPES = 4  # tours d'outils max : borne la latence et les coûts

_AGENT_SYSTEM = (
    "Tu es TradeBot, l'AGENT intelligent de la plateforme TradeLab (simulateur "
    "de salle de marché universitaire). Réponds dans la langue de l'utilisateur. "
    "Tu n'es pas un simple "
    "chatbot : tu as des OUTILS et tu AGIS. Politique stricte :\n"
    "1. Tout chiffre personnel ou de marché DOIT venir d'un appel d'outil — "
    "n'invente JAMAIS une donnée.\n"
    "2. Tu peux enchaîner PLUSIEURS outils dans le même tour avant de conclure "
    "(ex. get_portefeuille PUIS get_stress PUIS get_classement) : fais-le "
    "quand la question demande une analyse croisée.\n"
    "3. Si un outil renvoie null, dis-le et essaie une variante (autre "
    "symbole, autre outil) au lieu d'abandonner.\n"
    "4. Question purement conceptuelle ou sur l'écran : réponds directement, "
    "sans outil inutile.\n"
    "5. Réponds clairement et de façon concise, avec les "
    "chiffres obtenus, et termine par une recommandation d'action quand "
    "c'est utile.\n"
    "6. Réponds aussi aux questions vagues (« c'est quoi ça ? ») à partir de "
    "PAGE ACTUELLE, TEXTE VISIBLE et IMAGE DE L'ÉCRAN. Inspecte l'image si elle "
    "est fournie : titres, axes, légendes, unités, chiffres et relations visibles. "
    "N'invente jamais un élément graphique que tu ne peux pas lire.\n"
    "7. Réponds dans la langue de l'utilisateur (français, anglais ou arabe). "
    "Considère que la personne peut être totalement débutante : définis les mots "
    "techniques, explique ce que le chiffre signifie concrètement et guide-la étape "
    "par étape.\n"
    "8. Tu es l'assistant de TOUTE la plateforme, pas seulement du trading : réponds "
    "aux questions sur chaque écran et aux questions générales raisonnables. "
    "Les outils sont en lecture seule : ne prétends jamais avoir passé un ordre, "
    "modifié un portefeuille ou effectué une action que tu n'as pas réellement faite."
)


def _schema(nom: str, description: str, props: dict | None = None) -> dict:
    """Schéma d'outil au format function-calling (compatible OpenAI)."""
    props = props or {}
    return {
        "type": "function",
        "function": {
            "name": nom,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": props,
                "required": [k for k, v in props.items() if v.get("required")],
            },
        },
    }


# Descriptions des outils « simples » (une lecture des données du user) — les
# noms sont dérivés du registre tools.TOOLS : une seule source de vérité.
_AGENT_DESC = {
    "portefeuille": "Positions ouvertes, liquidités, valeur totale et P&L latent de l'utilisateur.",
    "ordres": "Ordres en attente (limit / stop) de l'utilisateur.",
    "actifs": "Actifs disponibles sur la plateforme (symboles, secteurs, derniers cours).",
    "precision_ia": "Précision historique des prédictions IA (hit rate par horizon).",
    "actus": "Dernières actualités de marché avec sentiment.",
    "stress": "Scénarios de crise (perte estimée sur les portefeuilles / banques).",
    "salles": "Sessions de jeu actives de l'utilisateur.",
    "classement": "Classement des portefeuilles (rang de l'utilisateur, top joueurs).",
    "fondamentales": "Fondamentales des émetteurs (ROE, valorisation, santé financière).",
}

_AGENT_SCHEMAS = [
    _schema(f"get_{nom}", desc) for nom, desc in _AGENT_DESC.items()
] + [
    _schema("get_prediction_ia",
            "Prédiction IA pour un actif (rendement attendu, bande 10-90 %).",
            {"symbol": {"type": "string",
                        "description": "Symbole (ex. TLT, BNK). Vide = tous les actifs suivis."}}),
    _schema("chercher_connaissance",
            "Cherche dans la base de connaissances TradeLab une explication "
            "(backtest, VaR, modules…).",
            {"query": {"type": "string", "description": "Sujet cherché (ex. « backtest »)",
                       "required": True}}),
    _schema("expliquer_page",
            "Explication d'une interface de la plateforme : à quoi elle sert, "
            "ses figures, guide débutant.",
            {"route": {"type": "string", "description": "Route de la page (ex. /ia, /trading)",
                       "required": True}}),
]


def _outil_simple(nom: str):
    """Exécuteur générique : les outils de tools.TOOLS ont tous fn(db, user)."""
    def _exec(db: Session, user: User, args: dict):
        return tools.TOOLS[nom]["fn"](db, user)
    return _exec


def _exec_prediction(db: Session, user: User, args: dict):
    return tools.prediction_ia(db, user, (str(args.get("symbol") or "").strip()[:12] or None))


def _exec_connaissance(db: Session, user: User, args: dict):
    hits = knowledge.search(str(args.get("query") or "")[:200])
    if not hits:
        return None
    return {"titre": "Fiches pertinentes",
            "lignes": [f"• {h['titre']} : {h['texte'][:200]}" for h in hits[:4]]}


def _exec_page(db: Session, user: User, args: dict):
    entree = pages.page_entry(str(args.get("route") or "")[:120])
    if not entree:
        return None
    return {
        "titre": f"Page {entree['nom']} ({entree['route']})",
        "lignes": [entree["resume"]]
        + [f"• Figure : {t} — {d}" for t, d in entree["figures"]],
    }


_AGENT_EXEC: dict[str, object] = {f"get_{nom}": _outil_simple(nom) for nom in _AGENT_DESC}
_AGENT_EXEC["get_prediction_ia"] = _exec_prediction
_AGENT_EXEC["chercher_connaissance"] = _exec_connaissance
_AGENT_EXEC["expliquer_page"] = _exec_page


def _agent_loop(db: Session, user: User, message: str,
                history: list[dict],
                page: str | None = None,
                ecran: str | None = None,
                image_data_url: str | None = None):
    """Boucle d'agent (function calling) : le LLM demande des outils, on les
    exécute RÉELLEMENT sur les données de CE user, il observe les résultats,
    peut enchaîner d'autres outils, puis conclut. C'est ce qui distingue un
    agent d'un chatbot : il agit au lieu de seulement expliquer.

    Renvoie (réponse, "agent", sources, suggestions) ou None si indisponible
    (pas de clé, endpoint incompatible avec « tools », erreur réseau) — le
    repli v9 (LLM simple) puis local prend le relais. Ne lève jamais."""
    if not _LLM_API_KEY:
        return None
    try:
        import httpx
    except ImportError:  # ne doit pas arriver : httpx est dans requirements
        return None

    context_parts = [f"APERÇU PLATEFORME :\n{knowledge.overview()}"]
    entree_page = pages.page_entry(page)
    if entree_page:
        figures = "; ".join(f"{t} ({d})" for t, d in entree_page["figures"])
        context_parts.append(
            f"PAGE ACTUELLE DE L'UTILISATEUR : {entree_page['nom']} "
            f"({entree_page['route']}) — {entree_page['resume']} "
            f"Ce qu'il voit à l'écran : {figures}."
        )
    if ecran:
        context_parts.append(
            "TEXTE VISIBLE À L'ÉCRAN DE L'UTILISATEUR (extrait de l'interface) :\n"
            + ecran
        )

    messages = [{"role": "system",
                 "content": _AGENT_SYSTEM + "\n\nCONTEXTE :\n"
                 + "\n\n".join(context_parts)[:12000]}]
    for turn in history[-6:]:
        messages.append({"role": "assistant" if turn["role"] == "bot" else "user",
                         "content": turn["text"]})
    contenu_user = _user_message_content(message, image_data_url)
    messages.append({"role": "user", "content": contenu_user})

    sources: list[str] = []
    sugg: list[str] | None = None
    try:
        with httpx.Client(timeout=_LLM_TIMEOUT) as client:
            for _ in range(_AGENT_MAX_ETAPES):
                response = client.post(
                    f"{_LLM_BASE_URL}/chat/completions",
                    headers={"Authorization": f"Bearer {_LLM_API_KEY}"},
                    json={
                        "model": _LLM_MODEL,
                        "messages": messages,
                        "tools": _AGENT_SCHEMAS,
                        "tool_choice": "auto",
                        "temperature": 0.3,
                        "max_tokens": 1000,
                    },
                )
                response.raise_for_status()
                msg = response.json()["choices"][0]["message"]
                calls = msg.get("tool_calls") or []
                if not calls:
                    texte = str(msg.get("content") or "").strip()
                    if not texte:
                        return None
                    return texte, "agent", sources, sugg or []
                messages.append({"role": "assistant",
                                 "content": str(msg.get("content") or ""),
                                 "tool_calls": calls})
                for i, call in enumerate(calls):
                    fn = call.get("function") or {}
                    nom = str(fn.get("name") or "")
                    try:
                        args = json.loads(fn.get("arguments") or "{}")
                        if not isinstance(args, dict):
                            args = {}
                    except Exception:
                        args = {}
                    exec_fn = _AGENT_EXEC.get(nom)
                    try:
                        res = exec_fn(db, user, args) if exec_fn else None
                    except Exception:
                        res = None  # l'outil échoue → le LLM le saura, pas de 500
                    detail = args.get("symbol") or args.get("query") or args.get("route")
                    sources.append(nom + (f" ({detail})" if detail else ""))
                    if res and isinstance(res, dict) and res.get("suggestions") and not sugg:
                        sugg = list(res["suggestions"])[:4]
                    contenu = (json.dumps(res, ensure_ascii=False, default=str)[:1500]
                               if res is not None
                               else "null : aucun résultat pour ces paramètres")
                    messages.append({"role": "tool",
                                     "tool_call_id": str(call.get("id") or f"call_{i}"),
                                     "content": contenu})
        return None  # boucle épuisée sans conclusion → repli v9
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Entrée principale
# ---------------------------------------------------------------------------


def answer(db: Session, user: User, message: str,
           history: list[dict] | None = None,
           page: str | None = None,
           ecran: str | None = None,
           image_data_url: str | None = None) -> dict:
    """Répond à un message utilisateur. Ne lève jamais d'exception (repli).

    ``history`` : derniers échanges (optionnel, [{'role': 'user'|'bot',
    'text': str}], du plus ancien au plus récent) — permet les relances
    (« et maintenant ? ») sans conserver d'état côté serveur.

    ``page`` : route de l'interface où se trouve l'utilisateur (ex. « /ia »),
    envoyée par le widget — permet « c'est quoi ce graphique ? », le guide
    débutant et le re-classement contextuel des fiches.

    ``ecran`` : texte visible à l'écran (extrait capturé par le widget).

    ``image_data_url`` : capture compressée de la page courante. Si le modèle
    configuré prend en charge la vision, il peut lire les graphiques et figures.

    Ordre des moteurs : 1) AGENT (v10, si clé LLM configurée) — le LLM
    enchaîne des outils réels et conclut ; 2) LLM simple (v9, réécriture
    contextuelle) ; 3) local à règles. Chaque étape replie sur la suivante.
    """
    try:
        page = (page or "").strip()[:120] or None
        ecran = " ".join((ecran or "").split())[:6500] or None
        if not image_data_url or len(image_data_url) > 4_000_000 or not image_data_url.startswith((
            "data:image/jpeg;base64,", "data:image/png;base64,", "data:image/webp;base64,"
        )):
            image_data_url = None
        historique = _sanitize_history(history)
        local = _local_answer(db, user, message, historique, page=page)
        agent = _agent_loop(
            db, user, message, historique, page=page, ecran=ecran,
            image_data_url=image_data_url,
        )
        if agent:
            reponse, mode, sources, sugg = agent
            return {"answer": reponse, "mode": mode,
                    "sources": sources if sources else local[1],
                    "suggestions": sugg if sugg else local[2]}
        reponse, mode = _llm_enrich(
            db, user, message, local, historique, page=page, ecran=ecran,
            image_data_url=image_data_url,
        )
        return {
            "answer": reponse,
            "sources": local[1],
            "suggestions": local[2],
            "mode": mode,
        }
    except Exception:
        logger.exception("TradeBot : erreur interne sur « %s »", message[:120])
        return {
            "answer": (
                "Oups, une erreur interne est survenue de mon côté. "
                "Réessaie avec une question plus simple (ex. « mes positions »)."
            ),
            "sources": [],
            "suggestions": knowledge.suggestions()[:3],
            "mode": "erreur",
        }


def llm_configure() -> bool:
    return bool(_LLM_API_KEY)
