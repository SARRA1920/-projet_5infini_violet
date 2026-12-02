"""Banques du jeu de données (panel américain nettoyé) pour le stress testing.

Source : backend/app/data/stress/bank_panel_clean.csv (voir app/stress_ml).
Montants en milliers de dollars. Ce sont des données d'ENTRAÎNEMENT
pédagogiques, pas des bilans de banques tunisiennes.

Deux ratios à ne pas confondre :
  - `equity_to_loans` : fonds propres / crédits, celui d'`apply_shock` (seuil 8 %).
  - `regulatory_ratio` : ratio de capital réglementaire du jeu de données,
    celui que le modèle de prévision utilise.
"""
from dataclasses import dataclass
from decimal import Decimal
from functools import lru_cache
from types import SimpleNamespace

import numpy as np
import pandas as pd

from app.stress_ml.prepare_panel import CLEAN
from app.stress_ml.windows import FEATURES, LONGUEUR

# Une banque est proposée si sa série se termine à cette année ou après.
ANNEE_MIN = 2022
# Part immobilière : absente du jeu de données, c'est une hypothèse de l'utilisateur.
PART_IMMOBILIER_DEFAUT = Decimal("40")

TYPES = {
    "N": "Banque nationale",
    "SM": "Banque d'État (membre de la Fed)",
    "NM": "Banque d'État (hors Fed)",
    "SB": "Caisse d'épargne",
    "SI": "Association d'épargne",
    "NC": "Autre charte",
}


@dataclass
class Banque:
    """Même interface que le modèle `Bank` utilisé par `apply_shock`."""
    cert: int
    name: str
    charter_class: str
    year: int
    total_loans: Decimal
    total_deposits: Decimal
    equity_capital: Decimal
    real_estate_share: Decimal       # fraction (0.40), hypothèse de l'utilisateur
    regulatory_ratio: float          # points de %
    fenetre: np.ndarray              # (3, 3) : 3 dernières années du profil

    @property
    def bank_type(self) -> SimpleNamespace:
        return SimpleNamespace(value=TYPES.get(self.charter_class, self.charter_class))

    @property
    def capital_ratio(self) -> Decimal:
        """Fonds propres / crédits, en fraction (comme `Bank.capital_ratio`)."""
        return self.equity_capital / self.total_loans if self.total_loans else Decimal(0)

    def avec_part_immobilier(self, part_pct: Decimal) -> "Banque":
        return Banque(**{**self.__dict__, "real_estate_share": part_pct / Decimal(100)})


@lru_cache(maxsize=1)
def _panel() -> pd.DataFrame:
    return pd.read_csv(CLEAN).sort_values(["block_id", "year"])


@lru_cache(maxsize=1)
def _banques() -> dict[int, Banque]:
    """Pour chaque banque, son dernier bloc d'années consécutives."""
    resultat: dict[int, Banque] = {}
    for _, bloc in _panel().groupby("block_id"):
        if len(bloc) < LONGUEUR:
            continue
        derniers = bloc.tail(LONGUEUR)
        fenetre = derniers[FEATURES].to_numpy(dtype=float)
        if np.isnan(fenetre).any() or int(derniers["year"].iloc[-1]) < ANNEE_MIN:
            continue
        ligne = derniers.iloc[-1]
        cert = int(ligne["cert"])
        courante = resultat.get(cert)
        if courante is not None and courante.year >= int(ligne["year"]):
            continue
        resultat[cert] = Banque(
            cert=cert,
            name=str(ligne["name"]),
            charter_class=str(ligne["charter_class"]),
            year=int(ligne["year"]),
            total_loans=Decimal(str(ligne["total_loans"])),
            total_deposits=Decimal(str(ligne["total_deposits"])),
            equity_capital=Decimal(str(ligne["equity_capital"])),
            real_estate_share=PART_IMMOBILIER_DEFAUT / Decimal(100),
            regulatory_ratio=float(ligne["capital_ratio"]),
            fenetre=fenetre,
        )
    return resultat


def liste_banques(part_immobilier_pct: Decimal = PART_IMMOBILIER_DEFAUT) -> list[Banque]:
    """Banques actives, triées par nom ; ex. homonymes distingués par `cert`."""
    banques = sorted(_banques().values(), key=lambda b: (b.name.lower(), b.cert))
    return [b.avec_part_immobilier(part_immobilier_pct) for b in banques]


def trouver_banque(cert: int) -> Banque | None:
    return _banques().get(cert)


def historique(cert: int, annees: int = 10) -> list[dict]:
    """Ratio réglementaire des dernières années de la banque."""
    p = _panel()
    p = p[p["cert"] == cert].sort_values("year").tail(annees)
    return [{"year": int(r.year), "capital_ratio": float(r.capital_ratio)} for r in p.itertuples()]
