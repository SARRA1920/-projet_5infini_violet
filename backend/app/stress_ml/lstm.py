"""Expérience LSTM : même données, mêmes plis que le modèle de production.

Le LSTM lit les 3 années (ratio, crédits/dépôts, croissance) et prédit la
VARIATION du ratio d'une année à l'autre, comme le gradient boosting.

PyTorch n'est PAS dans requirements.txt (il alourdit l'image Docker) : ce script
se lance en local, là où torch est installé.

Usage (depuis backend/) :  python -m app.stress_ml.lstm
"""
import json

import numpy as np
import pandas as pd
import torch
from sklearn.model_selection import GroupKFold, GroupShuffleSplit
from torch import nn

from app.stress_ml.prepare_panel import CLEAN
from app.stress_ml.windows import SEED, Fenetres, baseline_persistance, construire_fenetres

torch.set_num_threads(2)


class ReseauLSTM(nn.Module):
    def __init__(self, nb_features: int = 3, cachees: int = 16):
        super().__init__()
        self.lstm = nn.LSTM(nb_features, cachees, batch_first=True)
        self.sortie = nn.Linear(cachees, 1)

    def forward(self, x):
        sortie, _ = self.lstm(x)
        return self.sortie(sortie[:, -1, :]).squeeze(-1)


def _tenseur(a):
    return torch.tensor(a, dtype=torch.float32)


def entrainer_lstm(train: Fenetres, epoques: int = 80, patience: int = 10, seed: int = SEED):
    """Entraîne un LSTM ; 15 % des banques du train servent à l'arrêt anticipé."""
    torch.manual_seed(seed)
    np.random.seed(seed)
    variation = train.y - baseline_persistance(train)

    idx_fit, idx_val = next(GroupShuffleSplit(1, test_size=0.15, random_state=seed).split(train.X, variation, groups=train.cert))
    moyenne = train.X[idx_fit].reshape(-1, train.X.shape[2]).mean(axis=0)
    ecart = train.X[idx_fit].reshape(-1, train.X.shape[2]).std(axis=0) + 1e-8

    Xf, yf = _tenseur((train.X[idx_fit] - moyenne) / ecart), _tenseur(variation[idx_fit])
    Xv, yv = _tenseur((train.X[idx_val] - moyenne) / ecart), _tenseur(variation[idx_val])

    reseau = ReseauLSTM()
    opt = torch.optim.Adam(reseau.parameters(), lr=0.01, weight_decay=1e-4)
    perte = nn.L1Loss()
    meilleure, meilleur_etat, sans_progres = float("inf"), None, 0
    for _ in range(epoques):
        reseau.train()
        ordre = torch.randperm(len(Xf))
        for i in range(0, len(Xf), 64):
            lot = ordre[i: i + 64]
            opt.zero_grad()
            perte(reseau(Xf[lot]), yf[lot]).backward()
            opt.step()
        reseau.eval()
        with torch.no_grad():
            val = perte(reseau(Xv), yv).item()
        if val < meilleure - 1e-4:
            meilleure, sans_progres = val, 0
            meilleur_etat = {k: v.clone() for k, v in reseau.state_dict().items()}
        else:
            sans_progres += 1
            if sans_progres >= patience:
                break
    reseau.load_state_dict(meilleur_etat)
    reseau.eval()
    return reseau, moyenne, ecart


def predire_variation(modele, X: np.ndarray) -> np.ndarray:
    reseau, moyenne, ecart = modele
    with torch.no_grad():
        return reseau(_tenseur((X - moyenne) / ecart)).numpy()


def evaluer(plis: int = 5, graines=(0, 1, 2)) -> dict:
    f = construire_fenetres(pd.read_csv(CLEAN))
    err_lstm = {g: np.zeros(len(f)) for g in graines}
    err_ref = np.zeros(len(f))
    for idx_train, idx_test in GroupKFold(n_splits=plis).split(f.X, f.y, groups=f.cert):
        masque = np.zeros(len(f), dtype=bool)
        masque[idx_train] = True
        train, test = f.sous_ensemble(masque), f.sous_ensemble(~masque)
        err_ref[idx_test] = baseline_persistance(test) - test.y
        for g in graines:
            modele = entrainer_lstm(train, seed=SEED + g)
            pred = baseline_persistance(test) + predire_variation(modele, test.X)
            err_lstm[g][idx_test] = pred - test.y
    mae_ref = float(np.abs(err_ref).mean())
    maes = [float(np.abs(e).mean()) for e in err_lstm.values()]
    return {
        "methode": "validation croisée par banque, 5 plis, LSTM 16 unités",
        "graines": list(graines),
        "mae_reference": round(mae_ref, 4),
        "mae_lstm_par_graine": [round(m, 4) for m in maes],
        "mae_lstm_moyenne": round(float(np.mean(maes)), 4),
        "gain_vs_reference_pct": round((1 - float(np.mean(maes)) / mae_ref) * 100, 2),
    }


def main() -> None:
    print(json.dumps(evaluer(), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
