from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.models import Asset, PriceHistory, User
from app.schemas.backtest import BacktestOut, BacktestRequest
from app.services.backtest import BacktestError, run_backtest

router = APIRouter(prefix="/api/backtest", tags=["backtest"])


@router.post("/run", response_model=BacktestOut)
def run(
    body: BacktestRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Rejoue une stratégie sur un actif et une période, et renvoie la courbe de capital."""
    asset = db.scalar(select(Asset).where(Asset.symbol == body.symbol.strip().upper()))
    if asset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Actif inconnu")

    rows = db.execute(
        select(PriceHistory.date, PriceHistory.close)
        .where(PriceHistory.asset_id == asset.id)
        .order_by(PriceHistory.date)
    ).all()

    try:
        result = run_backtest(
            dates=[d for d, _ in rows],
            closes=[float(c) for _, c in rows],
            strategy=body.strategy,
            start_date=body.start_date,
            end_date=body.end_date,
            params=body.params.model_dump(),
            capital=body.initial_capital,
        )
    except BacktestError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    return BacktestOut(
        symbol=asset.symbol,
        name=asset.name,
        initial_capital=body.initial_capital,
        strategy=result["strategy"],
        label=result["label"],
        final_capital=round(result["final_capital"], 2),
        return_pct=round(result["return_pct"], 2),
        max_drawdown_pct=round(result["max_drawdown_pct"], 2),
        win_rate_pct=None if result["win_rate_pct"] is None else round(result["win_rate_pct"], 1),
        trades=result["trades"],
        time_in_market_pct=round(result["time_in_market_pct"], 1),
        dates=result["dates"],
        curve=[round(v, 2) for v in result["curve"]],
    )