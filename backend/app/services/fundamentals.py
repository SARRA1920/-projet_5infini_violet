"""Analyse fondamentale : ratios calculés à partir des comptes annuels et du dernier cours.

La technique dit « où va le prix », la fondamentale dit « le prix actuel est-il justifié ».
Exemple : cours 20, bénéfice par action 2 -> P/E = 10. Si les sociétés du même secteur
cotent en moyenne à un P/E de 15, l'action est moins chère que ses concurrentes
par rapport à ce qu'elle gagne : potentiellement sous-évaluée.
"""
from dataclasses import dataclass
from decimal import Decimal
from statistics import median

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.models import Asset, FinancialStatement, PriceHistory

# Écart toléré autour de la médiane du secteur avant de parler de sous/surévaluation.
VALUATION_BAND = 0.15
# Il faut au moins ce nombre d'autres sociétés du secteur pour comparer.
MIN_PEERS = 2


class FundamentalsUnavailable(LookupError):
    """Actif inconnu, sans comptes saisis ou sans cours."""


@dataclass
class Ratios:
    price: float
    market_cap: float
    eps: float                     # bénéfice par action
    pe: float | None               # cours / bénéfice par action (None si bénéfice <= 0)
    book_value_per_share: float
    pb: float | None               # cours / valeur comptable par action
    roe_pct: float | None          # rentabilité des capitaux propres
    net_margin_pct: float | None   # résultat net / chiffre d'affaires
    debt_to_equity: float | None   # dettes financières / capitaux propres
    dividend_yield_pct: float | None


def _div(a: float, b: float) -> float | None:
    return None if b == 0 else a / b


def compute_ratios(statement: FinancialStatement, price: float) -> Ratios:
    """Calcule les ratios d'un exercice au cours `price`."""
    shares = float(statement.shares_outstanding)
    net_income = float(statement.net_income)
    equity = float(statement.total_equity)
    revenue = float(statement.revenue)

    eps = net_income / shares
    bvps = equity / shares
    roe = _div(net_income, equity) if equity > 0 else None
    margin = _div(net_income, revenue)
    debt = None if statement.total_debt is None else float(statement.total_debt)
    dps = None if statement.dividend_per_share is None else float(statement.dividend_per_share)

    return Ratios(
        price=price,
        market_cap=price * shares,
        eps=eps,
        pe=price / eps if eps > 0 else None,
        book_value_per_share=bvps,
        pb=price / bvps if bvps > 0 else None,
        roe_pct=None if roe is None else roe * 100,
        net_margin_pct=None if margin is None else margin * 100,
        debt_to_equity=None if debt is None or equity <= 0 else debt / equity,
        dividend_yield_pct=None if dps is None or price <= 0 else dps / price * 100,
    )


def valuation_verdict(pe: float | None, sector_median_pe: float | None, peers: int) -> str:
    """Compare le P/E de la société à la médiane de son secteur."""
    if pe is None:
        return "Bénéfice nul ou négatif : le P/E n'a pas de sens, regardez plutôt le P/B."
    if sector_median_pe is None or peers < MIN_PEERS:
        return "Pas assez de sociétés comparables dans le secteur pour conclure."
    if pe < sector_median_pe * (1 - VALUATION_BAND):
        return "Potentiellement sous-évaluée : moins chère que son secteur par rapport à ses bénéfices."
    if pe > sector_median_pe * (1 + VALUATION_BAND):
        return "Potentiellement surévaluée : plus chère que son secteur par rapport à ses bénéfices."
    return "Valorisée dans la moyenne de son secteur."


def growth_pct(current: Decimal, previous: Decimal | None) -> float | None:
    """Variation en % d'un exercice à l'autre (None si pas d'exercice précédent ou base nulle)."""
    if previous is None or previous == 0:
        return None
    # Divisé par la valeur absolue : passer de -10 à -5 est bien une amélioration (+50 %).
    return (float(current) - float(previous)) / abs(float(previous)) * 100


# ---------- Accès base ----------


def last_price(db: Session, asset_id: int) -> float | None:
    close = db.scalar(
        select(PriceHistory.close)
        .where(PriceHistory.asset_id == asset_id)
        .order_by(PriceHistory.date.desc())
        .limit(1)
    )
    return None if close is None else float(close)


def latest_statements(db: Session) -> dict[int, FinancialStatement]:
    """Dernier exercice disponible pour chaque actif."""
    latest: dict[int, FinancialStatement] = {}
    for st in db.scalars(select(FinancialStatement).order_by(FinancialStatement.fiscal_year)):
        latest[st.asset_id] = st  # trié par année : le dernier écrase les précédents
    return latest


def sector_snapshot(db: Session) -> list[dict]:
    """Ratios actuels de toutes les sociétés qui ont des comptes et un cours."""
    rows = []
    for asset_id, st in latest_statements(db).items():
        price = last_price(db, asset_id)
        if price is None:
            continue
        asset = db.get(Asset, asset_id)
        rows.append({"asset": asset, "statement": st, "ratios": compute_ratios(st, price)})
    return rows


def _median(values: list[float | None]) -> float | None:
    usable = [v for v in values if v is not None]
    return median(usable) if usable else None


def analyse(db: Session, symbol: str) -> dict:
    """Analyse complète d'un actif : ratios, comparaison au secteur, historique."""
    asset = db.scalar(select(Asset).where(Asset.symbol == symbol.strip().upper()))
    if asset is None:
        raise FundamentalsUnavailable("Actif inconnu")

    statements = list(
        db.scalars(
            select(FinancialStatement)
            .where(FinancialStatement.asset_id == asset.id)
            .order_by(FinancialStatement.fiscal_year)
        )
    )
    if not statements:
        raise FundamentalsUnavailable("Aucune donnée fondamentale saisie pour cet actif")
    price = last_price(db, asset.id)
    if price is None:
        raise FundamentalsUnavailable("Pas de cours pour cet actif")

    current = statements[-1]
    ratios = compute_ratios(current, price)

    # Autres sociétés du même secteur (dernier exercice de chacune, cours actuel).
    peers = [
        row for row in sector_snapshot(db)
        if row["statement"].sector == current.sector and row["asset"].id != asset.id
    ]
    sector = {
        "name": current.sector,
        "peers": [row["asset"].symbol for row in peers],
        "median_pe": _median([row["ratios"].pe for row in peers]),
        "median_pb": _median([row["ratios"].pb for row in peers]),
        "median_roe_pct": _median([row["ratios"].roe_pct for row in peers]),
        "median_dividend_yield_pct": _median([row["ratios"].dividend_yield_pct for row in peers]),
    }

    history = []
    previous = None
    for st in statements:
        history.append({
            "fiscal_year": st.fiscal_year,
            "revenue": float(st.revenue),
            "net_income": float(st.net_income),
            "total_equity": float(st.total_equity),
            "eps": float(st.net_income) / st.shares_outstanding,
            "revenue_growth_pct": growth_pct(st.revenue, previous.revenue if previous else None),
            "net_income_growth_pct": growth_pct(st.net_income, previous.net_income if previous else None),
        })
        previous = st

    return {
        "asset": asset,
        "fiscal_year": current.fiscal_year,
        "ratios": ratios,
        "sector": sector,
        "verdict": valuation_verdict(ratios.pe, sector["median_pe"], len(peers)),
        "history": history,
    }