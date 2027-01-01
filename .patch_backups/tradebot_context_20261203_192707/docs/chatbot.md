# Chatbot plateforme (TradeBot)

Assistant conversationnel qui connaît **toute** la plateforme : chaque module,
chaque interface, et les données réelles de l'utilisateur connecté. Il vit
dans **son propre conteneur Docker** (microservice `chatbot`, port 8001).

## Capacités (v2)

1. **Connaissance globale** — une base de ~24 fiches écrites (trading,
   portefeuille, analyse fondamentale et ses ratios, IA et ses 7 vues,
   backtest de stratégies techniques, stress testing, actuariat, salles de
   jeu, formation, classement, administration, auth + sécurité, architecture
   Docker, dépannage) + **indexation automatique des documents du dépôt**
   (`docs/*.md`, `CLAUDE.md`) au démarrage. La recherche est insensible à la
   casse et aux accents.
2. **Données live (lecture seule)** — portefeuille (cash, positions, valeur
   totale), carnet d'ordres, catalogue d'actifs, top du classement, sessions
   de jeu actives, précision de l'IA, actus récentes avec sentiment, banques
   du stress testing, **screener fondamental** (P/E, P/B, ROE par société),
   et **prédiction IA à la demande** (« prédis-moi AAPL », horizon J+1..J+3).
3. **Mémoire de conversation (v2)** — le widget renvoie les derniers échanges
   (bornés à 8 tours, 500 caractères par tour) : le bot reprend le dernier
   actif discuté (« prédis-moi AAPL » puis « et maintenant ? ») et complète
   les questions vagues (« plus de détails ? »). Le serveur reste sans état.
4. **LLM optionnel** — si `CHATBOT_LLM_API_KEY` est défini, les réponses sont
   enrichies par un modèle OpenAI-compatible, **ancré** sur la base de
   connaissances et les données live, avec l'historique de conversation
   (jamais de chiffre inventé, timeout 25 s, repli silencieux sur la réponse
   locale). Sans clé : 100 % local, aucune dépendance réseau.

## API (authentification JWT identique au reste)

| Route | Description |
|---|---|
| `POST /api/chatbot/message` | `{message, history?}` → `{answer, sources, suggestions, mode}` |
| `GET /api/chatbot/status` | LLM configuré ? nb de fiches/docs/outils, modules couverts |
| `GET /api/chatbot/suggestions` | questions d'exemple |

`history` : liste de `{role: "user"|"bot", text}` (max 8, 500 caractères par
tour), du plus ancien au plus récent — le widget envoie les 6 derniers échanges.

## Architecture

```
backend/app/chatbot/
  knowledge.py  # fiches + indexation docs/ + recherche par mots-clés
  tools.py      # outils live en lecture seule (SQLAlchemy)
  engine.py     # pipeline : intention → outil / doc / repli, + LLM optionnel
  api.py        # routes /api/chatbot (montées aussi dans app.main)
  service.py    # app FastAPI autonome pour le conteneur dédié
backend/Dockerfile.chatbot  # image : app + docs embarqués
frontend/src/components/ChatWidget.jsx  # bulle + panneau (toutes les pages)
```

- **Backend principal** (`backend`, port 8000) : monte le routeur → le widget
  appelle `/api/chatbot` en same-origin, comme les autres modules.
- **Conteneur `chatbot`** (port 8001) : `uvicorn app.chatbot.service:app`,
  même JWT (`JWT_SECRET`), base partagée en lecture seule, docs embarqués
  dans l'image. Scalable et isolé sans toucher au backend.

## Variables d'environnement

| Variable | Rôle |
|---|---|
| `CHATBOT_LLM_API_KEY` | active le mode LLM (vide = 100 % local) |
| `CHATBOT_LLM_BASE_URL` | endpoint OpenAI-compatible (défaut : api.openai.com/v1) |
| `CHATBOT_LLM_MODEL` | modèle (défaut : `gpt-4o-mini`) |
| `CHATBOT_CORS_ORIGINS` | origines autorisées pour le service autonome |

## Choix de conception

- **Réponse garantie** : `POST /message` ne lève jamais — en cas d'erreur
  interne, une réponse de repli est renvoyée au widget.
- **Zéro dépendance nouvelle** : httpx était déjà dans requirements.txt.
- **Pas de fuite de rôle** : les outils ne lisent que les données de
  l'utilisateur connecté (portefeuille, sessions) ou des données globales
  non sensibles (actifs, banques, classement).
- **Tests** : `backend/tests/test_chatbot.py` (24 tests) — recherche, outils,
  moteur local, contrat HTTP, authentification.
