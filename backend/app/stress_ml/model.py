"""Modèle de prévision du ratio de capital + explication SHAP.

Le modèle prédit la VARIATION du ratio réglementaire entre l'année N et N+1 à
partir de 3 années de profil (ratio, crédits / dépôts, croissance des crédits).
Gradient boosting scikit-learn : SHAP (TreeExplainer) donne des contributions
exactes et lisibles.

Le modèle n'est pas stocké sur disque : il est entraîné (environ 1 seconde) au
premier appel, avec une graine fixe, puis gardé en mémoire. Cela évite les
problèmes de compatibilité entre versions de scikit-learn.

Honnêteté : le gain par rapport à « ratio suivant = ratio actuel » est faible
(voir model_metrics.json, produit par `python -m app.stress_ml.train`).
"""
import json
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd
import shap
from sklearn.ensemble import GradientBoostingRegressor

from app.stress_ml.prepare_panel import CLEAN
from app.stress_ml.windows import (
    FEATURES, LONGUEUR, SEED, Fenetres, baseline_persistance, construire_fenetres,
)

METRIQUES = Path(__file__).resolve().parent / "model_metrics.json"

LIBELLES = {
    "capital_ratio": "Ratio de capital",
    "loans_to_deposits": "Crédits par rapport aux dépôts",
    "loans_growth": "Croissance des crédits",
}


def nouveau_modele() -> GradientBoostingRegressor:
    return GradientBoostingRegressor(
        # Perte absolue : robuste aux valeurs extrêmes (la perte quadratique
        # faisait moins bien que la référence). SHAP reste exact dans ce cas.
        # Réglage choisi sur la même validation croisée : léger optimisme possible.
        n_estimators=100, max_depth=2, learning_rate=0.05,
        subsample=0.8, loss="absolute_error", random_state=SEED,
    )


def aplatir(X: np.ndarray) -> np.ndarray:
    return X.reshape(len(X), -1)


def noms_colonnes() -> list[tuple[str, int]]:
    """(variable, année relative) dans l'ordre de `aplatir` : t-2, t-1, t."""
    return [(var, k - (LONGUEUR - 1)) for k in range(LONGUEUR) for var in FEATURES]


def entrainer(f: Fenetres) -> GradientBoostingRegressor:
    modele = nouveau_modele()
    modele.fit(aplatir(f.X), f.y - baseline_persistance(f))
    return modele


@lru_cache(maxsize=1)
def charger_modele() -> tuple[GradientBoostingRegressor, shap.TreeExplainer]:
    f = construire_fenetres(pd.read_csv(CLEAN))
    modele = entrainer(f)
    return modele, shap.TreeExplainer(modele)


def charger_metriques() -> dict | None:
    if not METRIQUES.exists():
        return None
    return json.loads(METRIQUES.read_text(encoding="utf-8"))


def prevoir_avec_explication(fenetre: np.ndarray) -> dict:
    """`fenetre` : tableau (3, 3) = 3 années × [ratio, crédits/dépôts, croissance].

    Retourne la variation prévue du ratio et la part de chaque variable
    (somme des 3 années), plus le détail par variable et par année.
    """
    modele, explainer = charger_modele()
    x = aplatir(fenetre[np.newaxis, ...])
    variation = float(modele.predict(x)[0])
    valeurs = explainer.shap_values(x)[0]
    base = float(np.ravel(explainer.expected_value)[0])

    detail = [
        {"variable": var, "annee_relative": rel, "contribution": float(v)}
        for (var, rel), v in zip(noms_colonnes(), valeurs)
    ]
    par_variable = []
    for var in FEATURES:
        total = sum(d["contribution"] for d in detail if d["variable"] == var)
        par_variable.append({
            "variable": var,
            "libelle": LIBELLES[var],
            "valeur_actuelle": float(fenetre[-1, FEATURES.index(var)]),
            "contribution": total,
        })
    return {
        "variation": variation,
        "valeur_de_base": base,
        "par_variable": par_variable,
        "detail": detail,
    }
