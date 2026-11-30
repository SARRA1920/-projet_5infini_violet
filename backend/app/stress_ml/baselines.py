"""Étape 1 : modèles simples pour savoir si les données apportent quelque chose.

Compare, sur les mêmes fenêtres :
  - persistance : ratio suivant = ratio actuel (la référence)
  - Ridge        sur les 9 valeurs de la fenêtre
  - gradient boosting (scikit-learn) sur les mêmes 9 valeurs

Les modèles prédisent la VARIATION (cible - ratio actuel), puis on la rajoute
au ratio actuel : le ratio bouge peu d'une année à l'autre, c'est plus facile
à apprendre que la valeur absolue.

Deux évaluations :
  - test fixe (28 banques) : le même découpage que windows.py
  - validation croisée par banque (5 plis, toutes les banques) : plus stable,
    car 28 banques de test donnent un résultat bruité.

Usage (depuis backend/) :  python -m app.stress_ml.baselines
"""
import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingRegressor
from sklearn.linear_model import Ridge
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from app.stress_ml.prepare_panel import CLEAN
from app.stress_ml.windows import (
    FEATURES, SEED, Fenetres, baseline_persistance, construire_fenetres,
    metriques, separer_par_banque,
)

IDX_RATIO = FEATURES.index("capital_ratio")


def aplatir(f: Fenetres) -> np.ndarray:
    return f.X.reshape(len(f), -1)


def modeles() -> dict:
    return {
        "Ridge": make_pipeline(StandardScaler(), Ridge(alpha=10.0)),
        "Gradient boosting": GradientBoostingRegressor(
            n_estimators=200, max_depth=3, learning_rate=0.05,
            subsample=0.8, loss="absolute_error", random_state=SEED,
        ),
    }


def predire(modele, train: Fenetres, test: Fenetres) -> np.ndarray:
    """Entraîne sur la variation, renvoie le ratio prédit pour `test`."""
    variation = train.y - baseline_persistance(train)
    modele.fit(aplatir(train), variation)
    return baseline_persistance(test) + modele.predict(aplatir(test))


def evaluer_test_fixe(f: Fenetres) -> dict:
    train, test = separer_par_banque(f)
    res = {"Persistance (référence)": metriques(test.y, baseline_persistance(test))}
    for nom, modele in modeles().items():
        res[nom] = metriques(test.y, predire(modele, train, test))
    return res


def evaluer_validation_croisee(f: Fenetres, plis: int = 5) -> dict:
    erreurs = {"Persistance (référence)": np.zeros(len(f))}
    for nom in modeles():
        erreurs[nom] = np.zeros(len(f))
    for idx_train, idx_test in GroupKFold(n_splits=plis).split(f.X, f.y, groups=f.cert):
        masque = np.zeros(len(f), dtype=bool)
        masque[idx_train] = True
        train, test = f.sous_ensemble(masque), f.sous_ensemble(~masque)
        erreurs["Persistance (référence)"][idx_test] = baseline_persistance(test) - test.y
        for nom, modele in modeles().items():
            erreurs[nom][idx_test] = predire(modele, train, test) - test.y
    return {
        nom: {"MAE": float(np.abs(e).mean()), "RMSE": float(np.sqrt((e ** 2).mean()))}
        for nom, e in erreurs.items()
    }


def afficher(titre: str, res: dict) -> None:
    ref = res["Persistance (référence)"]["MAE"]
    print(f"\n{titre}")
    print(f"  {'modèle':26s} {'MAE':>7s} {'RMSE':>7s} {'MAE vs réf.':>12s}")
    for nom, m in res.items():
        gain = (1 - m["MAE"] / ref) * 100
        print(f"  {nom:26s} {m['MAE']:7.3f} {m['RMSE']:7.3f} {gain:+11.1f}%")


def main() -> None:
    f = construire_fenetres(pd.read_csv(CLEAN))
    print(f"{len(f)} fenêtres, {len(set(f.cert))} banques")
    afficher("Test fixe (28 banques)", evaluer_test_fixe(f))
    afficher("Validation croisée par banque (5 plis)", evaluer_validation_croisee(f))


if __name__ == "__main__":
    main()
