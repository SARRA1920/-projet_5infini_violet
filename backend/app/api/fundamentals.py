from dataclasses import asdict

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.models import User
from app.schemas.fundamentals import FundamentalsOut, RatiosOut, ScreenerRow, SectorOut, YearOut
from app.services.fundamentals import FundamentalsUnavailable, analyse, sector_snapshot

router = APIRouter(prefix="/api/fundamentals", tags=["fundamentals"])


def _r(value: float | None, digits: int = 2) -> float | None:
    return None if value is None else round(value, digits)


@router.get("", response_model=list[ScreenerRow])
def screener(
    sector: str | None = Query(None, description="Filtrer sur un secteur"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Toutes les sociétés avec des comptes saisis, triées par secteur puis par P/E."""
    rows = []
    for row in sector_snapshot(db):
        st, ratios = row["statement"], row["ratios"]
        if sector and st.sector.lower() != sector.lower():
            continue
        rows.append(ScreenerRow(
            symbol=row["asset"].symbol,
            name=row["asset"].name,
            sector=st.sector,
            fiscal_year=st.fiscal_year,
            price=round(ratios.price, 3),
            pe=_r(ratios.pe),
            pb=_r(ratios.pb),
            roe_pct=_r(ratios.roe_pct),
            dividend_yield_pct=_r(ratios.dividend_yield_pct),
        ))
    rows.sort(key=lambda r: (r.sector, r.pe is None, r.pe or 0))
    return rows


@router.get("/{symbol}", response_model=FundamentalsOut)
def fundamentals(
    symbol: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Ratios fondamentaux d'une société, comparés à la médiane de son secteur."""
    try:
        result = analyse(db, symbol)
    except FundamentalsUnavailable as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))

    ratios = {k: _r(v, 4) for k, v in asdict(result["ratios"]).items()}
    sector = result["sector"]
    return FundamentalsOut(
        symbol=result["asset"].symbol,
        name=result["asset"].name,
        fiscal_year=result["fiscal_year"],
        ratios=RatiosOut(**ratios),
        sector=SectorOut(
            name=sector["name"],
            peers=sector["peers"],
            median_pe=_r(sector["median_pe"]),
            median_pb=_r(sector["median_pb"]),
            median_roe_pct=_r(sector["median_roe_pct"]),
            median_dividend_yield_pct=_r(sector["median_dividend_yield_pct"]),
        ),
        verdict=result["verdict"],
        history=[
            YearOut(**{k: (_r(v) if isinstance(v, float) else v) for k, v in year.items()})
            for year in result["history"]
        ],
    )