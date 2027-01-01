import asyncio
import os

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from slowapi.errors import RateLimitExceeded

from app.actuarial.api import router as actuarial_router
from app.api.admin import router as admin_router
from app.api.alerts import router as alerts_router
from app.api.assistant import router as assistant_router
from app.api.analysis import router as analysis_router
from app.api.auth import router as auth_router
from app.api.arcade import router as arcade_router
from app.api.multiplayer import router as multiplayer_router
from app.api.backtest import router as backtest_router
from app.api.formation import router as formation_router
from app.api.fundamentals import router as fundamentals_router
from app.api.quotes import router as quotes_router
from app.api.stress import router as stress_router
from app.api.trading import router as trading_router
from app.core.rate_limit import limiter, rate_limit_exceeded_handler
from app.core.scheduler import start_scheduler, stop_scheduler
from app.services import room_ws
from app.ia.api import router as ia_router

app = FastAPI(title="Simulateur de Salle de Marché")

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, rate_limit_exceeded_handler)

# Origines autorisées : variable CORS_ORIGINS (séparées par des virgules), sinon le frontend local.
CORS_ORIGINS = [
    origin.strip()
    for origin in os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",")
    if origin.strip()
]


@app.on_event("startup")
def _on_startup():
    """Démarre le planificateur du carnet d'ordre (stop-loss, take-profit, ordres limite)
    et mémorise la boucle asyncio principale pour que le planificateur (qui tourne dans
    un thread à part) puisse diffuser des notifications WebSocket aux salles Type 4."""
    room_ws.set_main_loop(asyncio.get_running_loop())
    start_scheduler()


@app.on_event("shutdown")
def _on_shutdown():
    stop_scheduler()


app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=False,  # l'authentification passe par l'en-tête Authorization, pas par des cookies
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    """Ajoute les en-têtes de sécurité à toutes les réponses."""
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
    return response


app.include_router(auth_router)
app.include_router(analysis_router)
app.include_router(fundamentals_router)
app.include_router(backtest_router)
app.include_router(quotes_router)
app.include_router(stress_router)
app.include_router(trading_router)
app.include_router(alerts_router)
app.include_router(admin_router)
app.include_router(formation_router)
app.include_router(arcade_router)
app.include_router(multiplayer_router)
app.include_router(actuarial_router)
app.include_router(ia_router)
app.include_router(assistant_router)


@app.get("/health")
def health():
    """Vérifie que l'API répond."""
    return {"status": "ok"}