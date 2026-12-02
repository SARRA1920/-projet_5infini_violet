from datetime import date as Date
from typing import Literal

from pydantic import BaseModel, Field, model_validator

StrategyName = Literal["hold", "sma_cross", "rsi", "macd"]


class StrategyParams(BaseModel):
    """Réglages facultatifs ; les valeurs par défaut sont les réglages classiques."""

    short: int = Field(20, ge=2, le=200)
    long: int = Field(50, ge=3, le=400)
    rsi_period: int = Field(14, ge=2, le=100)
    rsi_low: float = Field(30, ge=0, le=100)
    rsi_high: float = Field(70, ge=0, le=100)
    fast: int = Field(12, ge=2, le=100)
    slow: int = Field(26, ge=3, le=200)
    signal: int = Field(9, ge=2, le=100)


class BacktestRequest(BaseModel):
    symbol: str = Field(min_length=1, max_length=20)
    strategy: StrategyName
    start_date: Date | None = None
    end_date: Date | None = None
    params: StrategyParams = StrategyParams()
    initial_capital: float = Field(10000.0, gt=0, le=1e9)

    @model_validator(mode="after")
    def check_dates(self):
        if self.start_date and self.end_date and self.start_date >= self.end_date:
            raise ValueError("La date de début doit être avant la date de fin")
        return self


class BacktestOut(BaseModel):
    symbol: str
    name: str
    strategy: StrategyName
    label: str
    initial_capital: float
    final_capital: float
    return_pct: float
    max_drawdown_pct: float
    win_rate_pct: float | None  # None si aucun trade sur la période
    trades: int
    time_in_market_pct: float
    dates: list[Date]
    curve: list[float]