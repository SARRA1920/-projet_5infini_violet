from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field


class BankOut(BaseModel):
    """Banque du jeu de données (montants en milliers de dollars)."""
    id: int                       # numéro d'institution (cert) du jeu de données
    name: str
    bank_type: str
    year: int                     # dernière année du profil
    total_loans: Decimal
    total_deposits: Decimal
    equity_capital: Decimal
    real_estate_share: Decimal    # fraction : hypothèse, absente du jeu de données
    capital_ratio: Decimal        # fonds propres / crédits, en fraction
    regulatory_ratio: float       # ratio réglementaire du jeu, en points de %


class ScenarioParams(BaseModel):
    """Pourcentages : 10 signifie 10 %."""
    credit_loss: Decimal = Field(default=Decimal(0), ge=0, le=100)
    real_estate_loss: Decimal = Field(default=Decimal(0), ge=0, le=100)
    deposit_outflow: Decimal = Field(default=Decimal(0), ge=0, le=100)


class ScenarioOut(ScenarioParams):
    id: str
    libelle: str
    description: str


class NotModeled(BaseModel):
    id: str
    libelle: str
    raison: str


class CatalogueOut(BaseModel):
    scenarios: list[ScenarioOut]
    non_modelises: list[NotModeled]
    avertissement: str


class StressRequest(BaseModel):
    # Identifiant du catalogue, ou "custom" avec `custom` renseigné.
    scenario_id: str
    # Sévérité en % : 100 = le scénario tel que défini, 200 = deux fois plus fort.
    severity: Decimal = Field(default=Decimal(100), ge=0, le=300)
    custom: ScenarioParams | None = None
    # Part immobilière des prêts, en % (hypothèse utilisée pour les pertes immobilières).
    real_estate_share: Decimal = Field(default=Decimal("40"), ge=0, le=100)


class StressRow(BaseModel):
    bank_id: int
    name: str
    bank_type: str
    loss_credit: Decimal
    loss_real_estate: Decimal
    loss: Decimal
    equity_before: Decimal
    equity_after: Decimal
    ratio_before: Decimal
    ratio_after: Decimal | None
    below_threshold: bool
    recapitalisation: Decimal      # fonds propres à ajouter pour revenir au seuil
    deposits_after: Decimal
    loans_to_deposits_before: Decimal | None   # en %
    loans_to_deposits_after: Decimal | None


class StressResult(BaseModel):
    scenario_id: str
    scenario_label: str
    severity: Decimal
    applied: ScenarioParams        # paramètres effectifs après sévérité
    real_estate_share: Decimal
    threshold: Decimal
    below_count: int
    results: list[StressRow]


class ExplainRequest(StressRequest):
    bank_id: int


class ScenarioSelection(BaseModel):
    """Scénario choisi : identifiant du catalogue (ou "custom"), sévérité, paramètres perso."""
    scenario_id: str
    severity: Decimal = Field(default=Decimal(100), ge=0, le=300)
    custom: ScenarioParams | None = None


class CompareRequest(BaseModel):
    # "banks" : deux banques, même scénario (scenario_a). "scenarios" : deux scénarios, même banque (bank_a).
    mode: Literal["banks", "scenarios"]
    bank_a: int
    bank_b: int | None = None
    scenario_a: ScenarioSelection
    scenario_b: ScenarioSelection | None = None
    real_estate_share: Decimal = Field(default=Decimal("40"), ge=0, le=100)


class CompareCase(BaseModel):
    bank_id: int
    bank_name: str
    scenario_label: str
    applied: ScenarioParams
    ratio_before: Decimal
    ratio_after: Decimal | None
    below_threshold: bool
    loss: Decimal
    equity_after: Decimal
    recapitalisation: Decimal
    loans_to_deposits_after: Decimal | None
    probability: float                  # risque estimé par le modèle de vulnérabilité


class ExactTerm(BaseModel):
    terme: str
    libelle: str
    valeur_a: float
    valeur_b: float
    effet_sur_ratio: float              # en points de ratio après choc (A - B)


class ShapDifference(BaseModel):
    variable: str
    libelle: str
    contribution_a: float
    contribution_b: float
    difference: float                   # en points de probabilité (A - B)


class CompareOut(BaseModel):
    mode: str
    a: CompareCase
    b: CompareCase
    ratio_after_gap: float | None       # ratio après choc de A moins celui de B (points)
    more_exposed: Literal["a", "b", "equal"]
    exact_terms: list[ExactTerm]
    shap_differences: list[ShapDifference]
    explanation: str
    disclaimer: str


class VulnContribution(BaseModel):
    variable: str
    libelle: str
    valeur: float                 # valeur de la variable pour ce cas (en %)
    contribution: float           # en points de probabilité (+ : rapproche du seuil)


class VulnQuality(BaseModel):
    methode: str
    cas_simules: int
    banques_test: int
    part_vulnerables: float
    exactitude: float
    exactitude_reference: float
    f1: float
    auc: float


class ExplainOut(BaseModel):
    bank_id: int
    name: str
    scenario_label: str
    applied: ScenarioParams
    formula_below_threshold: bool        # verdict officiel (formule)
    ratio_after: Decimal | None
    probability: float                   # probabilité de vulnérabilité estimée par le modèle
    base_probability: float              # probabilité moyenne avant explication
    model_agrees: bool
    contributions: list[VulnContribution]
    explanation: str
    quality: VulnQuality
    disclaimer: str


class ImportanceItem(BaseModel):
    variable: str
    libelle: str
    importance: float


class ImportanceOut(BaseModel):
    importance: list[ImportanceItem]
    quality: VulnQuality
    disclaimer: str


class Contribution(BaseModel):
    variable: str
    libelle: str
    valeur_actuelle: float
    contribution: float           # en points de ratio (SHAP, somme des 3 années)


class PointHistorique(BaseModel):
    year: int
    capital_ratio: float


class ModelQuality(BaseModel):
    methode: str
    fenetres: int
    banques: int
    mae_modele: float
    mae_reference: float
    gain_mae_pct: float
    genere_le: str


class PredictionOut(BaseModel):
    bank_id: int
    name: str
    year: int
    regulatory_ratio: float
    predicted_ratio: float        # ratio réglementaire prévu pour l'année suivante
    predicted_change: float       # variation prévue, en points
    base_change: float            # variation moyenne du modèle avant explication
    contributions: list[Contribution]
    explanation: str
    history: list[PointHistorique]
    quality: ModelQuality | None
    disclaimer: str
