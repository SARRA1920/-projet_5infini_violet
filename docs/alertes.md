# Alertes de prix & protection des positions

Documentation technique et fonctionnelle du système d'**alertes** de TradeLab
(cloche de notifications, alertes de prix de la page Marchés, protection
choisie par l'utilisateur sur la page Portefeuille).

Public visé : membres de l'équipe qui utilisent, maintiennent ou étendent le
module, et enseignants qui évaluent les choix de conception.

---

## Sommaire

1. [Pourquoi ce module](#1-pourquoi-ce-module)
2. [Les trois promesses](#2-les-trois-promesses)
3. [Architecture](#3-architecture)
4. [Modèle de données](#4-modèle-de-données)
5. [Déclenchement et planificateur](#5-déclenchement-et-planificateur)
6. [Protection d'une position : le choix de l'utilisateur](#6-protection-dune-position--le-choix-de-lutilisateur)
7. [Référence de l'API](#7-référence-de-lapi)
8. [Écrans](#8-écrans)
9. [Tests](#9-tests)
10. [Limites connues et évolutions](#10-limites-connues-et-évolutions)

---

## 1. Pourquoi ce module

Avant ce module, la plateforme savait **vendre automatiquement** : une
position dont le stop-loss / take-profit (posé à l'achat) est atteint est
clôturée par le planificateur du carnet d'ordre
(`services/order_book.py`), sans intervention humaine. Mais il manquait :

- **avertir sans vendre** : aucune façon de dire « préviens-moi quand AAPL
  passe sous 160 » sans détenir l'actif ni déclencher une vente ;
- **le choix du mode** : la protection était *toujours* automatique —
  impossible de préférer être averti et décider soi-même ;
- **raconter après coup** : quand le moteur automatique clôturait une
  position hors écran, l'utilisateur ne l'apprenait qu'en lisant son
  historique de transactions.

Le bouton « Créer une alerte » de la page Marchés était d'ailleurs resté un
simple placeholder jusqu'ici.

## 2. Les trois promesses

| Promesse | Réponse du module |
|---|---|
| Surveiller un actif sans le détenir | alerte libre « au-dessus / en dessous de X » (page Marchés) |
| Choisir son mode de protection | modale Protection : **vente automatique** (moteur historique) ou **avertissement seulement** |
| Savoir ce qui s'est passé | cloche de notifications : alertes déclenchées, ventes automatiques, clôtures SL/TP du carnet |

Au déclenchement, chaque alerte est **one-shot** : déclenchée → inactive,
jamais re-tirée. C'est le comportement d'une vraie alerte de courtier.

## 3. Architecture

```
backend/app/
  models/models.py        # PriceAlert (table price_alerts)
  schemas/alerts.py       # corps et réponses Pydantic
  services/alerts.py      # création, évaluation, protection, notifications
  services/order_book.py  # (modifié) + evaluate_alerts() + record_auto_close()
  api/alerts.py           # routes /trading/alerts/*
  alembic/versions/c3d4e5f6a7b8_add_price_alerts.py

frontend/src/
  components/AlertBell.jsx       # cloche (barre supérieure)
  components/AlertModal.jsx      # création d'alerte (page Marchés)
  components/ProtectionModal.jsx # protection d'une position (page Portefeuille)
  components/alerts.css          # styles (thème sombre + inversion clair)
  pages/MarketsPage.jsx          # (modifié) bouton réel + panneau « Mes alertes »
  pages/PortfolioPage.jsx        # (modifié) colonne « Protection »
  components/AppShell.jsx        # (modifié) <AlertBell /> dans la barre ;
                                 # l'ancienne cloche décorative (toujours vide,
                                 # « Aucune notification pour le moment. ») est
                                 # retirée : une seule cloche, fonctionnelle.
  locales/{en,es,ar}.js          # ~54 nouvelles clés par langue
```

Le préfixe des routes est `/trading/alerts` (et non `/alerts`) : le proxy
Vite route déjà `^/trading/` vers le backend — aucune configuration nouvelle.

## 4. Modèle de données

Une seule table, `price_alerts` (migration `c3d4e5f6a7b8`) :

| Champ | Rôle |
|---|---|
| `user_id` | propriétaire (index composé avec `active` pour la cloche) |
| `symbol` | actif surveillé (ex. `AAPL`) |
| `direction` | `above` ou `below` |
| `threshold` | seuil déclencheur |
| `action` | `notify` (avertir) ou `auto_sell` (vendre au dernier cours connu) |
| `quantity` | quantité à vendre si `auto_sell` ; `NULL` = toute la position |
| `label` | `alert` (libre) · `stop_loss`/`take_profit` (protection manuelle) · `auto_close` (événement système) |
| `active` | `False` dès le déclenchement (one-shot) |
| `seen` | la cloche compte les non lues |
| `triggered_at`, `triggered_price` | contexte du déclenchement |
| `executed_quantity` | ce que la vente automatique a réellement vendu |
| `note` | phrase affichée dans la cloche (traduite côté frontend) |

## 5. Déclenchement et planificateur

L'évaluation tourne **dans le job existant** `order_book_check`
(APScheduler, toutes les 120 s — voir `core/scheduler.py`) : une alerte se
déclenche même si personne n'a l'application ouverte, exactement comme un
vrai stop en bourse. Aucun planificateur nouveau à démarrer.

`services/alerts.py :: evaluate_alerts(db)` suit les mêmes règles que le
carnet : commit alerte par alerte, un échec n'annule pas les autres.

- `action = notify` : la ligne devient une notification (`active=False`,
  `seen=False`). Rien n'est vendu.
- `action = auto_sell` : vente via `place_order` au dernier cours connu,
  **bornée par la position réellement détenue** (si l'utilisateur a déjà
  vendu, on ne vend pas à découvert — la plateforme l'interdit). La
  transaction et la notification sont validées ensemble : jamais de vente
  invisible dans la cloche.

Le moteur SL/TP automatique existant écrit désormais aussi un événement
`auto_close` (`record_auto_close`), validé **atomiquement** avec la clôture.

## 6. Protection d'une position : le choix de l'utilisateur

La modale Protection (page Portefeuille, bouton « Régler ») expose les deux
modes ; `set_protection` garantit la cohérence :

- mode **auto** : les niveaux sont écrits sur la position
  (`Position.stop_loss` / `take_profit`) et toute alerte « notify »
  équivalente est retirée — le moteur historique vend au seuil ;
- mode **notify** : les niveaux sont retirés de la position et deux alertes
  `stop_loss` / `take_profit` en action `notify` sont posées — l'utilisateur
  est averti, la vente reste sa décision.

Une seule alerte active par (utilisateur, symbole, label) : re-régler la
protection remplace l'ancienne. Les validations sont celles de `place_order` :
stop sous le cours, objectif au-dessus.

## 7. Référence de l'API

| Méthode | Route | Rôle |
|---|---|---|
| `POST` | `/trading/alerts` | créer une alerte (libre ou protection manuelle) |
| `GET` | `/trading/alerts` | liste : actives d'abord, puis déclenchées |
| `DELETE` | `/trading/alerts/{id}` | supprimer (propriétaire uniquement) |
| `GET` | `/trading/alerts/notifications` | cloche : compteur non lues + 10 derniers événements |
| `POST` | `/trading/alerts/seen-all` | tout marquer comme lu |
| `GET` | `/trading/alerts/protection` | état de protection de chaque position ouverte |
| `PATCH` | `/trading/alerts/protection/{symbol}` | poser / modifier / effacer la protection |

## 8. Écrans

- **Barre supérieure (toutes les pages)** : cloche avec badge de non lues ;
  liste des événements (puce Stop loss / Take profit / Alerte / Clôture
  auto.), « Tout marquer comme lu », lien vers les alertes. Interrogation
  toutes les 30 s.
- **Marchés** : le bouton « Créer une alerte » ouvre la modale (actif avec
  autocomplétion, au-dessus / en dessous, seuil, notifier / vendre
  automatiquement) ; chaque ligne de cotation a sa propre cloche ; un
  panneau « Mes alertes de prix » liste, actualise et supprime.
- **Portefeuille** : colonne « Protection » (bouton « Régler ») ouvrant la
  modale des deux modes avec les niveaux pré-remplis.
- **Internationalisation** : toutes les chaînes passent par `t()` ; ~54 clés
  ajoutées à chacun des dictionnaires en / es / ar (le français est la
  langue source). Les notes du backend (`Vente automatique exécutée.`…) sont
  traduites par la même mécanique. La cloche utilise des propriétés
  logiques : elle se reflète proprement en arabe RTL.

## 9. Tests

`backend/tests/test_alerts.py` — 21 tests, mêmes fixtures que le reste
(SQLite en mémoire, `db` + `seed_data`) :

- création et validations (symbole inconnu, direction, stop sous le cours,
  remplacement d'une protection) ;
- déclenchement `notify` (notification, zéro vente), one-shot, non-déclenchement ;
- déclenchement `auto_sell` : position complète (cash, gain réalisé,
  quantité exécutée), partielle, sans position détenue ;
- événement `auto_close` du carnet (seuil capturé avant la clôture) ;
- protection : mode auto écrit la position, mode notify pose les alertes et
  retire les niveaux, bascules, effacement, position requise ;
- notifications : compteur, `seen-all`, isolation entre utilisateurs.

Lancement : `pytest tests/test_alerts.py` (voir `README` du backend).

## 10. Limites connues et évolutions

- **Les cours n'avancent que par import Twelve Data** : une alerte ne se
  déclenche jamais plus vite que le dernier cours connu ; l'évaluation
  toutes les 120 s est donc largement suffisante.
- **One-shot** : pas d'alertes récurrentes (un vrai courtier les propose) ;
  l'utilisateur recrée l'alerte s'il veut continuer à surveiller.
- **Pas d'e-mail / push** : les notifications sont in-app uniquement (la
  cloche) ; brancher `core/mail.py` sur les déclenchements serait l'étape
  suivante naturelle.
- La quantité d'une vente automatique est bornée par la position du moment ;
  il n'existe pas (volontairement) d'ordre conditionnel partiel en file.
