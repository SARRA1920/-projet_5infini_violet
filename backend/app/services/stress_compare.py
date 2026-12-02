"""Comparaison de deux cas de stress : deux banques (même scénario) ou deux scénarios (même banque).

Deux explications complémentaires de l'écart :
  - décomposition EXACTE de la formule du seuil, terme par terme (aucun modèle) ;
  - écarts de contribution SHAP (explication du modèle de vulnérabilité).

Formule (points de %, comme apply_shock) :
  ratio après = fonds propres/prêts - pertes crédit - part immobilière × perte immobilière / 100
"""
from decimal import Decimal

from app.services.stress_banks import Banque
from app.services.stress_scenarios import Parametres

CENT = Decimal(100)

TERMES = {
    "fonds_propres": "Fonds propres de départ (fonds propres / prêts)",
    "pertes_credit": "Pertes sur les crédits",
    "pertes_immobilieres": "Pertes immobilières (part immobilière × perte)",
}


def _termes(banque: Banque, p: Parametres) -> dict[str, Decimal]:
    """Chaque terme en points de % des prêts ; les pertes sont comptées positives."""
    return {
        "fonds_propres": banque.capital_ratio * CENT,
        "pertes_credit": p.credit_loss,
        "pertes_immobilieres": banque.real_estate_share * CENT * p.real_estate_loss / CENT,
    }


def ratio_apres_exact(banque: Banque, p: Parametres) -> Decimal:
    t = _termes(banque, p)
    return t["fonds_propres"] - t["pertes_credit"] - t["pertes_immobilieres"]


def decomposition(a: tuple[Banque, Parametres], b: tuple[Banque, Parametres]) -> list[dict]:
    """Contribution de chaque terme à l'écart de ratio après choc (A - B).

    La somme des effets vaut exactement ratio_apres(A) - ratio_apres(B).
    """
    ta, tb = _termes(*a), _termes(*b)
    lignes = []
    for cle, libelle in TERMES.items():
        ecart = ta[cle] - tb[cle]
        effet = ecart if cle == "fonds_propres" else -ecart   # une perte plus grande baisse le ratio
        lignes.append({
            "terme": cle, "libelle": libelle,
            "valeur_a": float(ta[cle]), "valeur_b": float(tb[cle]),
            "effet_sur_ratio": float(effet),
        })
    return sorted(lignes, key=lambda d: abs(d["effet_sur_ratio"]), reverse=True)


def differences_shap(contribs_a: list[dict], contribs_b: list[dict]) -> list[dict]:
    """Contribution SHAP de A moins celle de B, par variable, triée par importance."""
    par_b = {c["variable"]: c for c in contribs_b}
    lignes = [
        {
            "variable": c["variable"], "libelle": c["libelle"],
            "contribution_a": c["contribution"], "contribution_b": par_b[c["variable"]]["contribution"],
            "difference": c["contribution"] - par_b[c["variable"]]["contribution"],
        }
        for c in contribs_a
    ]
    return sorted(lignes, key=lambda d: abs(d["difference"]), reverse=True)


def phrase(mode: str, nom_a: str, nom_b: str, contexte: str, ratio_a: float | None, ratio_b: float | None,
           sous_a: bool, sous_b: bool, termes: list[dict]) -> str:
    """Résumé en français : qui est le plus exposé, et pourquoi (décomposition exacte)."""
    if ratio_a is None or ratio_b is None:
        return "Ratio après choc indisponible pour l'un des cas."
    ecart = ratio_a - ratio_b
    if abs(ecart) < 0.005:
        texte = f"{nom_a} et {nom_b} ont le même ratio après choc ({ratio_a:.2f} %) pour {contexte}."
    else:
        plus_expose, moins_expose = (nom_a, nom_b) if ecart < 0 else (nom_b, nom_a)
        texte = (
            f"{plus_expose} est plus exposé(e) que {moins_expose} pour {contexte} : ratio après choc "
            f"{ratio_a:.2f} % contre {ratio_b:.2f} % ({abs(ecart):.2f} point d'écart)."
        )
    verdicts = {(True, True): "Les deux passent sous le seuil de 8 %.",
                (False, False): "Les deux restent au-dessus du seuil de 8 %.",
                (True, False): f"Selon la formule, {nom_a} passe sous le seuil de 8 %, pas {nom_b}.",
                (False, True): f"Selon la formule, {nom_b} passe sous le seuil de 8 %, pas {nom_a}."}
    texte += " " + verdicts[(sous_a, sous_b)]
    principal = termes[0]
    if abs(principal["effet_sur_ratio"]) >= 0.005:
        sens = "en faveur de" if principal["effet_sur_ratio"] > 0 else "en défaveur de"
        texte += (
            f" Terme qui explique le plus l'écart : « {principal['libelle'].lower()} » "
            f"({principal['effet_sur_ratio']:+.2f} point {sens} {nom_a})."
        )
    return texte
