"""Outils « live » du chatbot : lecture seule sur la base de la plateforme.

Chaque outil renvoie None s'il ne peut rien dire d'utile (pas de données,
module vide), sinon un dict :
    {"titre": str, "lignes": [str], "suggestions": [str]}

Toutes les fonctions sont défensives : une erreur d'un module optionnel
(IA, actus réseau…) ne doit jamais faire échouer le chatbot — on renvoie
None et le moteur bascule sur la base de connaissances.
"""

from __future__ import annotations

from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.models import (
    Asset,
    AssetType,
    Bank,
    CrisisRun,
    EventRun,
    Portfolio,
    Position,
    PriceHistory,
    StrategyRun,
    Transaction,
    User,
)


def _fmt(x) -> str:
    """Nombre lisible à la française : 100 000.00."""
    try:
        return f"{float(x):,.2f}".replace(",", " ").replace(".", ",")
    except (TypeError, ValueError):
        return "—"


def _last_close(db: Session, asset_id: int) -> Decimal | None:
    return db.scalar(
        select(PriceHistory.close)
        .where(PriceHistory.asset_id == asset_id)
        .order_by(PriceHistory.date.desc())
        .limit(1)
    )


# ---------------------------------------------------------------------------
# Outils
# ---------------------------------------------------------------------------


def portefeuille(db: Session, user: User) -> dict | None:
    """Résumé du portefeuille : cash, positions, valeur totale."""
    pf = db.scalar(select(Portfolio).where(Portfolio.user_id == user.id))
    if pf is None:
        return None
    cash = float(pf.cash_balance or 0)
    lines: list[str] = [f"Liquidités : {_fmt(cash)}"]
    total = cash
    n_open = 0
    for pos in db.scalars(select(Position).where(Position.portfolio_id == pf.id)):
        if not pos.is_open or float(pos.quantity or 0) == 0:
            continue
        n_open += 1
        close = _last_close(db, pos.asset_id)
        value = float(pos.quantity) * float(close) if close is not None else 0.0
        total += value
        avg = float(pos.average_buy_price or 0)
        pnl = value - float(pos.quantity) * avg
        symbol = pos.asset.symbol if pos.asset else "?"
        lines.append(
            f"• {symbol} : {float(pos.quantity):g} — PRM {avg:.2f}, dernier "
            f"{float(close):.2f} → {value:.2f} (P&L latent {pnl:+.2f})"
        )
    if n_open == 0:
        lines.append("• Aucune position ouverte pour l'instant.")
    lines.append(f"Valeur totale estimée : {_fmt(total)}")
    n_tx = len(pf.transactions.all() if hasattr(pf.transactions, "all") else pf.transactions)
    lines.append(f"Transactions historisées : {n_tx}")
    return {
        "titre": "Ton portefeuille",
        "lignes": lines,
        "suggestions": ["Mes ordres en attente", "Comment passer un ordre ?"],
    }


def ordres_en_cours(db: Session, user: User) -> dict | None:
    """Carnet d'ordres : ordres en attente d'exécution."""
    pf = db.scalar(select(Portfolio).where(Portfolio.user_id == user.id))
    if pf is None:
        return None
    from app.models.models import PendingOrder, PendingOrderStatus

    orders = db.scalars(
        select(PendingOrder)
        .where(PendingOrder.portfolio_id == pf.id,
               PendingOrder.status == PendingOrderStatus.PENDING)
        .order_by(PendingOrder.created_at.desc())
        .limit(6)
    ).all()
    if not orders:
        return {
            "titre": "Carnet d'ordres",
            "lignes": ["Aucun ordre en attente : tout est exécuté ou annulé."],
            "suggestions": ["Comment marche le carnet d'ordres ?"],
        }
    lines = []
    for o in orders:
        side = getattr(o.side, "value", o.side)
        typ = getattr(o.order_type, "value", o.order_type)
        lines.append(
            f"• {side} {o.asset.symbol if o.asset else '?'} ×{float(o.quantity):g} "
            f"({typ}) — déclencheur {float(o.trigger_price):.2f}"
        )
    return {
        "titre": f"{len(orders)} ordre(s) en attente",
        "lignes": lines,
        "suggestions": ["Explique-moi les ordres LIMIT et STOP"],
    }


def actifs(db: Session, user: User) -> dict | None:
    """Catalogue des actifs disponibles à la négociation."""
    assets = db.scalars(select(Asset).order_by(Asset.symbol)).all()
    if not assets:
        return None
    by_type: dict[str, list[str]] = {}
    for a in assets:
        by_type.setdefault(getattr(a.asset_type, "value", str(a.asset_type)), []).append(a.symbol)
    lines = [
        f"• {t} ({len(syms)}) : {', '.join(syms[:8])}{'…' if len(syms) > 8 else ''}"
        for t, syms in sorted(by_type.items())
    ]
    lines.insert(0, f"{len(assets)} actifs disponibles :")
    return {
        "titre": "Actifs de la plateforme",
        "lignes": lines,
        "suggestions": ["Prédis-moi AAPL", "Comment passer un ordre ?"],
    }


def precision_ia(db: Session, user: User) -> dict | None:
    """Précision des prédictions passées du module IA."""
    try:
        from app.ia import precision as precision_mod

        stats = precision_mod.precision_stats(db)
    except Exception:
        return None
    lines = [
        f"Prédictions loguées : {stats.get('n_logged', 0)} — résolues : "
        f"{stats.get('n_resolved', 0)} — en attente : {stats.get('n_pending', 0)}",
        f"Réussite directionnelle : {stats.get('hit_rate', 0) * 100:.1f} %",
        f"Erreur moyenne absolue : {stats.get('mean_abs_error', 0) * 100:.2f} %",
        "Astuce : les stats se remplissent au fil des jours de connexion.",
    ]
    return {
        "titre": "Précision de l'IA",
        "lignes": lines,
        "suggestions": ["Explique-moi la prédiction IA", "C'est quoi l'IC ?"],
    }


def prediction_ia(db: Session, user: User, symbol: str | None) -> dict | None:
    """Prédiction IA live pour un symbole (horizon J+3 par défaut)."""
    if not symbol:
        return None
    asset = db.scalar(
        select(Asset).where(Asset.symbol == symbol.strip().upper())
    )
    if asset is None:
        return None
    try:
        from app.ia import prediction as pred

        result = pred.predict(db, symbol, horizon=pred.DEFAULT_HORIZON)
    except ValueError as e:  # historique insuffisant, horizon invalide…
        return {
            "titre": f"Prédiction IA — {symbol.upper()}",
            "lignes": [f"Impossible pour l'instant : {e}"],
            "suggestions": ["Comment marche la prédiction IA ?"],
        }
    except Exception:
        return None
    pct = result.predicted_return * 100
    return {
        "titre": f"Prédiction IA — {result.symbol} (J+{result.horizon})",
        "lignes": [
            f"Dernier cours : {result.last_close:.2f}",
            f"Rendement prédit {result.horizon}j : {pct:+.2f} %",
            f"Prix projeté : {result.predicted_close:.2f} "
            f"(intervalle 10-90 % : {result.interval_low_close:.2f} → "
            f"{result.interval_high_close:.2f})",
            f"Confiance du modèle : {result.confidence * 100:.1f} % "
            f"({result.n_samples} échantillons d'entraînement)",
        ],
        "suggestions": ["C'est quoi l'intervalle de confiance ?", "Lance le backtest"],
    }


def actus(db: Session, user: User) -> dict | None:
    """Fil d'actualités récent avec labels de sentiment."""
    try:
        from app.ia import news_feed

        items = news_feed.live_news(db, limit=6)
    except Exception:
        return None
    if not items:
        return None
    label_fr = {"positif": "Positif", "negatif": "Négatif", "neutre": "Neutre",
                "négatif": "Négatif"}
    lines = []
    for it in items:
        lab = label_fr.get(getattr(it, "label", "neutre"), "Neutre")
        score = getattr(it, "score", 0.0) or 0.0
        lines.append(f"• [{lab} {score:+.2f}] {getattr(it, 'title', '?')}")
    return {
        "titre": "Actus récentes (avec sentiment IA)",
        "lignes": lines,
        "suggestions": ["Comment marche le sentiment ?", "Où voir le fil complet ?"],
    }


def stress(db: Session, user: User) -> dict | None:
    """Module stress testing : banques et scénarios disponibles."""
    banks = db.scalars(select(Bank).order_by(Bank.name)).all()
    if not banks:
        return None
    lines = [f"{len(banks)} banque(s) du jeu de données : "
             + ", ".join(b.name for b in banks[:6]) + ("…" if len(banks) > 6 else "")]
    n = db.scalar(select(func_count(EventRun.id))) or 0
    lines.append(f"{n} session(s) de stress rejouée(s) au total.")
    return {
        "titre": "Stress testing bancaire",
        "lignes": lines,
        "suggestions": ["Explique-moi le stress testing", "C'est quoi SHAP ?"],
    }


def salles(db: Session, user: User) -> dict | None:
    """Sessions de jeu actives de l'utilisateur (3 types)."""
    crisis = db.scalars(select(CrisisRun).where(
        CrisisRun.user_id == user.id, CrisisRun.status == "active")).all()
    strategy = db.scalars(select(StrategyRun).where(
        StrategyRun.user_id == user.id, StrategyRun.status == "active")).all()
    events = db.scalars(select(EventRun).where(
        EventRun.user_id == user.id, EventRun.status == "active")).all()
    if not (crisis or strategy or events):
        return None
    lines = [
        f"• Salles de crise : {len(crisis)} active(s)"
        + (f" — {', '.join(c.crisis_key for c in crisis[:3])}" if crisis else ""),
        f"• Salles de stratégie : {len(strategy)} active(s)"
        + (f" — {', '.join(s.strategy_key for s in strategy[:3])}" if strategy else ""),
        f"• Salles de jeu (événements) : {len(events)} active(s)",
        "Tu peux fermer une session en cours sans la finaliser (bouton dédié).",
    ]
    return {
        "titre": "Tes sessions de jeu",
        "lignes": lines,
        "suggestions": ["Explique-moi les salles de jeu", "Comment monter au classement ?"],
    }


def classement(db: Session, user: User) -> dict | None:
    """Top 5 des portefeuilles par valeur totale estimée."""
    portfolios = db.scalars(select(Portfolio)).all()
    rows: list[tuple[str, float]] = []
    for pf in portfolios:
        total = float(pf.cash_balance or 0)
        for pos in pf.positions:
            if pos.is_open and pos.asset is not None:
                close = _last_close(db, pos.asset_id)
                if close is not None:
                    total += float(pos.quantity) * float(close)
        rows.append((pf.user.username if pf.user else "?", total))
    if len(rows) < 2:
        return None
    rows.sort(key=lambda r: r[1], reverse=True)
    lines = [
        f"{i}. {name} — {_fmt(total)}"
        for i, (name, total) in enumerate(rows[:5], start=1)
    ]
    me = next((i for i, (name, _) in enumerate(rows, start=1) if name == user.username), None)
    if me:
        lines.append(f"→ Tu es {me}ᵉ sur {len(rows)}.")
    return {
        "titre": "Top du classement (valeur totale)",
        "lignes": lines,
        "suggestions": ["Comment gagner des points ?", "Où se trouve le classement ?"],
    }


def func_count(column):  # petite indirection pour éviter l'import en haut
    from sqlalchemy import func

    return func.count(column)


def fondamentales(db: Session, user: User) -> dict | None:
    """Screener fondamental : sociétés avec comptes saisis et leurs ratios."""
    try:
        from app.services.fundamentals import sector_snapshot

        rows = sector_snapshot(db)
    except Exception:
        return None
    if not rows:
        return None
    lines = [f"{len(rows)} société(s) avec des comptes saisis :"]
    for row in rows[:6]:
        st, ratios = row["statement"], row["ratios"]
        pe = ratios.pe
        roe = ratios.roe_pct
        lines.append(
            f"• {row['asset'].symbol} ({st.sector}, {st.fiscal_year}) : P/E "
            f"{'—' if pe is None else f'{pe:.1f}'} · ROE "
            f"{'—' if roe is None else f'{roe:.1f}'} % · cours {ratios.price:.2f}"
        )
    if len(rows) > 6:
        lines.append(f"… et {len(rows) - 6} autre(s)")
    lines.append("Demande « les ratios de ATTIJARI » pour le détail d'une société.")
    return {
        "titre": "Analyse fondamentale",
        "lignes": lines,
        "suggestions": ["Comment marche l'analyse fondamentale ?", "C'est quoi le P/E ?"],
    }


# Registre : id d'intention → (mots déclencheurs, fonction).
# Les mots sont normalisés (sans accents) par le moteur avant comparaison.
TOOLS: dict[str, dict] = {
    "portefeuille": {
        "mots": ["portefeuille", "liquidites", "liquide", "cash", "positions",
                 "solde", "combien d'argent", "mon argent", "plus d'argent", "valeur totale", "pnl"],
        "fn": portefeuille,
    },
    "ordres": {
        "mots": ["ordres en attente", "carnet", "pending", "mes ordres",
                 "ordres limit", "stop loss actif"],
        "fn": ordres_en_cours,
    },
    "actifs": {
        "mots": ["actifs", "actif disponibles", "symboles", "actions disponibles",
                 "liste des actifs", "catalogue", "que puis-je trader"],
        "fn": actifs,
    },
    "precision_ia": {
        "mots": ["precision de l'ia", "precision des predictions", "taux de reussite",
                 "hit rate", "l'ia est fiable", "fiabilite"],
        "fn": precision_ia,
    },
    "actus": {
        "mots": ["actus", "news", "actualites", "dernieres news", "fil d'actualite",
                 "sentiment du marche"],
        "fn": actus,
    },
    "stress": {
        "mots": ["banques", "stress", "scenarios de crise", "chocs", "solvabilite"],
        "fn": stress,
    },
    "salles": {
        "mots": ["mes sessions", "salles en cours", "ma session", "sessions actives"],
        "fn": salles,
    },
    "classement": {
        "mots": ["classement", "top", "leaderboard", "meilleurs portefeuilles",
                 "mon rang"],
        "fn": classement,
    },
    "fondamentales": {
        "mots": ["fondamental", "fondamentales", "ratios", "screener", "roe",
                 "valorisation", "etats financiers", "comptes", "resultat net",
                 "sante financiere", "analyse de la banque"],
        "fn": fondamentales,
    },
}
