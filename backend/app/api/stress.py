from fastapi import APIRouter, Depends, HTTPException

from app.api.deps import get_current_user
from app.models.models import User
from app.schemas.stress import (
    BankOut, CatalogueOut, CompareCase, CompareOut, CompareRequest, Contribution, ExactTerm,
    ExplainOut, ExplainRequest, ImportanceItem, ImportanceOut, ModelQuality, NotModeled,
    PointHistorique, PredictionOut, ScenarioOut, ScenarioParams, ShapDifference,
    StressRequest, StressResult, StressRow, VulnContribution, VulnQuality,
)
from app.services.stress import CAPITAL_THRESHOLD
from app.services.stress_banks import Banque, historique, liste_banques, trouver_banque
from app.services.stress_compare import decomposition, differences_shap
from app.services.stress_compare import phrase as phrase_comparaison
from app.services.stress_scenarios import (
    SCENARIO_PERSONNALISE, Parametres, ScenarioInconnuError, appliquer,
    charger_catalogue, resoudre, trouver_scenario,
)
from app.stress_ml.model import charger_metriques, prevoir_avec_explication
from app.stress_ml.vulnerability import charger as charger_vulnerabilite
from app.stress_ml.vulnerability import expliquer

router = APIRouter(prefix="/stress", tags=["stress"])

AVERTISSEMENT = (
    "Données historiques de banques américaines (milliers de dollars), à but "
    "pédagogique : ce ne sont pas des banques tunisiennes. Le modèle améliore "
    "très peu la référence « ratio suivant = ratio actuel » : à lire comme une indication."
)


def _bank_out(bank: Banque) -> BankOut:
    return BankOut(
        id=bank.cert,
        name=bank.name,
        bank_type=bank.bank_type.value,
        year=bank.year,
        total_loans=bank.total_loans,
        total_deposits=bank.total_deposits,
        equity_capital=bank.equity_capital,
        real_estate_share=bank.real_estate_share,
        capital_ratio=bank.capital_ratio,
        regulatory_ratio=bank.regulatory_ratio,
    )


@router.get("/banks", response_model=list[BankOut])
def list_banks(_: User = Depends(get_current_user)):
    """Banques du jeu de données encore actives, dans l'ordre du nom."""
    return [_bank_out(bank) for bank in liste_banques()]


@router.get("/scenarios", response_model=CatalogueOut)
def list_scenarios(_: User = Depends(get_current_user)):
    """Catalogue des scénarios (hypothèses pédagogiques) et scénarios non modélisés."""
    catalogue = charger_catalogue()
    return CatalogueOut(
        scenarios=[ScenarioOut(**s) for s in catalogue["scenarios"]],
        non_modelises=[NotModeled(**n) for n in catalogue["non_modelises"]],
        avertissement=catalogue["avertissement"],
    )


def _parametres_scenario(body: StressRequest) -> tuple[str, Parametres]:
    """Libellé et paramètres effectifs (après sévérité) d'une demande de scénario."""
    perso = None
    if body.scenario_id == SCENARIO_PERSONNALISE:
        if body.custom is None:
            raise HTTPException(status_code=422, detail="Le scénario personnalisé demande ses paramètres")
        perso = Parametres(body.custom.credit_loss, body.custom.real_estate_loss, body.custom.deposit_outflow)
        libelle = "Scénario personnalisé"
    else:
        try:
            libelle = trouver_scenario(body.scenario_id)["libelle"]
        except ScenarioInconnuError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
    return libelle, resoudre(body.scenario_id, body.severity, perso)


@router.post("/run", response_model=StressResult)
def run_stress(body: StressRequest, _: User = Depends(get_current_user)):
    """Applique un scénario à toutes les banques. Rien n'est enregistré."""
    libelle, params = _parametres_scenario(body)
    rows = [StressRow(**appliquer(bank, params)) for bank in liste_banques(body.real_estate_share)]
    return StressResult(
        scenario_id=body.scenario_id,
        scenario_label=libelle,
        severity=body.severity,
        applied=ScenarioParams(
            credit_loss=params.credit_loss,
            real_estate_loss=params.real_estate_loss,
            deposit_outflow=params.deposit_outflow,
        ),
        real_estate_share=body.real_estate_share,
        threshold=(CAPITAL_THRESHOLD * 100),
        below_count=sum(1 for row in rows if row.below_threshold),
        results=rows,
    )


def _phrase(contribs: list[dict], variation: float) -> str:
    """Résumé en français des contributions SHAP."""
    sens = "hausse" if variation >= 0 else "baisse"
    triees = sorted(contribs, key=lambda c: abs(c["contribution"]), reverse=True)
    principale = triees[0]
    direction = "tire le ratio vers le haut" if principale["contribution"] >= 0 else "tire le ratio vers le bas"
    texte = (
        f"Le modèle prévoit une {sens} de {abs(variation):.2f} point du ratio réglementaire. "
        f"Le facteur qui pèse le plus est « {principale['libelle'].lower()} » "
        f"({principale['contribution']:+.2f} point par rapport à une banque moyenne) : il {direction}."
    )
    return texte


@router.get("/predict/{bank_id}", response_model=PredictionOut)
def predict(bank_id: int, _: User = Depends(get_current_user)):
    """Prévision à un an du ratio réglementaire, avec explication SHAP."""
    bank = trouver_banque(bank_id)
    if bank is None:
        raise HTTPException(status_code=404, detail="Banque inconnue")
    res = prevoir_avec_explication(bank.fenetre)
    contribs = res["par_variable"]
    qualite = charger_metriques()
    return PredictionOut(
        bank_id=bank.cert,
        name=bank.name,
        year=bank.year,
        regulatory_ratio=bank.regulatory_ratio,
        predicted_ratio=bank.regulatory_ratio + res["variation"],
        predicted_change=res["variation"],
        base_change=res["valeur_de_base"],
        contributions=[Contribution(**c) for c in contribs],
        explanation=_phrase(contribs, res["variation"]),
        history=[PointHistorique(**p) for p in historique(bank.cert)],
        quality=ModelQuality(**qualite) if qualite else None,
        disclaimer=AVERTISSEMENT,
    )


AVERTISSEMENT_VULNERABILITE = (
    "Le verdict officiel est celui de la formule (fonds propres après pertes / prêts, seuil 8 %). "
    "Le modèle apprend cette règle sur des cas simulés : il sert à expliquer quels facteurs rapprochent "
    "une banque du seuil, pas à découvrir une règle nouvelle. Données américaines à but pédagogique."
)


def _caracteristiques(bank: Banque, params: Parametres, part_immobilier_pct) -> dict:
    """Entrées du classificateur de vulnérabilité pour une banque et un scénario."""
    return {
        "equity_to_loans": float(bank.capital_ratio * 100),
        "real_estate_share": float(part_immobilier_pct),
        "credit_loss": float(params.credit_loss),
        "real_estate_loss": float(params.real_estate_loss),
        "deposit_outflow": float(params.deposit_outflow),
        "loans_to_deposits": float(bank.total_loans / bank.total_deposits * 100) if bank.total_deposits else 0.0,
        "regulatory_ratio": bank.regulatory_ratio,
    }


def _phrase_vulnerabilite(probabilite: float, formule: bool, contribs: list[dict]) -> str:
    verdict = "sous le seuil" if formule else "au-dessus du seuil"
    texte = (
        f"Le modèle estime à {probabilite * 100:.0f} % le risque que la banque passe sous le seuil de 8 %. "
        f"La formule exacte la place {verdict}."
    )
    hausse = max(contribs, key=lambda c: c["contribution"])
    baisse = min(contribs, key=lambda c: c["contribution"])
    if hausse["contribution"] > 0.005:
        texte += (
            f" Ce qui la rapproche du seuil : « {hausse['libelle'].lower()} » à {hausse['valeur']:.1f} % "
            f"({hausse['contribution'] * 100:+.0f} points de probabilité)."
        )
    if baisse["contribution"] < -0.005:
        texte += (
            f" Ce qui la protège : « {baisse['libelle'].lower()} » à {baisse['valeur']:.1f} % "
            f"({baisse['contribution'] * 100:+.0f} points)."
        )
    return texte


@router.post("/explain", response_model=ExplainOut)
def explain(body: ExplainRequest, _: User = Depends(get_current_user)):
    """Pourquoi cette banque est-elle (ou non) vulnérable à ce scénario ? SHAP sur le classificateur."""
    bank = trouver_banque(body.bank_id)
    if bank is None:
        raise HTTPException(status_code=404, detail="Banque inconnue")
    libelle, params = _parametres_scenario(body)
    bank = bank.avec_part_immobilier(body.real_estate_share)
    resultat = appliquer(bank, params)
    res = expliquer(_caracteristiques(bank, params, body.real_estate_share))
    formule = resultat["below_threshold"]
    return ExplainOut(
        bank_id=bank.cert,
        name=bank.name,
        scenario_label=libelle,
        applied=ScenarioParams(
            credit_loss=params.credit_loss,
            real_estate_loss=params.real_estate_loss,
            deposit_outflow=params.deposit_outflow,
        ),
        formula_below_threshold=formule,
        ratio_after=resultat["ratio_after"],
        probability=res["probabilite"],
        base_probability=res["base"],
        model_agrees=(res["probabilite"] >= 0.5) == formule,
        contributions=[VulnContribution(**c) for c in res["contributions"]],
        explanation=_phrase_vulnerabilite(res["probabilite"], formule, res["contributions"]),
        quality=VulnQuality(**charger_vulnerabilite()["qualite"]),
        disclaimer=AVERTISSEMENT_VULNERABILITE,
    )


def _cas_comparaison(bank_id: int, selection, part_immobilier) -> dict:
    """Résultat exact + explication SHAP d'une banque pour un scénario donné."""
    bank = trouver_banque(bank_id)
    if bank is None:
        raise HTTPException(status_code=404, detail="Banque inconnue")
    libelle, params = _parametres_scenario(selection)
    bank = bank.avec_part_immobilier(part_immobilier)
    return {
        "bank": bank, "libelle": libelle, "params": params,
        "resultat": appliquer(bank, params),
        "shap": expliquer(_caracteristiques(bank, params, part_immobilier)),
    }


def _comparecase(cas: dict) -> CompareCase:
    r, p = cas["resultat"], cas["params"]
    return CompareCase(
        bank_id=cas["bank"].cert,
        bank_name=cas["bank"].name,
        scenario_label=cas["libelle"],
        applied=ScenarioParams(
            credit_loss=p.credit_loss, real_estate_loss=p.real_estate_loss, deposit_outflow=p.deposit_outflow,
        ),
        ratio_before=r["ratio_before"],
        ratio_after=r["ratio_after"],
        below_threshold=r["below_threshold"],
        loss=r["loss"],
        equity_after=r["equity_after"],
        recapitalisation=r["recapitalisation"],
        loans_to_deposits_after=r["loans_to_deposits_after"],
        probability=cas["shap"]["probabilite"],
    )


@router.post("/compare", response_model=CompareOut)
def compare(body: CompareRequest, _: User = Depends(get_current_user)):
    """Compare deux banques (même scénario) ou deux scénarios (même banque)."""
    if body.mode == "banks":
        if body.bank_b is None:
            raise HTTPException(status_code=422, detail="La comparaison de banques demande bank_b")
        a = _cas_comparaison(body.bank_a, body.scenario_a, body.real_estate_share)
        b = _cas_comparaison(body.bank_b, body.scenario_a, body.real_estate_share)
        nom_a, nom_b = a["bank"].name, b["bank"].name
        contexte = f"le scénario « {a['libelle']} »"
    else:
        if body.scenario_b is None:
            raise HTTPException(status_code=422, detail="La comparaison de scénarios demande scenario_b")
        a = _cas_comparaison(body.bank_a, body.scenario_a, body.real_estate_share)
        b = _cas_comparaison(body.bank_a, body.scenario_b, body.real_estate_share)
        nom_a, nom_b = a["libelle"], b["libelle"]
        contexte = f"la banque {a['bank'].name}"

    ra, rb = a["resultat"]["ratio_after"], b["resultat"]["ratio_after"]
    ecart = None if ra is None or rb is None else float(ra - rb)
    termes = decomposition((a["bank"], a["params"]), (b["bank"], b["params"]))
    if ecart is None or abs(ecart) < 0.005:
        plus_expose = "equal"
    else:
        plus_expose = "a" if ecart < 0 else "b"   # ratio après choc plus bas = plus exposé
    return CompareOut(
        mode=body.mode,
        a=_comparecase(a),
        b=_comparecase(b),
        ratio_after_gap=ecart,
        more_exposed=plus_expose,
        exact_terms=[ExactTerm(**t) for t in termes],
        shap_differences=[
            ShapDifference(**d) for d in differences_shap(a["shap"]["contributions"], b["shap"]["contributions"])
        ],
        explanation=phrase_comparaison(
            body.mode, nom_a, nom_b, contexte,
            None if ra is None else float(ra), None if rb is None else float(rb),
            a["resultat"]["below_threshold"], b["resultat"]["below_threshold"], termes,
        ),
        disclaimer=AVERTISSEMENT_VULNERABILITE,
    )


@router.get("/vulnerability/importance", response_model=ImportanceOut)
def vulnerability_importance(_: User = Depends(get_current_user)):
    """Explication globale : quelles variables comptent le plus pour tout le modèle."""
    m = charger_vulnerabilite()
    return ImportanceOut(
        importance=[ImportanceItem(**d) for d in m["importance"]],
        quality=VulnQuality(**m["qualite"]),
        disclaimer=AVERTISSEMENT_VULNERABILITE,
    )
