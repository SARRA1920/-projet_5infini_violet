"""Préparation du panel bancaire pour le LSTM de stress testing.

Lit  backend/app/data/stress/bank_panel.csv
Écrit backend/app/data/stress/bank_panel_clean.csv

Données : panel de banques américaines (style FDIC), montants en milliers de
dollars. C'est un jeu d'ENTRAÎNEMENT : ce ne sont pas des bilans de banques
tunisiennes.

Attention : `capital_ratio` est un ratio réglementaire (en points de %), ce
n'est PAS le ratio fonds propres / crédits calculé par `apply_shock`
(services/stress.py). Les deux ne doivent pas être confondus.

Usage (depuis backend/) :  python -m app.stress_ml.prepare_panel
"""
from pathlib import Path

import pandas as pd

DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "stress"
SOURCE = DATA_DIR / "bank_panel.csv"
CLEAN = DATA_DIR / "bank_panel_clean.csv"

# --- Seuils de nettoyage (documentés pour pouvoir être discutés en équipe) ---
RATIO_MAX = 30.0          # capital_ratio / cible > 30 % : profils spéciaux (courtiers, cartes...)
L2D_MAX = 2.5             # crédits / dépôts > 2,5 : banques de cartes ou de trust
GROWTH_MIN = -0.5         # croissance des crédits hors de [-50 %, +100 %] :
GROWTH_MAX = 1.0          # fusion / changement de charte, pas une vraie croissance

COLONNES = [
    "cert", "name", "charter_class", "block_id", "year", "capital_ratio",
    "loans_to_deposits", "loans_growth", "target_capital_ratio_next",
    "total_loans", "total_deposits", "equity_capital",
]


def charger(chemin: Path = SOURCE) -> pd.DataFrame:
    df = pd.read_csv(chemin)
    manquantes = set(COLONNES) - set(df.columns)
    if manquantes:
        raise ValueError(f"Colonnes manquantes : {sorted(manquantes)}")
    return df.sort_values(["cert", "block_id", "year"]).reset_index(drop=True)


def verifier_coherence(df: pd.DataFrame) -> dict:
    """Contrôles qui ne modifient rien : doublons, années, cible = ratio suivant."""
    out = {"doublons_block_annee": int(df.duplicated(["block_id", "year"]).sum())}
    suivant = df.groupby("block_id")["capital_ratio"].shift(-1)
    comparable = suivant.notna()
    ecart = (suivant[comparable] - df.loc[comparable, "target_capital_ratio_next"]).abs()
    out["cibles_differentes_du_ratio_suivant"] = int((ecart > 0.011).sum())
    return out


def nettoyer(df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Retourne (panel nettoyé, rapport des lignes retirées / blocs coupés)."""
    rapport = {"lignes_initiales": len(df)}
    df = df.copy()

    # 1) Lignes à valeurs extrêmes : retirées (cible comprise : on n'écrête pas
    #    une cible, on évite d'apprendre sur des profils non représentatifs).
    extreme_ratio = (df["capital_ratio"] > RATIO_MAX) | (df["target_capital_ratio_next"] > RATIO_MAX)
    extreme_l2d = df["loans_to_deposits"] > L2D_MAX
    rapport["retirees_ratio_extreme"] = int(extreme_ratio.sum())
    rapport["retirees_l2d_extreme_seul"] = int((extreme_l2d & ~extreme_ratio).sum())
    df = df[~(extreme_ratio | extreme_l2d)]
    df = df.sort_values(["block_id", "year"]).reset_index(drop=True)

    # 2) Sauts de croissance des crédits : ce sont des fusions, on coupe le bloc
    #    à cet endroit (la ligne est conservée, mais devient début de bloc).
    saut = (df["loans_growth"] < GROWTH_MIN) | (df["loans_growth"] > GROWTH_MAX)
    rapport["coupures_saut_croissance"] = int(saut.sum())

    # 3) Recalcul des blocs : nouvelle coupure si saut OU trou d'années
    #    (créé par les retraits ci-dessus). Les homonymes de certs différents
    #    restent séparés car on part toujours de `block_id` d'origine.
    trou = df.groupby("block_id")["year"].diff().fillna(1) != 1
    rapport["coupures_trou_annees"] = int(trou.sum())
    coupure = saut | trou
    sous_bloc = coupure.groupby(df["block_id"]).cumsum().astype(int)
    df["block_id"] = df["block_id"].astype(str) + "_s" + sous_bloc.astype(str)

    # 4) Début de bloc : la croissance n'est pas calculable (ou n'a pas de sens).
    debut = df.groupby("block_id").cumcount() == 0
    df.loc[debut | coupure, "loans_growth"] = float("nan")

    # 5) Blocs trop courts pour une fenêtre de 3 ans + une cible : retirés.
    taille = df.groupby("block_id")["year"].transform("size")
    trop_court = taille < 3
    rapport["retirees_blocs_trop_courts"] = int(trop_court.sum())
    df = df[~trop_court]

    rapport["lignes_finales"] = len(df)
    rapport["blocs_finaux"] = int(df["block_id"].nunique())
    rapport["banques_finales"] = int(df["cert"].nunique())
    return df.reset_index(drop=True), rapport


def main() -> None:
    df = charger()
    print("Contrôles :", verifier_coherence(df))
    propre, rapport = nettoyer(df)
    for cle, val in rapport.items():
        print(f"  {cle:32s} {val}")
    propre.to_csv(CLEAN, index=False)
    print(f"Écrit : {CLEAN}")


if __name__ == "__main__":
    main()
