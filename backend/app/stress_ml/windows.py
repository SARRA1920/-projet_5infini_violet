"""Fenêtres de 3 ans, séparation train/test par banque et référence (baseline).

Entrée : bank_panel_clean.csv (voir prepare_panel.py)
Une fenêtre = 3 années consécutives d'un même bloc, avec les variables
capital_ratio, loans_to_deposits, loans_growth ; la cible est
`target_capital_ratio_next` de la dernière année de la fenêtre.

On n'utilise PAS les montants bruts (total_loans, ...) : leur échelle va des
petites banques à JPMorgan et dominerait l'apprentissage.

Usage (depuis backend/) :  python -m app.stress_ml.windows
"""
from dataclasses import dataclass

import numpy as np
import pandas as pd
from sklearn.model_selection import GroupShuffleSplit

from app.stress_ml.prepare_panel import CLEAN

FEATURES = ["capital_ratio", "loans_to_deposits", "loans_growth"]
TARGET = "target_capital_ratio_next"
LONGUEUR = 3
SEED = 42


@dataclass
class Fenetres:
    X: np.ndarray        # (n, LONGUEUR, nb_features)
    y: np.ndarray        # (n,)
    cert: np.ndarray     # banque de chaque fenêtre (pour la séparation)
    annee: np.ndarray    # année de la dernière ligne de la fenêtre

    def __len__(self) -> int:
        return len(self.y)

    def sous_ensemble(self, masque: np.ndarray) -> "Fenetres":
        return Fenetres(self.X[masque], self.y[masque], self.cert[masque], self.annee[masque])


def construire_fenetres(df: pd.DataFrame, longueur: int = LONGUEUR) -> Fenetres:
    X, y, cert, annee = [], [], [], []
    for _, bloc in df.sort_values(["block_id", "year"]).groupby("block_id"):
        valeurs = bloc[FEATURES].to_numpy(dtype=float)
        for fin in range(longueur - 1, len(bloc)):
            fenetre = valeurs[fin - longueur + 1: fin + 1]
            if np.isnan(fenetre).any():      # 1re ligne d'un bloc : croissance inconnue
                continue
            X.append(fenetre)
            y.append(bloc[TARGET].iloc[fin])
            cert.append(bloc["cert"].iloc[fin])
            annee.append(bloc["year"].iloc[fin])
    return Fenetres(np.array(X), np.array(y), np.array(cert), np.array(annee))


def separer_par_banque(f: Fenetres, test_size: float = 0.2, seed: int = SEED):
    """Séparation par cert (jamais par ligne) pour éviter toute fuite."""
    gss = GroupShuffleSplit(n_splits=1, test_size=test_size, random_state=seed)
    idx_train, idx_test = next(gss.split(f.X, f.y, groups=f.cert))
    masque = np.zeros(len(f), dtype=bool)
    masque[idx_train] = True
    return f.sous_ensemble(masque), f.sous_ensemble(~masque)


def metriques(y_vrai: np.ndarray, y_pred: np.ndarray) -> dict:
    err = y_pred - y_vrai
    return {"MAE": float(np.abs(err).mean()), "RMSE": float(np.sqrt((err ** 2).mean()))}


def baseline_persistance(f: Fenetres) -> np.ndarray:
    """Référence à battre : ratio de l'an prochain = ratio de cette année."""
    return f.X[:, -1, FEATURES.index("capital_ratio")]


def main() -> None:
    df = pd.read_csv(CLEAN)
    f = construire_fenetres(df)
    train, test = separer_par_banque(f)
    print(f"Fenêtres : {len(f)}  (banques : {len(set(f.cert))})")
    print(f"  train : {len(train)} fenêtres / {len(set(train.cert))} banques")
    print(f"  test  : {len(test)} fenêtres / {len(set(test.cert))} banques")
    assert not set(train.cert) & set(test.cert), "fuite : une banque est dans train ET test"
    for nom, part in (("train", train), ("test", test)):
        m = metriques(part.y, baseline_persistance(part))
        print(f"Baseline (ratio suivant = ratio actuel) {nom:5s} : MAE={m['MAE']:.3f}  RMSE={m['RMSE']:.3f}")


if __name__ == "__main__":
    main()
