"""Tests du stress testing sur le panel bancaire : nettoyage, fenêtres, API."""
from decimal import Decimal

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_current_user
from app.main import app
from app.services.stress import apply_shock
from app.services.stress_banks import liste_banques, trouver_banque
from app.services.stress_compare import decomposition, differences_shap, ratio_apres_exact
from app.services.stress_scenarios import (
    Parametres, ScenarioInconnuError, appliquer, charger_catalogue, resoudre,
)
from app.stress_ml.prepare_panel import CLEAN, COLONNES, L2D_MAX, RATIO_MAX, nettoyer
from app.stress_ml.vulnerability import charger as charger_vuln
from app.stress_ml.vulnerability import etiquette, expliquer
from app.stress_ml.windows import (
    LONGUEUR, baseline_persistance, construire_fenetres, separer_par_banque,
)

pytestmark = pytest.mark.skipif(not CLEAN.exists(), reason="bank_panel_clean.csv absent")


@pytest.fixture(scope="module")
def panel():
    return pd.read_csv(CLEAN)


@pytest.fixture
def client():
    app.dependency_overrides[get_current_user] = lambda: object()
    yield TestClient(app)
    app.dependency_overrides.clear()


def _ligne(cert, annee, ratio=10.0, l2d=0.8, croissance=0.05, bloc=None):
    return {
        "cert": cert, "name": f"Banque {cert}", "charter_class": "N",
        "block_id": bloc or f"{cert}_1", "year": annee, "capital_ratio": ratio,
        "loans_to_deposits": l2d, "loans_growth": croissance,
        "target_capital_ratio_next": ratio + 0.1, "total_loans": 100.0,
        "total_deposits": 120.0, "equity_capital": 10.0,
    }


class TestNettoyage:
    def test_panel_nettoye_sans_valeurs_extremes(self, panel):
        assert list(panel.columns) == COLONNES
        assert (panel["capital_ratio"] <= RATIO_MAX).all()
        assert (panel["target_capital_ratio_next"] <= RATIO_MAX).all()
        assert (panel["loans_to_deposits"] <= L2D_MAX).all()

    def test_annees_consecutives_dans_chaque_bloc(self, panel):
        ecarts = panel.sort_values(["block_id", "year"]).groupby("block_id")["year"].diff().dropna()
        assert (ecarts == 1).all()

    def test_debut_de_bloc_sans_croissance(self, panel):
        debuts = panel.sort_values(["block_id", "year"]).groupby("block_id").head(1)
        assert debuts["loans_growth"].isna().all()

    def test_saut_de_croissance_coupe_le_bloc(self):
        lignes = [_ligne(1, 2000 + i, croissance=(2.5 if i == 3 else 0.05)) for i in range(8)]
        lignes[0]["loans_growth"] = float("nan")
        propre, rapport = nettoyer(pd.DataFrame(lignes))
        assert rapport["coupures_saut_croissance"] == 1
        assert propre["block_id"].nunique() == 2
        # la ligne du saut devient début de bloc : croissance inconnue
        assert np.isnan(propre.loc[propre["year"] == 2003, "loans_growth"]).all()

    def test_ligne_extreme_retiree(self):
        lignes = [_ligne(1, 2000 + i, ratio=(45.0 if i == 4 else 10.0)) for i in range(9)]
        lignes[0]["loans_growth"] = float("nan")
        propre, rapport = nettoyer(pd.DataFrame(lignes))
        assert rapport["retirees_ratio_extreme"] >= 1
        assert (propre["capital_ratio"] <= RATIO_MAX).all()

    def test_homonymes_de_certs_differents_restent_separes(self):
        lignes = [_ligne(10, 2000 + i) for i in range(6)] + [_ligne(20, 2000 + i) for i in range(6)]
        for ligne in lignes:
            ligne["name"] = "Meme Banque"
        for cert in (10, 20):
            premier = next(l for l in lignes if l["cert"] == cert)
            premier["loans_growth"] = float("nan")
        propre, _ = nettoyer(pd.DataFrame(lignes))
        assert set(propre["cert"]) == {10, 20}
        for _, bloc in propre.groupby("block_id"):
            assert bloc["cert"].nunique() == 1


class TestFenetres:
    def test_forme_et_cible(self, panel):
        f = construire_fenetres(panel)
        assert f.X.shape == (len(f), LONGUEUR, 3)
        assert not np.isnan(f.X).any()
        assert len(f) > 1000

    def test_cible_est_le_ratio_de_l_annee_suivante(self, panel):
        f = construire_fenetres(panel)
        # Pour une fenêtre se terminant l'année t, la cible = ratio de t+1 de la même banque.
        index = panel.set_index(["cert", "year"])["capital_ratio"]
        verifies = 0
        for cert, annee, y in zip(f.cert[:200], f.annee[:200], f.y[:200]):
            if (cert, annee + 1) in index.index:
                assert index.loc[(cert, annee + 1)] == pytest.approx(y, abs=0.011)
                verifies += 1
        assert verifies > 100

    def test_aucune_banque_dans_train_et_test(self, panel):
        train, test = separer_par_banque(construire_fenetres(panel))
        assert len(train) > 0 and len(test) > 0
        assert not set(train.cert) & set(test.cert)

    def test_persistance_est_le_ratio_actuel(self, panel):
        f = construire_fenetres(panel)
        assert np.array_equal(baseline_persistance(f), f.X[:, -1, 0])


class TestBanques:
    def test_liste_non_vide_et_actives(self):
        banques = liste_banques()
        assert len(banques) > 20
        assert all(b.year >= 2022 for b in banques)

    def test_chaque_banque_a_une_fenetre_valide(self):
        for b in liste_banques():
            assert b.fenetre.shape == (LONGUEUR, 3)
            assert not np.isnan(b.fenetre).any()

    def test_apply_shock_sur_une_banque_du_jeu(self):
        banque = liste_banques(Decimal("40"))[0]
        res = apply_shock(banque, "credit", Decimal("10"))
        # perte = 10 % des crédits, prélevée sur les fonds propres
        assert res["loss"] == (banque.total_loans * Decimal("0.10")).quantize(Decimal("0.01"))
        assert res["equity_after"] == banque.equity_capital - res["loss"]

    def test_choc_immobilier_utilise_la_part_choisie(self):
        b20 = liste_banques(Decimal("20"))[0]
        b60 = liste_banques(Decimal("60"))[0]
        perte20 = apply_shock(b20, "real_estate", Decimal("10"))["loss"]
        perte60 = apply_shock(b60, "real_estate", Decimal("10"))["loss"]
        assert perte60 == pytest.approx(perte20 * 3, rel=Decimal("0.001"))


class TestScenarios:
    def test_catalogue_parametres_valides(self):
        for s in charger_catalogue()["scenarios"]:
            for cle in ("credit_loss", "real_estate_loss", "deposit_outflow"):
                assert 0 <= s[cle] <= 100
            assert s["libelle"] and s["description"]

    def test_choc_credit_identique_a_apply_shock(self):
        banque = liste_banques(Decimal("40"))[0]
        ref = apply_shock(banque, "credit", Decimal("10"))
        res = appliquer(banque, resoudre("custom", Decimal(100), Parametres(Decimal(10), Decimal(0), Decimal(0))))
        assert res["loss"] == ref["loss"]
        assert res["equity_after"] == ref["equity_after"]
        assert res["ratio_after"] == ref["ratio_after"]
        assert res["below_threshold"] == ref["below_threshold"]

    def test_choc_immobilier_identique_a_apply_shock(self):
        banque = liste_banques(Decimal("30"))[0]
        ref = apply_shock(banque, "real_estate", Decimal("20"))
        res = appliquer(banque, resoudre("custom", Decimal(100), Parametres(Decimal(0), Decimal(20), Decimal(0))))
        assert res["loss"] == ref["loss"]
        assert res["ratio_after"] == ref["ratio_after"]

    def test_pertes_additionnees(self):
        banque = liste_banques(Decimal("50"))[0]
        res = appliquer(banque, Parametres(Decimal(5), Decimal(10), Decimal(0)))
        assert res["loss"] == res["loss_credit"] + res["loss_real_estate"]

    def test_severite_multiplie_et_borne(self):
        p = resoudre("recession", Decimal(200))
        base = resoudre("recession", Decimal(100))
        assert p.credit_loss == base.credit_loss * 2
        assert resoudre("custom", Decimal(300), Parametres(Decimal(50), Decimal(0), Decimal(0))).credit_loss == Decimal(100)

    def test_severite_nulle_ne_change_rien(self):
        banque = liste_banques()[0]
        res = appliquer(banque, resoudre("chocs_combines", Decimal(0)))
        assert res["loss"] == 0
        assert res["equity_after"] == banque.equity_capital
        assert res["recapitalisation"] >= 0

    def test_fuite_de_depots_n_affecte_pas_les_fonds_propres(self):
        banque = liste_banques()[0]
        res = appliquer(banque, resoudre("fuite_depots", Decimal(100)))
        assert res["equity_after"] == banque.equity_capital
        assert res["deposits_after"] < banque.total_deposits
        assert res["loans_to_deposits_after"] > res["loans_to_deposits_before"]

    def test_recapitalisation_ramene_au_seuil(self):
        banque = liste_banques()[0]
        res = appliquer(banque, Parametres(Decimal(40), Decimal(0), Decimal(0)))
        if res["below_threshold"]:
            assert res["recapitalisation"] > 0
            apres = (res["equity_after"] + res["recapitalisation"]) / banque.total_loans
            assert apres == pytest.approx(Decimal("0.08"), abs=Decimal("0.0001"))
        else:
            assert res["recapitalisation"] == 0

    def test_scenario_inconnu(self):
        with pytest.raises(ScenarioInconnuError):
            resoudre("inexistant", Decimal(100))


class TestVulnerabilite:
    def test_etiquette_identique_a_la_formule_du_service(self):
        """Les cas simulés sont étiquetés comme le stress test exact, au Decimal près."""
        rng = np.random.default_rng(0)
        banques = liste_banques(Decimal("40"))
        for banque in banques[:30]:
            c, r = rng.uniform(0, 15), rng.uniform(0, 50)
            part = float(banque.real_estate_share * 100)
            attendu = appliquer(banque, Parametres(Decimal(str(round(c, 4))), Decimal(str(round(r, 4))), Decimal(0)))
            mien = int(etiquette(
                np.array([float(banque.capital_ratio * 100)]), np.array([part]),
                np.array([round(c, 4)]), np.array([round(r, 4)]),
            )[0])
            # tolérance : les bords exacts du seuil peuvent différer d'un arrondi
            ecart = abs(float(attendu["ratio_after"]) - 8.0)
            if ecart > 0.02:
                assert bool(mien) == attendu["below_threshold"]

    def test_qualite_meilleure_que_la_reference(self):
        q = charger_vuln()["qualite"]
        assert q["exactitude"] > q["exactitude_reference"]
        assert q["auc"] > 0.9

    def test_shap_additif_en_probabilite(self):
        res = expliquer({
            "equity_to_loans": 9.5, "real_estate_share": 40, "credit_loss": 2,
            "real_estate_loss": 10, "deposit_outflow": 5, "loans_to_deposits": 85, "regulatory_ratio": 12,
        })
        somme = res["base"] + sum(c["contribution"] for c in res["contributions"])
        assert somme == pytest.approx(res["probabilite"], abs=1e-6)

    def test_plus_de_fonds_propres_protege(self):
        base = {
            "real_estate_share": 40, "credit_loss": 4, "real_estate_loss": 10,
            "deposit_outflow": 0, "loans_to_deposits": 85, "regulatory_ratio": 12,
        }
        faible = expliquer({**base, "equity_to_loans": 9.0})["probabilite"]
        fort = expliquer({**base, "equity_to_loans": 25.0})["probabilite"]
        assert fort < faible

    def test_retrait_de_depots_sans_effet_sur_le_verdict(self):
        base = {
            "equity_to_loans": 9.0, "real_estate_share": 40, "credit_loss": 2, "real_estate_loss": 5,
            "loans_to_deposits": 85, "regulatory_ratio": 12,
        }
        a = expliquer({**base, "deposit_outflow": 0})["probabilite"]
        b = expliquer({**base, "deposit_outflow": 30})["probabilite"]
        assert abs(a - b) < 0.1


class TestComparaison:
    def test_decomposition_somme_egale_ecart_exact(self):
        banques = liste_banques(Decimal("40"))
        a, b = banques[0], banques[5]
        pa = resoudre("recession", Decimal(100))
        pb = resoudre("chocs_combines", Decimal(80))
        termes = decomposition((a, pa), (b, pb))
        ecart = ratio_apres_exact(a, pa) - ratio_apres_exact(b, pb)
        assert sum(t["effet_sur_ratio"] for t in termes) == pytest.approx(float(ecart), abs=1e-9)

    def test_ratio_exact_proche_du_ratio_du_service(self):
        for banque in liste_banques(Decimal("40"))[:20]:
            p = resoudre("recession", Decimal(100))
            attendu = appliquer(banque, p)["ratio_after"]
            assert float(ratio_apres_exact(banque, p)) == pytest.approx(float(attendu), abs=0.011)

    def test_decomposition_triee_par_importance(self):
        banques = liste_banques()
        termes = decomposition((banques[0], resoudre("recession", Decimal(100))),
                               (banques[3], resoudre("recession", Decimal(100))))
        valeurs = [abs(t["effet_sur_ratio"]) for t in termes]
        assert valeurs == sorted(valeurs, reverse=True)

    def test_meme_scenario_meme_banque_aucun_ecart(self):
        banque = liste_banques()[0]
        p = resoudre("recession", Decimal(100))
        assert all(t["effet_sur_ratio"] == 0 for t in decomposition((banque, p), (banque, p)))

    def test_differences_shap_triees(self):
        a = [{"variable": "x", "libelle": "X", "contribution": 0.1}, {"variable": "y", "libelle": "Y", "contribution": 0.4}]
        b = [{"variable": "x", "libelle": "X", "contribution": 0.3}, {"variable": "y", "libelle": "Y", "contribution": 0.0}]
        d = differences_shap(a, b)
        assert [x["variable"] for x in d] == ["y", "x"]
        assert d[0]["difference"] == pytest.approx(0.4)
        assert d[1]["difference"] == pytest.approx(-0.2)


class TestApi:
    def test_banks(self, client):
        data = client.get("/stress/banks").json()
        assert len(data) > 20
        assert {"id", "name", "regulatory_ratio", "capital_ratio", "year"} <= set(data[0])

    def test_catalogue(self, client):
        data = client.get("/stress/scenarios").json()
        ids = {s["id"] for s in data["scenarios"]}
        assert {"recession", "chomage", "defaut", "qualite_actifs", "immobilier", "fuite_depots", "chocs_combines"} <= ids
        # les scénarios impossibles à modéliser sont annoncés, pas cachés
        assert {n["id"] for n in data["non_modelises"]} == {"taux", "marches", "revenus"}
        assert data["avertissement"]

    def test_run_scenario(self, client):
        r = client.post("/stress/run", json={"scenario_id": "recession"})
        assert r.status_code == 200
        data = r.json()
        assert float(data["threshold"]) == 8.0
        assert data["scenario_label"] == "Récession économique"
        assert len(data["results"]) == len(liste_banques())
        assert data["below_count"] == sum(1 for x in data["results"] if x["below_threshold"])

    def test_run_plus_severe_ne_diminue_pas_les_banques_sous_le_seuil(self, client):
        faible = client.post("/stress/run", json={"scenario_id": "recession", "severity": "50"}).json()
        fort = client.post("/stress/run", json={"scenario_id": "recession", "severity": "200"}).json()
        assert fort["below_count"] >= faible["below_count"]

    def test_run_personnalise(self, client):
        r = client.post("/stress/run", json={
            "scenario_id": "custom", "custom": {"credit_loss": "10"},
        })
        assert r.status_code == 200
        assert float(r.json()["applied"]["credit_loss"]) == 10.0

    def test_run_personnalise_sans_parametres(self, client):
        assert client.post("/stress/run", json={"scenario_id": "custom"}).status_code == 422

    def test_run_scenario_inconnu(self, client):
        assert client.post("/stress/run", json={"scenario_id": "inexistant"}).status_code == 404

    def test_run_severite_hors_bornes(self, client):
        assert client.post("/stress/run", json={"scenario_id": "recession", "severity": "400"}).status_code == 422

    def test_predict(self, client):
        bank_id = liste_banques()[0].cert
        r = client.get(f"/stress/predict/{bank_id}")
        assert r.status_code == 200
        data = r.json()
        assert data["predicted_ratio"] == pytest.approx(data["regulatory_ratio"] + data["predicted_change"])
        # propriété SHAP : base + contributions = variation prévue
        somme = data["base_change"] + sum(c["contribution"] for c in data["contributions"])
        assert somme == pytest.approx(data["predicted_change"], abs=1e-6)
        assert len(data["contributions"]) == 3
        assert data["explanation"] and data["disclaimer"]

    def test_explain(self, client):
        bank_id = liste_banques()[0].cert
        r = client.post("/stress/explain", json={"bank_id": bank_id, "scenario_id": "chocs_combines"})
        assert r.status_code == 200
        data = r.json()
        assert 0 <= data["probability"] <= 1
        somme = data["base_probability"] + sum(c["contribution"] for c in data["contributions"])
        assert somme == pytest.approx(data["probability"], abs=1e-6)
        assert len(data["contributions"]) == 7
        assert data["explanation"] and data["disclaimer"]
        assert isinstance(data["formula_below_threshold"], bool)

    def test_explain_verdict_coherent_avec_run(self, client):
        corps = {"scenario_id": "recession", "severity": "150"}
        run = client.post("/stress/run", json=corps).json()["results"]
        for ligne in run[:5]:
            r = client.post("/stress/explain", json={**corps, "bank_id": ligne["bank_id"]}).json()
            assert r["formula_below_threshold"] == ligne["below_threshold"]

    def _compare_banques(self, client, id_a, id_b, scenario="recession"):
        return client.post("/stress/compare", json={
            "mode": "banks", "bank_a": id_a, "bank_b": id_b, "scenario_a": {"scenario_id": scenario},
        })

    def test_compare_banques(self, client):
        banques = liste_banques()
        r = self._compare_banques(client, banques[0].cert, banques[7].cert)
        assert r.status_code == 200
        d = r.json()
        assert d["mode"] == "banks"
        assert d["a"]["bank_id"] == banques[0].cert and d["b"]["bank_id"] == banques[7].cert
        assert d["a"]["scenario_label"] == d["b"]["scenario_label"]
        gap = float(d["a"]["ratio_after"]) - float(d["b"]["ratio_after"])
        assert d["ratio_after_gap"] == pytest.approx(gap)
        attendu = "equal" if abs(gap) < 0.005 else ("a" if gap < 0 else "b")
        assert d["more_exposed"] == attendu
        assert d["explanation"] and d["disclaimer"]
        # la décomposition exacte explique tout l'écart
        assert sum(t["effet_sur_ratio"] for t in d["exact_terms"]) == pytest.approx(gap, abs=0.02)

    def test_compare_symetrie(self, client):
        banques = liste_banques()
        ab = self._compare_banques(client, banques[1].cert, banques[9].cert).json()
        ba = self._compare_banques(client, banques[9].cert, banques[1].cert).json()
        assert ab["ratio_after_gap"] == pytest.approx(-ba["ratio_after_gap"])
        effets_ab = {t["terme"]: t["effet_sur_ratio"] for t in ab["exact_terms"]}
        effets_ba = {t["terme"]: t["effet_sur_ratio"] for t in ba["exact_terms"]}
        for cle, v in effets_ab.items():
            assert v == pytest.approx(-effets_ba[cle])
        diff_ab = {d["variable"]: d["difference"] for d in ab["shap_differences"]}
        diff_ba = {d["variable"]: d["difference"] for d in ba["shap_differences"]}
        for cle, v in diff_ab.items():
            assert v == pytest.approx(-diff_ba[cle])

    def test_compare_shap_somme_des_differences(self, client):
        banques = liste_banques()
        d = self._compare_banques(client, banques[2].cert, banques[4].cert, "chocs_combines").json()
        somme = sum(x["difference"] for x in d["shap_differences"])
        assert somme == pytest.approx(d["a"]["probability"] - d["b"]["probability"], abs=1e-6)

    def test_compare_banque_avec_elle_meme(self, client):
        cert = liste_banques()[0].cert
        d = self._compare_banques(client, cert, cert).json()
        assert d["ratio_after_gap"] == 0
        assert d["more_exposed"] == "equal"
        assert all(t["effet_sur_ratio"] == 0 for t in d["exact_terms"])
        assert all(x["difference"] == 0 for x in d["shap_differences"])

    def test_compare_scenarios(self, client):
        cert = liste_banques()[0].cert
        r = client.post("/stress/compare", json={
            "mode": "scenarios", "bank_a": cert,
            "scenario_a": {"scenario_id": "defaut"}, "scenario_b": {"scenario_id": "krach_inconnu"},
        })
        assert r.status_code == 404
        r = client.post("/stress/compare", json={
            "mode": "scenarios", "bank_a": cert,
            "scenario_a": {"scenario_id": "defaut"}, "scenario_b": {"scenario_id": "chocs_combines"},
        })
        assert r.status_code == 200
        d = r.json()
        assert d["a"]["bank_id"] == d["b"]["bank_id"] == cert
        assert d["a"]["scenario_label"] != d["b"]["scenario_label"]
        # le scénario combiné est au moins aussi sévère : ratio après plus bas
        assert d["more_exposed"] in ("b", "equal")

    def test_compare_scenario_personnalise(self, client):
        cert = liste_banques()[0].cert
        r = client.post("/stress/compare", json={
            "mode": "scenarios", "bank_a": cert,
            "scenario_a": {"scenario_id": "custom", "custom": {"credit_loss": "10"}},
            "scenario_b": {"scenario_id": "custom", "custom": {"credit_loss": "20"}},
        })
        assert r.status_code == 200
        assert r.json()["more_exposed"] == "b"

    def test_compare_parametres_manquants(self, client):
        cert = liste_banques()[0].cert
        r = client.post("/stress/compare", json={"mode": "banks", "bank_a": cert, "scenario_a": {"scenario_id": "recession"}})
        assert r.status_code == 422
        r = client.post("/stress/compare", json={"mode": "scenarios", "bank_a": cert, "scenario_a": {"scenario_id": "recession"}})
        assert r.status_code == 422

    def test_compare_banque_inconnue(self, client):
        cert = liste_banques()[0].cert
        assert self._compare_banques(client, cert, 999999999).status_code == 404
        assert self._compare_banques(client, 999999999, cert).status_code == 404

    def test_compare_mode_invalide(self, client):
        cert = liste_banques()[0].cert
        r = client.post("/stress/compare", json={"mode": "autre", "bank_a": cert, "scenario_a": {"scenario_id": "recession"}})
        assert r.status_code == 422

    def test_explain_banque_inconnue(self, client):
        r = client.post("/stress/explain", json={"bank_id": 999999999, "scenario_id": "recession"})
        assert r.status_code == 404

    def test_explain_scenario_inconnu(self, client):
        bank_id = liste_banques()[0].cert
        assert client.post("/stress/explain", json={"bank_id": bank_id, "scenario_id": "xx"}).status_code == 404

    def test_importance_globale(self, client):
        data = client.get("/stress/vulnerability/importance").json()
        assert len(data["importance"]) == 7
        valeurs = [d["importance"] for d in data["importance"]]
        assert valeurs == sorted(valeurs, reverse=True)
        # les fonds propres comptent plus que le retrait de dépôts, absent de la formule
        classement = [d["variable"] for d in data["importance"]]
        assert classement.index("equity_to_loans") < classement.index("deposit_outflow")

    def test_predict_banque_inconnue(self, client):
        assert client.get("/stress/predict/999999999").status_code == 404

    def test_authentification_requise(self):
        app.dependency_overrides.clear()
        assert TestClient(app).get("/stress/banks").status_code in (401, 403)
