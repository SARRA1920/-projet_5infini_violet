"""Charge les comptes annuels des sociétés cotées depuis un CSV.

Fichier : backend/app/data/fundamentals.csv, une ligne par société et par exercice :

    symbol,fiscal_year,sector,revenue,net_income,total_equity,total_debt,shares_outstanding,dividend_per_share

- Montants en dinars (pas en milliers de dinars) : multipliez par 1000 si l'état financier
  est publié en mDT.
- total_debt et dividend_per_share peuvent rester vides.
- Le symbole doit déjà exister dans la table assets (même symbole que les cours).

Lancement :
    docker compose exec backend python -m app.import_fundamentals

Rejouable : une ligne (symbole, exercice) déjà présente est mise à jour, pas dupliquée.
"""
import csv
from decimal import Decimal, InvalidOperation
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.models.models import Asset, FinancialStatement

CSV_PATH = Path(__file__).resolve().parent / "data" / "fundamentals.csv"

REQUIRED = ("symbol", "fiscal_year", "sector", "revenue", "net_income", "total_equity", "shares_outstanding")


def _amount(raw: str | None) -> Decimal | None:
    raw = (raw or "").strip().replace(" ", "").replace(",", ".")
    if not raw:
        return None
    try:
        return Decimal(raw)
    except InvalidOperation:
        raise ValueError(f"montant illisible : {raw!r}")


def import_rows(db: Session, rows: list[dict]) -> dict:
    """Insère ou met à jour les lignes. Renvoie le décompte et les erreurs par ligne."""
    created = updated = 0
    errors: list[str] = []
    for line, row in enumerate(rows, start=2):  # ligne 1 = en-tête
        try:
            missing = [col for col in REQUIRED if not (row.get(col) or "").strip()]
            if missing:
                raise ValueError(f"colonnes vides : {', '.join(missing)}")
            symbol = row["symbol"].strip().upper()
            asset = db.scalar(select(Asset).where(Asset.symbol == symbol))
            if asset is None:
                raise ValueError(f"symbole inconnu dans assets : {symbol}")
            shares = int(_amount(row["shares_outstanding"]))
            if shares <= 0:
                raise ValueError("shares_outstanding doit être positif")

            values = {
                "sector": row["sector"].strip(),
                "revenue": _amount(row["revenue"]),
                "net_income": _amount(row["net_income"]),
                "total_equity": _amount(row["total_equity"]),
                "total_debt": _amount(row.get("total_debt")),
                "shares_outstanding": shares,
                "dividend_per_share": _amount(row.get("dividend_per_share")),
            }
            year = int(row["fiscal_year"])
            existing = db.scalar(
                select(FinancialStatement).where(
                    FinancialStatement.asset_id == asset.id,
                    FinancialStatement.fiscal_year == year,
                )
            )
            if existing:
                for key, value in values.items():
                    setattr(existing, key, value)
                updated += 1
            else:
                db.add(FinancialStatement(asset_id=asset.id, fiscal_year=year, **values))
                created += 1
        except (ValueError, TypeError) as exc:
            errors.append(f"ligne {line} : {exc}")
    db.commit()
    return {"created": created, "updated": updated, "errors": errors}


def main() -> None:
    if not CSV_PATH.exists():
        raise SystemExit(f"Fichier introuvable : {CSV_PATH}")
    with open(CSV_PATH, encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    with SessionLocal() as db:
        result = import_rows(db, rows)
    print(f"Créées : {result['created']}, mises à jour : {result['updated']}")
    for error in result["errors"]:
        print("  ERREUR", error)


if __name__ == "__main__":
    main()