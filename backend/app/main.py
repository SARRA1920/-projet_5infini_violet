from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from slowapi.errors import RateLimitExceeded

from app.api.admin import router as admin_router
from app.api.analysis import router as analysis_router
from app.api.auth import router as auth_router
from app.api.formation import router as formation_router
from app.api.quotes import router as quotes_router
from app.api.trading import router as trading_router
from app.core.rate_limit import limiter, rate_limit_exceeded_handler

app = FastAPI(title="Simulateur de Salle de Marché")

# Limitation de débit (slowapi) : le limiteur est lu par les décorateurs @limiter.limit,
# et les dépassements sont transformés en réponse 429 + ligne dans audit_log.
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, rate_limit_exceeded_handler)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)
app.include_router(analysis_router)
app.include_router(quotes_router)
app.include_router(trading_router)
app.include_router(admin_router)
app.include_router(formation_router)


@app.get("/health")
def health():
    """Vérifie que l'API répond."""
    return {"status": "ok"}