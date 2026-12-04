"""Base de connaissances du chatbot : toute la plateforme, page par page.

Deux sources sont combinées :
1. ``TOPICS`` : fiches écrites en dur (modules, pages, routes, astuces) —
   elles décrivent chaque interface de TradeLab et répondent au « comment
   ça marche ? » ;
2. les documents du dépôt (``docs/*.md`` + ``CLAUDE.md``), chargés au
   démarrage quand ils existent — le bot suit donc la doc de l'équipe.

La recherche est insensible à la casse ET aux accents, par score de mots-clés.
Aucune dépendance externe : 100 % stdlib (fonne même sans LLM configuré).
"""

from __future__ import annotations

import difflib
import re
import unicodedata
from pathlib import Path

# ---------------------------------------------------------------------------
# Normalisation (casse + accents) : « Prédiction » et "prediction" se valent.
# ---------------------------------------------------------------------------


def _norm(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in nfkd if not unicodedata.combining(c))


# ---------------------------------------------------------------------------
# 1. Fiches de connaissance : un sujet = un module ou une interface.
#    « mots » sont les déclencheurs de recherche (pondérés plus fort).
# ---------------------------------------------------------------------------

TOPICS: list[dict] = [
    {
        "id": "apercu",
        "titre": "TradeLab en un coup d'œil",
        "mots": ["tradelab", "plateforme", "simulateur", "salle de marche", "modules",
                 "presentation", "qu'est-ce", "c'est quoi", "aide", "projets"],
        "texte": (
            "TradeLab est un simulateur de salle de marché universitaire : chacun gère un "
            "portefeuille virtuel de 100 000 sur de vrais cours. Les 7 modules :\n"
            "1. Trading et portefeuille virtuel (marchés, ordres, carnet d'ordres) ;\n"
            "2. Gestion du risque (stop-loss / take-profit) ;\n"
            "3. Analyse financière ;\n"
            "4. Formation ;\n"
            "5. IA : prédiction de cours, agent de trading, sentiment des actus ;\n"
            "6. Stress testing bancaire avec explicabilité (SHAP) ;\n"
            "7. Actuariat (VaR, modèles de taux).\n"
            "S'y ajoutent les salles de jeu (crises rejouées), le classement et "
            "l'administration. Pose ta question sur l'un d'eux !"
        ),
    },
    {
        "id": "aide",
        "titre": "Aide : que demander au chatbot ?",
        "mots": ["aide", "help", "capacites", "fonctionnalites", "usage", "demander",
                 "questions", "exemples", "tuto", "mode d'emploi", "se servir"],
        "texte": (
            "Je réponds à six familles de questions, en français ou en anglais, avec ou "
            "sans accents, même avec des fautes de frappe :\n"
            "1. Données live : « mes positions », « combien j'ai de liquidités », « le top "
            "du classement », « les actus », « les banques du stress test », « mes sessions » ;\n"
            "2. Explications : « comment marche le carnet d'ordres ? », « c'est quoi "
            "l'actuariat ? » ;\n"
            "3. Définitions : « c'est quoi le P/E ? », « que veut dire VaR ? », « définis "
            "stop-loss » ;\n"
            "4. Prédictions IA : « prédis-moi AAPL », puis relance « et pour TLT ? » ;\n"
            "5. Conseil guidé sur TES chiffres : « je fais quoi maintenant ? », « dois-je "
            "acheter ? » ;\n"
            "6. Dépannage : « ça marche pas », « erreur 401 », « backend injoignable ».\n"
            "Clique les suggestions sous chaque réponse pour enchaîner."
        ),
    },
    {
        "id": "navigation",
        "titre": "Naviguer dans l'interface",
        "mots": ["navigation", "menu", "sidebar", "pages", "ou se trouve", "comment aller",
                 "tableau de bord", "accueil", "interface", "mode sombre", "mode clair", "theme"],
        "routes": ["/accueil", "/marches", "/trading", "/portefeuille", "/analyse",
                   "/ia", "/stress-testing", "/actuariat", "/formation", "/salles-de-jeu",
                   "/classement", "/administration"],
        "texte": (
            "La barre latérale donne accès à toutes les pages : Tableau de bord (accueil), "
            "Marchés, Trading, Portefeuille, Analyse ; section Intelligence : IA & Prédictions, "
            "Stress Testing, Actuariat ; section Communauté : Formation, Salles de jeu, "
            "Classement, Administration (admins uniquement). Le bouton lune/soleil en haut à "
            "droite bascule le thème sombre/clair. En bas à droite, la pastille « Actus » ouvre "
            "le fil d'actualités et ce chat reste disponible sur toutes les pages."
        ),
    },
    {
        "id": "trading",
        "titre": "Trading : passer un ordre",
        "mots": ["trading", "ordre", "acheter", "vendre", "achat", "vente", "buy", "sell",
                 "marche", "cours", "symbole", "ticker", "quantite", "execution",
                 "carnet", "limite", "stop", "pending"],
        "routes": ["/marches", "/trading"],
        "texte": (
            "Page Trading : choisis un actif, une quantité, puis Achat ou Vente au dernier "
            "cours connu. Tu peux joindre un stop-loss et un take-profit à l'ordre. "
            "Le carnet d'ordres accepte aussi les ordres en attente : LIMIT (achète si le "
            "cours descend sous / vend si le cours monte au-dessus du déclencheur), STOP_LOSS "
            "et TAKE_PROFIT — un planificateur en tâche de fond (APScheduler) les exécute "
            "dès que la condition est remplie. Chaque exécution crée une transaction "
            "immuable visible dans l'historique."
        ),
    },
    {
        "id": "portefeuille",
        "titre": "Portefeuille : positions et liquidités",
        "mots": ["portefeuille", "positions", "liquide", "cash", "solde", "valeur",
                 "pnl", "profit", "perte", "transactions", "historique", "coupon",
                 "obligation", "dividende", "combien d'argent", "mon argent"],
        "routes": ["/portefeuille"],
        "texte": (
            "Page Portefeuille : ton liquidité (cash), tes positions ouvertes (quantité, "
            "prix moyen d'achat, valeur actuelle au dernier cours), la P&L latente et "
            "réalisée, l'historique complet des transactions. Les obligations versent un "
            "coupon automatiquement (au plus un par position et par jour). Demande-moi "
            "« combien j'ai de liquidités » ou « mes positions » pour un résumé instantané."
        ),
    },
    {
        "id": "fondamentale",
        "titre": "Analyse fondamentale (screener, ratios, verdict)",
        "mots": ["fondamentale", "fondamental", "ratios", "screener", "pe", "per",
                 "roe", "pb", "dividend yield", "valorisation", "bilan",
                 "sante financiere", "etats financiers", "comptes", "resultat net",
                 "chiffre d'affaires", "verdict", "secteur", "banques bvmt"],
        "routes": ["/analyse (panneau fondamental)", "/api/fundamentals"],
        "texte": (
            "L'analyse fondamentale (page Analyse, panneau dédié) travaille sur les états "
            "financiers SAISIS en base (table financial_statements, import CSV : exercices "
            "2024-2025 de 5 banques BVMT). Le screener liste toutes les sociétés avec leurs "
            "ratios : P/E (prix/bénéfice), P/B (prix/valeur comptable), ROE (rentabilité "
            "des capitaux propres), rendement du dividende, marge nette, dette/fonds "
            "propres. Pour chaque société : comparaison aux MÉDIANES de son secteur (ex. "
            "Banques) et un VERDICT de synthèse (sous/sur-évaluée, rentabilité…), plus "
            "l'historique multi-exercices (CA, résultat net, croissance). Demande-moi « les "
            "ratios » pour un résumé live du screener."
        ),
    },
    {
        "id": "ia_overview",
        "titre": "Module IA : ce qu'il sait faire",
        "mots": ["ia", "intelligence", "machine learning", "modeles", "sklearn",
                 "prediction", "agent", "sentiment", "backtest", "artificielle"],
        "routes": ["/ia"],
        "texte": (
            "Le module IA (page IA & Prédictions) réunit : Prédiction de cours (RandomForest "
            "sur features techniques), Analyse de sentiment (VADER FR/EN sur les actus), "
            "Agent de trading (décision BUY/SELL/HOLD + stratégie nommée) et Backtest "
            "walk-forward sans fuite de données. Plus trois vues de contrôle : Diagnostic du "
            "modèle (IC, calibration), Précision des prédictions passées (confrontation au "
            "cours réel) et Corrélation sentiment-prix. Les actus affichent aussi un résumé IA."
        ),
    },
    {
        "id": "ia_prediction",
        "titre": "Prédiction de cours par l'IA",
        "mots": ["prediction", "predire", "prevision", "prix projeté", "confiance",
                 "intervalle", "horizon", "j+1", "j+2", "j+3", "rendement prédit",
                 "randomforest", "features", "importance"],
        "routes": ["/ia (onglet Prédiction)"],
        "texte": (
            "La prédiction entraîne un RandomForest (200 arbres) sur l'historique de l'actif "
            "et prédit le rendement cumulé sur un horizon COURT TERME : J+1, J+2 ou J+3 "
            "maximum — au-delà, le bruit domine le signal. La page montre le prix projeté, "
            "un intervalle 10-90 %, une confiance (cohérence des arbres) et l'importance des "
            "features (RSI, SMA, rendements…). Le modèle exige au moins 120 jours "
            "d'historique et s'entraîne sur la cible « excédentaire » (rendement futur − "
            "drift récent) pour éviter le biais « toujours positif »."
        ),
    },
    {
        "id": "ia_agent",
        "titre": "Agent de trading : décision et stratégie",
        "mots": ["agent", "decision", "achat vente", "strategie", "momentum", "seuil",
                 "score composite", "signaux", "hold", "filtre tendance", "sma"],
        "routes": ["/ia (onglet Agent)"],
        "texte": (
            "L'agent combine trois signaux : prédiction IA (poids 0.5), technique "
            "(SMA20/50, RSI — poids 0.3) et sentiment des actus (poids 0.2). Le score "
            "composite va de −1 à +1 ; au-delà de +0.25 l'agent propose ACHETER, sous "
            "−0.25 VENDRE, sinon CONSERVER. Un filtre de tendance bloque les achats quand "
            "la SMA20 passe sous la SMA50 (tendance baissière confirmée). Chaque décision "
            "porte une stratégie NAMMÉE et son explication (ex. « Momentum confirmé »)."
        ),
    },
    {
        "id": "ia_backtest",
        "titre": "Backtest walk-forward de l'IA (sans triche)",
        "mots": ["backtest", "backtest walk", "walk-forward", "fuite", "hors echantillon", "ic",
                 "frais", "slippage", "drawdown", "buy and hold", "win rate", "capital",
                 "backtest de l'ia", "backtest agent"],
        "routes": ["/ia (onglet Backtest)"],
        "texte": (
            "Le backtest de l'IA rejoue la stratégie de l'agent jour par jour : au jour t, "
            "le modèle n'est entraîné que sur les échantillons dont la cible est déjà "
            "connue (s + horizon ≤ t) — aucune fuite du futur, c'est vérifié par un test "
            "dédié. Tu règles l'horizon (J+1..J+3), le capital par position, les frais "
            "(10 pb), le slippage (5 pb) et le réentraînement. Résultats : rendement "
            "stratégie vs buy & hold, drawdown max, IC (corrélation prédit/réel), win "
            "rate et courbe d'équité."
        ),
    },
    {
        "id": "backtest_strategies",
        "titre": "Backtest de stratégies techniques (duel)",
        "mots": ["sma cross", "rsi", "macd", "duel", "capital initial", "rejouer",
                 "strategie technique", "courbe de capital", "trades", "time in market",
                 "comparer deux strategies", "best", "meilleure strategie"],
        "routes": ["module Backtest (/api/backtest/run)"],
        "texte": (
            "Le module de backtest technique rejoue une stratégie sur un actif et une "
            "période (dates de début/fin, capital initial réglable) : 4 stratégies — "
            "hold (acheter et garder), sma_cross (croisement SMA20/50 réglable), rsi "
            "(survente/surachat 30/70) et macd (12/26/9). Résultats : capital final, "
            "rendement %, drawdown max, WIN RATE (% de trades gagnants), nombre de "
            "trades et temps passé au marché. Le front propose le « duel » : comparer "
            "plusieurs stratégies côte à côte sur le même actif pour choisir la "
            "meilleure. C'est un backtest de RÈGLES techniques, différent du backtest "
            "walk-forward du module IA (celui-ci teste le modèle de prédiction)."
        ),
    },
    {
        "id": "ia_sentiment",
        "titre": "Sentiment des actualités",
        "mots": ["sentiment", "vader", "positif", "negatif", "neutre", "actus",
                 "correlation", "prix", "analyse texte"],
        "routes": ["/ia (onglet Sentiment)"],
        "texte": (
            "L'analyse de sentiment (VADER, français et anglais) note chaque titre de "
            "−1 à +1, filtre les titres réellement pertinents (ticker ou nom d'entreprise "
            "cité) et agrège un score par actif. Tu peux analyser un texte libre dans la "
            "boîte prévue. La vue « Le sentiment capte-t-il le marché ? » calcule la "
            "corrélation sentiment-prix — elle demande au moins 3 jours de chevauchement "
            "entre actus datées et cours, elle se remplit donc au fil des sessions."
        ),
    },
    {
        "id": "ia_precision",
        "titre": "Précision des prédictions passées",
        "mots": ["precision", "fiable", "taux de reussite", "hit rate", "resolue",
                 "en attente", "echeance", "log"],
        "routes": ["/ia (section Précision)"],
        "texte": (
            "Chaque appel à la prédiction est logué (symbole, horizon, rendement prédit, "
            "cours du jour). Dès que le cours réel à J+horizon existe en base, la prédiction "
            "est « résolue » : rendement réel, direction correcte ou non. La page agrège : "
            "taux de réussite directionnel, erreur moyenne absolue et IC prédit/réel. Les "
            "statistiques se construisent avec le temps — lance l'app chaque jour et elles "
            "se rempliront toutes seules."
        ),
    },
    {
        "id": "ia_actus",
        "titre": "Fil d'actualités en direct",
        "mots": ["actus", "news", "fil", "pop-up", "resume", "digest", "flux", "rss"],
        "routes": ["/ia (onglet Actus) + pastille en bas à droite"],
        "texte": (
            "Le fil d'actualités s'affiche en pop-ups (avec le label IA : Positif/Négatif/"
            "Neutre et le score) et dans un panneau complet. En tête du panneau, le bloc "
            "« RÉSUMÉ IA » synthétise le fil : décompte positif/négatif/neutre, thème "
            "dominant, titres extrêmes — extraction 100 % locale, sans service externe."
        ),
    },
    {
        "id": "stress",
        "titre": "Stress testing bancaire (SHAP)",
        "mots": ["stress", "banque", "banques", "scenario", "choc", "shap", "vulnerabilite",
                 "ratio", "solvabilite", "lstm", "crise", "comparaison"],
        "routes": ["/stress-testing"],
        "texte": (
            "Le stress testing rejoue des chocs (crise immobilière, resserrement…) sur des "
            "banques synthétiques du jeu de données : prévision du ratio de solvabilité "
            "(modèles de séries temporelles type LSTM), classificateur de vulnérabilité "
            "expliqué par SHAP, comparaisons côte à côte de deux banques ou deux scénarios. "
            "Chaque page est organisée en onglets."
        ),
    },
    {
        "id": "actuariat",
        "titre": "Actuariat : VaR et modèles de taux",
        "mots": ["actuariat", "var", "value at risk", "vasicek", "cir", "hull-white",
                 "taux", "monte carlo", "obligataire", "dashboard"],
        "routes": ["/actuariat"],
        "texte": (
            "Le module actuariat calcule la Value-at-Risk par 3 méthodes (historique, "
            "paramétrique, Monte-Carlo) sur ton portefeuille, et simule des modèles de taux "
            "d'intérêt : Vasicek, CIR et Hull-White. Le tableau de bord récapitule tout avec "
            "des niveaux de confiance réglables (ex. 99 %)."
        ),
    },
    {
        "id": "formation",
        "titre": "Formation",
        "mots": ["formation", "cours", "quiz", "apprendre", "tutoriel", "niveau", "xp"],
        "routes": ["/formation"],
        "texte": (
            "La page Formation propose des modules pédagogiques (marchés, ordres, risque, "
            "IA…) avec quiz de validation. Ta progression alimente ton niveau affiché dans "
            "la coque de l'application."
        ),
    },
    {
        "id": "salles",
        "titre": "Salles de jeu (crises rejouées)",
        "mots": ["salles", "salle", "jeu", "crise", "session", "event", "type 1", "type 2",
                 "type 3", "conseil", "finaliser", "fermer"],
        "routes": ["/salles-de-jeu"],
        "texte": (
            "Les salles de jeu rejouent des situations réelles avec ton propre portefeuille "
            "de session : Type 1 = vraie crise BVMT tirée au hasard, Type 2 = salles de "
            "stratégie avec règles (violations comptabilisées) et conseil d'achat/vente "
            "personnalisé, Type 3 = choc initial puis suite de la courbe calculée par l'IA. "
            "Tu peux fermer une session en cours sans la finaliser (bouton dédié) ; le "
            "conseil de stratégie s'adapte à ta position."
        ),
    },
    {
        "id": "classement",
        "titre": "Classement",
        "mots": ["classement", "leaderboard", "top", "meilleur", "rang", "score"],
        "routes": ["/classement"],
        "texte": (
            "Le classement compare les portefeuilles des joueurs (valeur totale = "
            "liquidités + positions au dernier cours) et les scores des salles de jeu. "
            "Demande-moi « le top du classement » pour un aperçu live."
        ),
    },
    {
        "id": "admin",
        "titre": "Administration",
        "mots": ["admin", "administration", "utilisateurs", "roles", "audit", "backoffice"],
        "routes": ["/administration"],
        "texte": (
            "Réservée au rôle ADMIN : gestion des utilisateurs (création, rôles), suivi et "
            "journal d'audit des actions sensibles. La page n'apparaît pas dans la barre "
            "latérale d'un compte standard."
        ),
    },
    {
        "id": "auth",
        "titre": "Compte : inscription et connexion",
        "mots": ["inscription", "connexion", "login", "mot de passe", "compte", "jwt",
                 "jeton", "token", "se connecter", "s'inscrire", "oublie"],
        "routes": ["/login", "/register"],
        "texte": (
            "L'accès est protégé par JWT : inscription avec email + pseudo + mot de passe "
            "(haché Argon2), puis connexion qui délivre un jeton court. Une procédure de "
            "réinitialisation par email existe (SMTP configuré via variables "
            "d'environnement), protégée par un RATE LIMITING (anti-abus sur « mot de "
            "passe oublié »). « Backend injoignable » signifie que l'API ne répond pas : "
            "vérifie que le service backend est lancé."
        ),
    },
    {
        "id": "securite",
        "titre": "Sécurité de la plateforme",
        "mots": ["securite", "rate limit", "limitation", "cors", "en-tetes",
                 "headers", "argon2", "hachage", "protection", "abus"],
        "texte": (
            "Côté sécurité, la plateforme applique : mots de passe hachés Argon2, JWT "
            "signé, CORS restreint (origines autorisées via CORS_ORIGINS), en-têtes de "
            "sécurité sur toutes les réponses (X-Frame-Options, nosniff, HSTS…), et "
            "limitation de débit (rate limiting) sur les points sensibles comme la "
            "réinitialisation de mot de passe. Les secrets ne passent que par des "
            "variables d'environnement, jamais dans le code."
        ),
    },
    {
        "id": "architecture",
        "titre": "Architecture et déploiement (Docker)",
        "mots": ["docker", "compose", "conteneur", "architecture", "stack", "postgres",
                 "redis", "deploiement", "port", "backend", "frontend", "chatbot", "microservice"],
        "texte": (
            "Stack : FastAPI + SQLAlchemy + Alembic (PostgreSQL 16) côté back, React + Vite "
            "côté front, Redis pour le cache/temps réel, Docker Compose pour tout "
            "orchestrer. Le compose lance : db (5432), redis (6379), backend (8000), "
            "frontend (3000) et le chatbot dans son propre conteneur (8001) — un "
            "microservice indépendant qui partage la base en lecture seule et vérifie les "
            "mêmes jetons JWT. Les secrets passent uniquement par des variables "
            "d'environnement (.env non commité)."
        ),
    },
    {
        "id": "depannage",
        "titre": "Dépannage courant",
        "mots": ["erreur", "probleme", "marche pas", "bug", "injoignable", "401", "403",
                 "404", "422", "500", "depannage", "aide moi"],
        "texte": (
            "Cas fréquents : « Backend injoignable » → le service API est éteint ou le port "
            "change ; 401 → jeton expiré, reconnecte-toi ; 403 → action réservée aux "
            "admins ; 422 → paramètre invalide (ex. symbole inconnu ou horizon hors J+1..J+3) ; "
            "« Historique insuffisant » → l'IA exige 120 jours de cours pour cet actif ; "
            "précision/corrélation vides → elles se remplissent au fil des jours de "
            "connexion. Sinon, décris-moi l'erreur affichée et je t'oriente."
        ),
    },
]

TOPICS_BY_ID = {t["id"]: t for t in TOPICS}

# ---------------------------------------------------------------------------
# 1 bis. Glossaire : définitions pédagogiques du vocabulaire financier et
#        technique. « alias » sont les formulations normalisées équivalentes.
# ---------------------------------------------------------------------------
GLOSSAIRE: list[dict] = [
    {"terme": "P/E", "alias": ["pe", "price earnings", "price to earnings"],
     "definition": "Le P/E (price-to-earnings) rapporte le cours au bénéfice par action : "
                   "combien tu paies pour 1 unité de profit annuel. Bas = action bon marché "
                   "ou croissance faible ; élevé = forte croissance attendue… ou "
                   "surévaluation. Sur TradeLab, compare-le à la médiane du secteur (screener).",
     "voir": "Analyse fondamentale (screener, ratios, verdict)"},
    {"terme": "P/B", "alias": ["pb", "price to book", "price book"],
     "definition": "Le P/B rapporte le cours à la valeur comptable par action : sous 1, la "
                   "bourse valorise la société moins que son bilan. Attention : « pb » "
                   "désigne aussi les points de base (1 pb = 0,01 %) pour les frais de backtest.",
     "voir": "Analyse fondamentale (screener, ratios, verdict)"},
    {"terme": "ROE", "alias": ["roe", "return on equity"],
     "definition": "Le ROE mesure la rentabilité des capitaux propres : résultat net ÷ fonds "
                   "propres. Au-dessus de ~10 % durablement, c'est généralement une entreprise "
                   "efficiente ; compare-le toujours au secteur.",
     "voir": "Analyse fondamentale (screener, ratios, verdict)"},
    {"terme": "Rendement du dividende", "alias": ["dividend yield", "dividende",
                                                  "rendement dividende"],
     "definition": "Dividende annuel divisé par le cours, en %. Un rendement très élevé peut "
                   "signaler un cours en chute — vérifie la régularité du versement.",
     "voir": "Analyse fondamentale (screener, ratios, verdict)"},
    {"terme": "PRM", "alias": ["prix moyen de revient", "prix moyen d'achat",
                               "prix moyen d achat"],
     "definition": "Le PRM (prix moyen de revient) est le prix d'achat moyen pondéré de ta "
                   "position : ton P&L latent se calcule par rapport à lui.",
     "voir": "Portefeuille : positions et liquidités"},
    {"terme": "Stop-loss", "alias": ["stop loss", "stop"],
     "definition": "Ordre de vente automatique déclenché quand le cours descend sous un seuil : "
                   "il plafonne ta perte. Sur TradeLab, tu le colles à l'ordre ou tu crées un "
                   "ordres en attente STOP_LOSS — l'exécuteur le déclenche dès la condition.",
     "voir": "Trading : passer un ordre"},
    {"terme": "Take-profit", "alias": ["take profit"],
     "definition": "Ordre de vente automatique au-dessus d'un seuil : il verrouille le gain "
                   "quand le cours monte assez. Complément naturel du stop-loss.",
     "voir": "Trading : passer un ordre"},
    {"terme": "Ordre LIMIT", "alias": ["limit", "ordre limite", "ordre en attente"],
     "definition": "Ordre en attente qui ne s'exécute que si le cours atteint ton déclencheur "
                   "(achat sous un prix, vente au-dessus). L'exécuteur (APScheduler) vérifie "
                   "en continu.",
     "voir": "Trading : passer un ordre"},
    {"terme": "VaR", "alias": ["var", "value at risk"],
     "definition": "La Value-at-Risk est la perte maximale estimée sur un horizon et un niveau "
                   "de confiance (ex. « 99 % ») : 3 méthodes sur TradeLab — historique, "
                   "paramétrique, Monte-Carlo.",
     "voir": "Actuariat : VaR et modèles de taux"},
    {"terme": "Monte-Carlo", "alias": ["monte carlo"],
     "definition": "Méthode qui simule des milliers de trajectoires aléatoires de cours pour "
                   "estimer une distribution de résultats (VaR, prix projeté…).",
     "voir": "Actuariat : VaR et modèles de taux"},
    {"terme": "Vasicek", "alias": [],
     "definition": "Modèle de taux d'intérêt qui ramène le taux vers une moyenne longue : "
                   "simple et enseigné partout, mais peut donner des taux négatifs.",
     "voir": "Actuariat : VaR et modèles de taux"},
    {"terme": "CIR", "alias": ["cir"],
     "definition": "Modèle de Cox-Ingersoll-Ross : comme Vasicek mais avec une volatilité "
                   "proportionnelle à la racine du taux, ce qui garantit des taux positifs.",
     "voir": "Actuariat : VaR et modèles de taux"},
    {"terme": "Hull-White", "alias": ["hull white"],
     "definition": "Extension de Vasicek calibrée sur la courbe des taux observée : plus "
                   "réaliste pour prixer des obligations.",
     "voir": "Actuariat : VaR et modèles de taux"},
    {"terme": "Drawdown", "alias": ["drawdown"],
     "definition": "La baisse maximale depuis un sommet de la courbe de capital : mesure la "
                   "pire traversée d'un désert avant de revenir au plus haut.",
     "voir": "Backtest walk-forward de l'IA (sans triche)"},
    {"terme": "IC", "alias": ["intervalle de confiance", "information coefficient"],
     "definition": "Sur TradeLab, l'IC (Information Coefficient) mesure la corrélation entre "
                   "prédictions et cours réels : ~0 = modèle sans valeur, proche de 1 = bon. "
                   "Ne pas confondre avec l'intervalle de confiance 10-90 % du prix projeté.",
     "voir": "Précision des prédictions passées"},
    {"terme": "Win rate", "alias": ["win rate", "taux de reussite"],
     "definition": "Pourcentage de trades gagnants. Un win rate de 45 % peut être très "
                   "rentable si les gains dépassent les pertes — juge-le avec le gain moyen.",
     "voir": "Backtest de stratégies techniques (duel)"},
    {"terme": "Slippage", "alias": ["slippage"],
     "definition": "Écart entre le prix décidé et le prix réellement exécuté (par défaut "
                   "5 pb sur TradeLab) : il coûte toujours un peu, surtout sur les ordres rapides.",
     "voir": "Backtest walk-forward de l'IA (sans triche)"},
    {"terme": "Point de base", "alias": ["point de base", "points de base", "bps"],
     "definition": "1 point de base (pb) = 0,01 %. Les frais du backtest IA sont de 10 pb par "
                   "transaction et le slippage de 5 pb.",
     "voir": "Backtest walk-forward de l'IA (sans triche)"},
    {"terme": "RandomForest", "alias": ["random forest"],
     "definition": "Ensemble d'arbres de décision dont le vote moyen donne la prédiction : "
                   "robuste, peu de sur-ajustement. La prédiction TradeLab en utilise 200.",
     "voir": "Prédiction de cours par l'IA"},
    {"terme": "RSI", "alias": ["rsi"],
     "definition": "Relative Strength Index (0-100) : sous 30 = survente (rebond possible), "
                   "au-dessus de 70 = surachat. Utilisé par l'agent IA et la stratégie rsi du backtest.",
     "voir": "Agent de trading : décision et stratégie"},
    {"terme": "SMA", "alias": ["sma", "moyenne mobile"],
     "definition": "Simple Moving Average : moyenne des cours sur N jours. Le croisement "
                   "SMA20/SMA50 est un signal de tendance classique (l'agent l'utilise en filtre).",
     "voir": "Agent de trading : décision et stratégie"},
    {"terme": "MACD", "alias": ["macd"],
     "definition": "Indicateur de momentum basé sur l'écart de deux moyennes exponentielles "
                   "(12/26/9) : croisements de signaux et divergences.",
     "voir": "Backtest de stratégies techniques (duel)"},
    {"terme": "VADER", "alias": ["vader"],
     "definition": "Analyseur de sentiment par lexique (français et anglais sur TradeLab) : "
                   "note chaque titre de −1 à +1 sans entraînement.",
     "voir": "Sentiment des actualités"},
    {"terme": "SHAP", "alias": ["shap"],
     "definition": "Technique d'explicabilité : décompose chaque prédiction en contribution de "
                   "chaque variable — on voit POURQUOI le modèle classe une banque vulnérable.",
     "voir": "Stress testing bancaire (SHAP)"},
    {"terme": "LSTM", "alias": ["lstm"],
     "definition": "Réseau de neurones spécialisé dans les séries temporelles : retient les "
                   "dynamiques longues. Sert à prévoir le ratio de solvabilité en stress testing.",
     "voir": "Stress testing bancaire (SHAP)"},
    {"terme": "JWT", "alias": ["jwt", "jeton", "token"],
     "definition": "Jeton signé d'authentification : la connexion te délivre un JWT court, "
                   "valable un temps limité — s'il expire (401), reconnecte-toi.",
     "voir": "Compte : inscription et connexion"},
    {"terme": "Argon2", "alias": ["argon2"],
     "definition": "Fonction de hachage de mots de passe moderne, volontairement lente pour "
                   "rendre les attaques par force brute coûteuses.",
     "voir": "Sécurité de la plateforme"},
    {"terme": "Rate limiting", "alias": ["rate limiting", "rate limit",
                                         "limitation de debit"],
     "definition": "Limitation du nombre d'appels acceptés (anti-abus), par exemple sur la "
                   "réinitialisation de mot de passe : trop de tentatives → temporisation.",
     "voir": "Sécurité de la plateforme"},
    {"terme": "BVMT", "alias": ["bvmt"],
     "definition": "Bourse des Valeurs Mobilières de Tunis : le jeu de données couvre 5 banques "
                   "cotées (exercices 2024-2025) pour l'analyse fondamentale.",
     "voir": "Analyse fondamentale (screener, ratios, verdict)"},
    {"terme": "Buy & hold", "alias": ["buy and hold", "buy hold"],
     "definition": "Stratégie de référence : acheter et garder. Les backtests comparent la "
                   "stratégie testée à ce repère pour prouver qu'elle apporte vraiment quelque chose.",
     "voir": "Backtest walk-forward de l'IA (sans triche)"},
    {"terme": "Coupon", "alias": ["coupon"],
     "definition": "Revenu périodique versé par une obligation : sur TradeLab, les coupons sont "
                   "crédités automatiquement (au plus un par position et par jour).",
     "voir": "Portefeuille : positions et liquidités"},
    {"terme": "Horizon", "alias": ["horizon", "j+1", "j+2", "j+3"],
     "definition": "Nombre de jours que la prédiction anticipe : J+1, J+2 ou J+3 maximum — "
                   "au-delà, le bruit domine le signal.",
     "voir": "Prédiction de cours par l'IA"},
]

_DEMANDE_DEFINITION = (
    "c'est quoi", "cest quoi", "qu'est ce que", "quest ce que", "que veut dire",
    "que signifie", "definition de", "definition", "definis", "definir",
    "define", "what is", "what are", "explain",
)


def glossaire(query: str) -> dict | None:
    """Définition d'un terme si la question le demande (« c'est quoi le P/E ? »,
    « définis VaR », « what is ROE ») ou si le message EST le terme (« VaR »).
    Renvoie None sinon : la recherche par fiches prend le relais.
    Les termes composés (« price to earnings ») se cherchent en sous-chaîne ;
    les termes courts (« pe », « var ») exigent une frontière de mot ET une
    demande explicite ou un message très court, pour ne pas tout déclencher."""
    norm = _norm(query)
    demande = any(m in norm for m in _DEMANDE_DEFINITION)
    court = len(norm.split()) <= 3
    for entree in GLOSSAIRE:
        cibles = [_norm(entree["terme"])] + [_norm(a) for a in entree.get("alias", [])]
        for cible in cibles:
            if " " in cible:
                if cible in norm:
                    return entree
            elif demande or court:
                if re.search(rf"\b{re.escape(cible)}\b", norm):
                    return entree
    return None


# ---------------------------------------------------------------------------
# 2. Documents du dépôt (docs/*.md + CLAUDE.md) découpés par section « ## ».
# ---------------------------------------------------------------------------

_REPO_CANDIDATES = [
    Path(__file__).resolve().parents[3],  # exécution depuis le dépôt cloné
    Path(__file__).resolve().parents[2],  # conteneur (docs copiés à côté de app/)
]
_DOC_FILES: list[tuple[str, str, str]] = []  # (source, titre, texte)


def _load_docs() -> None:
    """Charge une seule fois les .md disponibles (tolérant à leur absence)."""
    if _DOC_FILES:
        return
    for repo in _REPO_CANDIDATES:
        paths = sorted((repo / "docs").glob("*.md")) if (repo / "docs").is_dir() else []
        if (repo / "CLAUDE.md").is_file():
            paths.append(repo / "CLAUDE.md")
        if not paths:
            continue
        for path in paths:
            try:
                raw = path.read_text(encoding="utf-8")
            except OSError:
                continue
            source = path.name
            sections = raw.split("\n## ")
            for i, section in enumerate(sections):
                lines = [l for l in section.strip().splitlines() if l.strip()]
                if len(lines) < 2:
                    continue
                title = lines[0].lstrip("# ").strip()
                body = "\n".join(lines[1:]).strip()
                if body:
                    _DOC_FILES.append((source, f"{title} ({source})", body[:1500]))
        if _DOC_FILES:
            return


_load_docs()


def _wordset(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text))


def _sing(tok: str) -> str:
    """Racinage naïf des pluriels : « ordres » → « ordre ». Appliqué des deux
    côtés (requête ET fiches), donc cohérent ; « passe » et « passer » restent
    bien distincts."""
    return tok[:-1] if len(tok) >= 4 and tok.endswith("s") else tok


# Jeux de mots pré-calculés (recherche rapide, sans sous-chaînes maladroites),
# racinés pour que pluriels et singuliers se rejoignent.
_TOPIC_SCORABLE = [
    (
        {_sing(w) for w in _wordset(_norm(t["titre"]))},
        {_sing(w) for w in _wordset(" ".join(_norm(m) for m in t["mots"]))},
        {_sing(w) for w in _wordset(_norm(t["texte"]))},
    )
    for t in TOPICS
]
_DOC_SCORABLE = [
    (
        source, title, body,
        {_sing(w) for w in _wordset(_norm(title))},
        {_sing(w) for w in _wordset(_norm(body))},
    )
    for source, title, body in _DOC_FILES
]
# Vocabulaire de référence (titres + mots-clés) pour corriger les fautes de frappe.
_VOCABULAIRE = {
    _sing(w)
    for t in TOPICS
    for w in _wordset(_norm(t["titre"]))
    | {w2 for m in t["mots"] for w2 in _wordset(_norm(m))}
    if len(w) >= 5
}

# ---------------------------------------------------------------------------
# 3. Recherche : mots entiers/racines, alias anglais, fautes corrigées.
# ---------------------------------------------------------------------------

_STOPWORDS = {
    # Français
    "les", "une", "des", "est", "que", "pour", "avec", "dans", "sur",
    "comment", "quoi", "quel", "quelle", "quels", "quelles", "c'est", "mais",
    "tout", "fait", "peux", "veux", "sais", "dis", "moi", "ton", "mon", "ma",
    "mes", "tes", "son", "ses", "leur", "leurs", "cela", "ça", "cest",
    "rien", "suis", "chose", "truc",
    # Anglais (questions courantes : what is, how does, show me…)
    "this", "the", "and", "what", "how", "for", "with", "can", "you", "does",
    "did", "are", "was", "tell", "show", "give", "about", "there", "from",
    "that", "thing",
}

# Alias anglais → français (normalisés) : « what is the backtest » ou
# « how does the prediction work » trouvent la bonne fiche française.
_ALIASES = {
    "ai": "ia", "order": "ordre", "orders": "ordres", "buy": "achat",
    "sell": "vente", "stock": "actif", "stocks": "actifs", "asset": "actif",
    "assets": "actifs", "price": "cours", "prices": "cours",
    "portfolio": "portefeuille", "cash": "liquidites", "money": "liquidites",
    "balance": "liquidites", "forecast": "prediction", "model": "modele",
    "models": "modele", "risk": "risque", "game": "jeu", "games": "jeux",
    "room": "salle", "rooms": "salles", "pending": "attente", "loss": "perte",
    "explain": "explique", "accuracy": "precision", "bank": "bancaire",
    "rate": "taux", "rates": "taux", "insurance": "assurance",
    "premium": "prime", "student": "etudiant", "students": "etudiant",
    "leaderboard": "classement", "admin": "administration",
    "security": "securite", "login": "connexion", "password": "mot",
    # Français courant → vocabulaire des fiches
    "help": "aide", "argent": "liquidites", "fric": "liquidites",
    "benefice": "profit", "benefices": "profit", "gains": "profit",
    "gain": "profit", "earnings": "resultat", "revenue": "chiffre",
    "robot": "chatbot", "bot": "chatbot",
    "graphique": "courbe", "graphe": "courbe", "chart": "courbe", "charts": "courbe",
}


def _tokens(query: str) -> list[str]:
    out = []
    # Apostrophes ET tirets : « stop-loss », « hull-white » se cherchent mot à mot.
    for raw in _norm(query).replace("'", " ").replace("-", " ").split():
        tok = _ALIASES.get(raw, raw)
        if tok in _STOPWORDS:
            continue
        if len(tok) >= 3 or tok == "ia":
            out.append(_sing(tok))
    return out


def _corrige(toks: list[str]) -> list[str]:
    """Corrige les fautes de frappe contre le vocabulaire des fiches
    (« acturiat » → « actuariat »). Tolérant : rien si rien ne ressemble."""
    if not _VOCABULAIRE:
        return toks
    out = []
    for t in toks:
        if len(t) >= 5 and t not in _VOCABULAIRE:
            proches = difflib.get_close_matches(t, _VOCABULAIRE, n=1, cutoff=0.8)
            if proches:
                t = proches[0]
        out.append(t)
    return out


def _score(words: set[str], toks: list[str]) -> int:
    """Nombre de tokens présents dans le jeu de mots du texte — correspondance
    EXACTE après racinage naïf des pluriels (ordres ↔ ordre, actus ↔ actu).
    Ni sous-chaînes ni préfixes : « appl » ne matche pas « application »,
    « passer » ne matche pas « passe » (mot de passe)."""
    return sum(1 for t in toks if t in words)


def search(query: str, k: int = 3,
           boost_fiches: list[str] | None = None) -> list[dict]:
    """Renvoie les k meilleurs extraits : [{"id", "titre", "texte", "source"}].

    ``boost_fiches`` : ids de fiches à re-prioriser — c'est le CONTEXTE DE
    PAGE : une question vague posée sur /actuariat doit parler d'actuariat,
    pas de trading. Le boost ne s'applique qu'aux fiches déjà pertinentes
    (score >= 2) : il re-classe, il ne fait jamais surgir une fiche sans lien."""
    toks = _corrige(_tokens(query))
    if not toks:
        return []
    scored, apercu = _score_tout(toks, boost_fiches)
    hits = [hit for _, hit in scored[:k]]
    # La fiche « aperçu » liste TOUS les modules : elle matche presque chaque
    # question et évinçait des fiches précises. On ne l'ajoute que si elle
    # apporte vraiment quelque chose : peu de fiches spécifiques trouvées,
    # ou question directement posée sur la plateforme (score dominant).
    if apercu:
        meilleure = scored[0][0] if scored else 0
        if len(hits) < 2 or apercu[0] >= 2 * max(meilleure, 1):
            hits.append(apercu[1])
    return hits


def _score_tout(toks: list[str],
                boost_fiches: list[str] | None = None) -> tuple[list[tuple[int, dict]], tuple[int, dict] | None]:
    """Score tous les candidats : [(score, hit)] trié (aperçu mis à part pour
    sa dépromotion contrôlée). ``boost_fiches`` : +4 aux fiches pertinentes
    de la page actuelle (re-classement contextuel)."""
    boost = set(boost_fiches or [])
    scored: list[tuple[int, dict]] = []
    apercu: tuple[int, dict] | None = None
    for topic, (tw, kw_w, bw) in zip(TOPICS, _TOPIC_SCORABLE):
        s = 4 * _score(tw, toks) + 3 * _score(kw_w, toks) + _score(bw, toks)
        if s < 2:
            continue
        if topic["id"] in boost:
            s += 4
        hit = {"id": topic["id"], "titre": topic["titre"], "texte": topic["texte"],
               "source": f"fiche « {topic['titre']} »"}
        if topic["id"] == "apercu":
            apercu = (s, hit)
        else:
            scored.append((s, hit))
    for source, title, body, tw, bw in _DOC_SCORABLE:
        s = 3 * _score(tw, toks) + _score(bw, toks)
        if s >= 2:
            scored.append((s, {"id": None, "titre": title, "texte": body,
                               "source": source}))
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return scored, apercu


def scores_top(query: str, n: int = 2,
               boost_fiches: list[str] | None = None) -> list[int]:
    """Scores des n meilleurs candidats (hors aperçu) — le moteur s'en sert
    pour proposer une clarification quand deux sujets se disputent la main.
    Même boost que ``search`` pour que la clarification juge les mêmes
    classements que la réponse."""
    toks = _corrige(_tokens(query))
    if not toks:
        return []
    scored, _ = _score_tout(toks, boost_fiches)
    return [s for s, _ in scored[:n]]


def tokens(query: str) -> list[str]:
    """Tokens normalisés d'une requête (accès public : le moteur extrait les
    phrases les plus pertinentes d'une fiche à partir de ces tokens)."""
    return _tokens(query)


def sujets_proches(query: str, n: int = 3) -> list[str]:
    """Titres des fiches les plus proches d'une requête mal formulée
    (pour le repli « Tu pensais peut-être à… »)."""
    toks = _tokens(query)
    if not toks:
        return []
    scores: list[tuple[float, str]] = []
    for topic in TOPICS:
        if topic["id"] == "apercu":
            continue
        ref = _wordset(_norm(topic["titre"] + " " + " ".join(topic["mots"][:4])))
        meilleur = max(
            (
                difflib.SequenceMatcher(None, tok, w).ratio()
                for tok in toks
                for w in ref
                if len(w) >= 5
            ),
            default=0.0,
        )
        scores.append((meilleur, topic["titre"]))
    scores.sort(key=lambda p: (-p[0], p[1]))
    return [titre for s, titre in scores[:n] if s >= 0.55]


def overview() -> str:
    """Résumé de la plateforme (injecté aussi dans le prompt LLM)."""
    return TOPICS_BY_ID["apercu"]["texte"]


def suggestions() -> list[str]:
    return [
        "Comment passer un ordre ?",
        "Combien j'ai de liquidités ?",
        "Je fais quoi maintenant ?",
        "Explique-moi la prédiction IA",
        "C'est quoi le backtest walk-forward ?",
        "Que peux-tu me demander ?",
    ]


def stats() -> dict:
    return {
        "n_topics": len(TOPICS),
        "n_docs_sections": len(_DOC_FILES),
        "docs_sources": sorted({s for s, _, _ in _DOC_FILES}),
    }
