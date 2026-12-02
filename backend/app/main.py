from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.actuarial.api import router as actuarial_router
from app.api.admin import router as admin_router
from app.api.analysis import router as analysis_router
from app.api.auth import router as auth_router
from app.api.arcade import router as arcade_router
from app.api.formation import router as formation_router
from app.api.fundamentals import router as fundamentals_router
from app.api.quotes import router as quotes_router
from app.api.stress import router as stress_router
from app.api.trading import router as trading_router
from app.ia.api import router as ia_router
from app.core.scheduler import start_scheduler, stop_scheduler

app = FastAPI(title="Simulateur de Salle de Marché")


@app.on_event("startup")
def _on_startup():
    """Démarre le planificateur du carnet d'ordre (stop-loss, take-profit, ordres limite)."""
    start_scheduler()


@app.on_event("shutdown")
def _on_shutdown():
    stop_scheduler()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)
app.include_router(analysis_router)
app.include_router(fundamentals_router)
app.include_router(quotes_router)
app.include_router(stress_router)
app.include_router(trading_router)
app.include_router(admin_router)
app.include_router(formation_router)
app.include_router(arcade_router)
app.include_router(actuarial_router)
app.include_router(ia_router)


@app.get("/health")
def health():
    """Vérifie que l'API répond."""
    return {"status": "ok"}