from pydantic import BaseModel


class RatiosOut(BaseModel):
    price: float
    market_cap: float
    eps: float
    pe: float | None
    book_value_per_share: float
    pb: float | None
    roe_pct: float | None
    net_margin_pct: float | None
    debt_to_equity: float | None
    dividend_yield_pct: float | None


class SectorOut(BaseModel):
    name: str
    peers: list[str]
    median_pe: float | None
    median_pb: float | None
    median_roe_pct: float | None
    median_dividend_yield_pct: float | None


class YearOut(BaseModel):
    fiscal_year: int
    revenue: float
    net_income: float
    total_equity: float
    eps: float
    revenue_growth_pct: float | None
    net_income_growth_pct: float | None


class FundamentalsOut(BaseModel):
    symbol: str
    name: str
    fiscal_year: int
    ratios: RatiosOut
    sector: SectorOut
    verdict: str
    history: list[YearOut]


class ScreenerRow(BaseModel):
    symbol: str
    name: str
    sector: str
    fiscal_year: int
    price: float
    pe: float | None
    pb: float | None
    roe_pct: float | None
    dividend_yield_pct: float | None