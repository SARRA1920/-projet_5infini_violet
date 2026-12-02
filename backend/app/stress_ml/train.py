"""Évalue le modèle de production et écrit model_metrics.json.

Évaluation : validation croisée par banque (5 plis), jamais par ligne.
Le fichier JSON est lu par l'API pour afficher la qualité réelle du modèle.

Usage (depuis backend/) :  python -m app.stress_ml.train
"""
import json
from datetime import date

import numpy as np
import pandas as pd
from sklearn.model_selection import GroupKFold

from app.stress_ml.model import METRIQUES, aplatir, entrainer
from app.stress_ml.prepare_panel import CLEAN
from app.stress_ml.windows import baseline_persistance, construire_fenetres


def evaluer(plis: int = 5) -> dict:
    f = construire_fenetres(pd.read_csv(CLEAN))
    err_modele = np.zeros(len(f))
    err_ref = np.zeros(len(f))
    for idx_train, idx_test in GroupKFold(n_splits=plis).split(f.X, f.y, groups=f.cert):
        masque = np.zeros(len(f), dtype=bool)
        masque[idx_train] = True
        train, test = f.sous_ensemble(masque), f.sous_ensemble(~masque)
        modele = entrainer(train)
        pred = baseline_persistance(test) + modele.predict(aplatir(test.X))
        err_modele[idx_test] = pred - test.y
        err_ref[idx_test] = baseline_persistance(test) - test.y
    mae_modele = float(np.abs(err_modele).mean())
    mae_ref = float(np.abs(err_ref).mean())
    return {
        "methode": "validation croisée par banque, 5 plis",
        "fenetres": len(f),
        "banques": int(len(set(f.cert))),
        "mae_modele": round(mae_modele, 4),
        "mae_reference": round(mae_ref, 4),
        "rmse_modele": round(float(np.sqrt((err_modele ** 2).mean())), 4),
        "rmse_reference": round(float(np.sqrt((err_ref ** 2).mean())), 4),
        "gain_mae_pct": round((1 - mae_modele / mae_ref) * 100, 2),
        "genere_le": date.today().isoformat(),
    }


def main() -> None:
    metriques = evaluer()
    METRIQUES.write_text(json.dumps(metriques, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(metriques, indent=2, ensure_ascii=False))
    print(f"Écrit : {METRIQUES}")


if __name__ == "__main__":
    main()
