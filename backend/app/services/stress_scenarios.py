"""Scénarios de stress : un scénario = pertes crédit + pertes immobilières + retrait de dépôts.

Le catalogue vient de data/stress/scenarios.json (hypothèses pédagogiques).
Les pertes réutilisent `loss_amount` de services/stress.py : un scénario qui ne
contient qu'un choc crédit ou qu'un choc immobilier donne exactement le même
résultat qu'`apply_shock`.

Les pertes crédit et immobilières sont additionnées (hypothèse : pas de recoupement).
Le retrait de dépôts n'agit pas sur les fonds propres : il alimente deux
indicateurs séparés (crédits / dépôts et besoin de financement).
"""
import json
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache
from pathlib import Path

from app.services.stress import CAPITAL_THRESHOLD, loss_amount
from app.services.stress_banks import Banque

CATALOGUE = Path(__file__).resolve().parent.parent / "data" / "stress" / "scenarios.json"
SCENARIO_PERSONNALISE = "custom"

CENT = Decimal("100")
DEUX = Decimal("0.01")


class ScenarioInconnuError(ValueError):
    """Identifiant de scénario absent du catalogue."""


@dataclass(frozen=True)
class Parametres:
    """Pourcentages (10 pour 10 %), après application de la sévérité."""
    credit_loss: Decimal
    real_estate_loss: Decimal
    deposit_outflow: Decimal


@lru_cache(maxsize=1)
def charger_catalogue() -> dict:
    return json.loads(CATALOGUE.read_text(encoding="utf-8"))


def trouver_scenario(scenario_id: str) -> dict:
    for scenario in charger_catalogue()["scenarios"]:
        if scenario["id"] == scenario_id:
            return scenario
    raise ScenarioInconnuError(f"Scénario inconnu : {scenario_id}")


def _borne(valeur: Decimal) -> Decimal:
    return max(Decimal(0), min(CENT, valeur))


def resoudre(scenario_id: str, severite_pct: Decimal, perso: Parametres | None = None) -> Parametres:
    """Paramètres effectifs : base du scénario × sévérité / 100, bornés à [0, 100] %.

    Pour le scénario personnalisé, les paramètres sont ceux de l'utilisateur
    (la sévérité s'applique aussi).
    """
    if scenario_id == SCENARIO_PERSONNALISE:
        if perso is None:
            raise ScenarioInconnuError("Un scénario personnalisé demande ses paramètres")
        base = perso
    else:
        s = trouver_scenario(scenario_id)
        base = Parametres(
            Decimal(str(s["credit_loss"])),
            Decimal(str(s["real_estate_loss"])),
            Decimal(str(s["deposit_outflow"])),
        )
    facteur = severite_pct / CENT
    return Parametres(
        _borne(base.credit_loss * facteur),
        _borne(base.real_estate_loss * facteur),
        _borne(base.deposit_outflow * facteur),
    )


def _q(valeur: Decimal) -> Decimal:
    return valeur.quantize(DEUX, rounding=ROUND_HALF_UP)


def _points(fraction: Decimal) -> Decimal:
    return _q(fraction * CENT)


def appliquer(banque: Banque, p: Parametres) -> dict:
    """Résultat du scénario pour une banque. Rien n'est enregistré."""
    perte_credit = loss_amount(banque, "credit", p.credit_loss)
    perte_immo = loss_amount(banque, "real_estate", p.real_estate_loss)
    perte = perte_credit + perte_immo
    fonds_apres = _q(banque.equity_capital - perte)
    prets = banque.total_loans
    ratio_apres = fonds_apres / prets if prets else None

    depots_apres = _q(banque.total_deposits * (CENT - p.deposit_outflow) / CENT)
    l2d_avant = prets / banque.total_deposits if banque.total_deposits else None
    l2d_apres = prets / depots_apres if depots_apres else None
    # Fonds propres à ajouter pour revenir au seuil (0 si la banque tient).
    recap = max(Decimal(0), _q(CAPITAL_THRESHOLD * prets - fonds_apres)) if prets else Decimal(0)

    return {
        "bank_id": banque.cert,
        "name": banque.name,
        "bank_type": banque.bank_type.value,
        "loss_credit": perte_credit,
        "loss_real_estate": perte_immo,
        "loss": perte,
        "equity_before": banque.equity_capital,
        "equity_after": fonds_apres,
        "ratio_before": _points(banque.capital_ratio),
        "ratio_after": None if ratio_apres is None else _points(ratio_apres),
        "below_threshold": ratio_apres is not None and ratio_apres < CAPITAL_THRESHOLD,
        "recapitalisation": recap,
        "deposits_after": depots_apres,
        "loans_to_deposits_before": None if l2d_avant is None else _points(l2d_avant),
        "loans_to_deposits_after": None if l2d_apres is None else _points(l2d_apres),
    }
