"""Tests du chatbot plateforme (SQLite en mémoire, même pattern que test_ia_api).

Couvre : la base de connaissances (recherche sans accents), les outils live
(portefeuille, actifs), le moteur local (échanges dédiés, repli, prédiction)
et le contrat HTTP /api/chatbot (authentification, status, suggestions).
"""

import pytest
from fastapi.testclient import TestClient
import copy

from app.api.deps import get_current_user
from app.chatbot import engine, knowledge, tools
from app.core.database import get_db
from app.main import app
from app.models.models import User, UserRole

sklearn_available = pytest.importorskip("sklearn")


@pytest.fixture
def market(db):
    """150 jours de cours AAPL — le minimum pour entraîner l'IA (120)."""
    from datetime import date, timedelta
    from decimal import Decimal

    import numpy as np

    from app.models.models import Asset, AssetType, PriceHistory

    asset = Asset(symbol="AAPL", name="Apple Inc.", asset_type=AssetType.STOCK)
    db.add(asset)
    db.flush()
    rng = np.random.default_rng(123)
    price = 100.0
    today = date.today()
    for i in range(150):
        price *= 1.0 + 0.0005 + rng.normal(0, 0.015)
        db.add(PriceHistory(
            asset_id=asset.id,
            date=today - timedelta(days=150 - 1 - i),
            open=Decimal(str(round(price * 0.99, 4))),
            high=Decimal(str(round(price * 1.01, 4))),
            low=Decimal(str(round(price * 0.98, 4))),
            close=Decimal(str(round(price, 4))),
            volume=int(rng.integers(500000, 2000000)),
        ))
    db.flush()
    return {"asset": asset}


@pytest.fixture
def client(db, seed_data):
    """Client HTTP branché sur la session de test, utilisateur authentifié."""
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: seed_data["user"]
    yield TestClient(app)
    app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# Base de connaissances
# ---------------------------------------------------------------------------


class TestKnowledge:
    def test_search_finds_topics(self):
        hits = knowledge.search("comment passer un ordre d'achat ?")
        assert hits, "la fiche trading doit répondre à « passer un ordre »"
        assert any("Trading" in h["titre"] for h in hits)

    def test_search_ignores_accents_and_case(self):
        assert knowledge.search("PREDICTION de cours")
        assert knowledge.search("actuariat VaR")
        assert knowledge.search("salles de jeu")

    def test_search_bounded_and_unknown(self):
        assert len(knowledge.search("portefeuille positions cash")) <= 3
        assert knowledge.search("zzzz qqqq") == []

    def test_stats_shape(self):
        s = knowledge.stats()
        assert s["n_topics"] >= 20
        assert isinstance(s["n_docs_sections"], int)


# ---------------------------------------------------------------------------
# Outils live
# ---------------------------------------------------------------------------


class TestTools:
    def test_portefeuille_resume(self, db, seed_data):
        result = tools.portefeuille(db, seed_data["user"])
        assert result is not None
        texte = "\n".join(result["lignes"])
        assert "Liquidités : 100 000,00" in texte
        assert "Aucune position ouverte" in texte

    def test_actifs_catalogue(self, db, seed_data):
        result = tools.actifs(db, seed_data["user"])
        assert result is not None
        texte = "\n".join(result["lignes"])
        assert "AAPL" in texte and "EUR/USD" in texte

    def test_ordres_vide_repond_quand_meme(self, db, seed_data):
        result = tools.ordres_en_cours(db, seed_data["user"])
        assert result is not None
        assert "Aucun ordre en attente" in "\n".join(result["lignes"])


# ---------------------------------------------------------------------------
# Moteur local (sans LLM : aucune clé en environnement de test)
# ---------------------------------------------------------------------------


class TestEngine:
    def test_greeting(self, db, seed_data):
        reply = engine.answer(db, seed_data["user"], "bonjour !")
        assert "TradeBot" in reply["answer"]
        assert reply["mode"] == "local"
        assert reply["suggestions"]

    def test_portfolio_question_uses_live_data(self, db, seed_data):
        reply = engine.answer(db, seed_data["user"], "combien j'ai de liquidités ?")
        assert "Liquidités : 100 000,00" in reply["answer"]
        assert any("données live" in s for s in reply["sources"])

    def test_prediction_question(self, db, market):
        # Utilisateur dédié : `market` crée déjà AAPL, ne pas dupliquer.
        user = User(email="pred@example.com", username="preduser",
                    hashed_password="x", role=UserRole.USER)
        db.add(user)
        db.flush()
        reply = engine.answer(db, user, "prédis-moi AAPL")
        assert "AAPL" in reply["answer"]
        assert "%" in reply["answer"]

    def test_knowledge_question(self, db, seed_data):
        reply = engine.answer(db, seed_data["user"], "c'est quoi le backtest ?")
        assert "walk-forward" in reply["answer"].lower()

    def test_unknown_falls_back_to_overview(self, db, seed_data):
        reply = engine.answer(db, seed_data["user"], "abcdef xyzzy")
        assert reply["suggestions"], "le repli doit toujours proposer des pistes"
        assert "TradeLab" in reply["answer"]

    def test_never_raises(self, db, seed_data):
        reply = engine.answer(db, seed_data["user"], "")
        assert "answer" in reply


# ---------------------------------------------------------------------------
# Mémoire multi-tours (v2) : relances avec historique renvoyé par le widget
# ---------------------------------------------------------------------------


class TestMemory:
    def test_followup_symbol_reuse(self, db, market):
        # Utilisateur dédié : `market` crée déjà AAPL (ne pas doubler avec seed_data).
        user = User(email="mem@example.com", username="memuser",
                    hashed_password="x", role=UserRole.USER)
        db.add(user)
        db.flush()
        premier = engine.answer(db, user, "prédis-moi AAPL")
        assert "AAPL" in premier["answer"]
        # Relance sans symbole : le moteur reprend le dernier actif discuté.
        relance = engine.answer(
            db, user, "et maintenant ?",
            history=[{"role": "user", "text": "prédis-moi AAPL"},
                     {"role": "bot", "text": premier["answer"][:500]}],
        )
        assert "AAPL" in relance["answer"]
        assert "%" in relance["answer"]

    def test_followup_knowledge(self, db, seed_data):
        user = seed_data["user"]
        engine.answer(db, user, "c'est quoi le backtest ?")
        vague = engine.answer(
            db, user, "plus de détails ?",
            history=[{"role": "user", "text": "c'est quoi le backtest ?"}],
        )
        assert "walk-forward" in vague["answer"].lower()

    def test_history_sanitized_and_bounded(self, db, seed_data):
        user = seed_data["user"]
        gros = [{"role": "user", "text": "bonjour " * 200}] * 20
        # Aucun crash, réponse normale malgré un historique hors bornes.
        reply = engine.answer(db, user, "bonjour", history=gros)
        assert "TradeBot" in reply["answer"]

    def test_fondamentales_tool(self, db, seed_data):
        """Le screener fondamental répond dès qu'un compte est saisi."""
        from decimal import Decimal

        from app.models.models import FinancialStatement

        # seed_data fournit déjà AAPL et son cours du jour : on ajoute le compte 2025.
        db.add(FinancialStatement(
            asset_id=seed_data["aapl"].id, fiscal_year=2025, sector="Banques",
            revenue=Decimal("1000000"), net_income=Decimal("150000"),
            total_equity=Decimal("2000000"), total_debt=Decimal("500000"),
            shares_outstanding=100000, dividend_per_share=Decimal("2.0"),
        ))
        db.flush()
        result = tools.fondamentales(db, seed_data["user"])
        assert result is not None
        texte = "\n".join(result["lignes"])
        assert "AAPL" in texte and "Banques" in texte

    def test_ratios_question_uses_tool(self, db, seed_data):
        from decimal import Decimal

        from app.models.models import FinancialStatement

        db.add(FinancialStatement(
            asset_id=seed_data["aapl"].id, fiscal_year=2025, sector="Banques",
            revenue=Decimal("1000000"), net_income=Decimal("150000"),
            total_equity=Decimal("2000000"), total_debt=Decimal("500000"),
            shares_outstanding=100000, dividend_per_share=Decimal("2.0"),
        ))
        db.flush()
        reply = engine.answer(db, seed_data["user"], "montre-moi les ratios")
        assert "Analyse fondamentale" in reply["answer"]


# ---------------------------------------------------------------------------
# Fiabilité (v2.1) : jamais de 500, replis propres, sources lisibles
# ---------------------------------------------------------------------------


class TestFiabilite:
    def test_tool_crash_repli_sur_connaissances(self, db, seed_data, monkeypatch):
        """Un outil live qui plante n'empoisonne pas la réponse : repli fiche."""

        def boom(db, user):
            raise RuntimeError("outil cassé")

        monkeypatch.setitem(tools.TOOLS["portefeuille"], "fn", boom)
        reply = engine.answer(db, seed_data["user"], "mes positions et liquidités")
        assert reply["mode"] == "local"
        assert "ortefeuille" in reply["answer"]

    def test_erreur_interne_ne_crash_pas(self, db, seed_data, monkeypatch):
        """Même la recherche qui plante : réponse de repli, jamais d'exception."""

        def boom(*args, **kwargs):
            raise RuntimeError("recherche cassée")

        monkeypatch.setattr(engine.knowledge, "search", boom)
        reply = engine.answer(db, seed_data["user"], "c'est quoi le backtest ?")
        assert reply["mode"] == "erreur"
        assert "Oups" in reply["answer"]

    def test_sources_sans_doublon(self, db, seed_data):
        """Les sources affichées sont distinctes et parlantes."""
        reply = engine.answer(db, seed_data["user"], "c'est quoi le backtest ?")
        sources = reply["sources"]
        assert len(sources) == len(set(sources))
        assert all(s and "base de connaissances" != s for s in sources)


# ---------------------------------------------------------------------------
# Intelligence v5 : typos, anglais, démotion de l'aperçu, repli utile
# ---------------------------------------------------------------------------


class TestIntelligence:
    def test_typo_actuariat_trouve_la_fiche(self, db, seed_data):
        """« acturiat » (faute de frappe) trouve la fiche Actuariat."""
        reply = engine.answer(db, seed_data["user"], "acturiat")
        assert "ctuariat" in reply["answer"].lower()
        assert "Je n'ai pas trouvé" not in reply["answer"]

    def test_symbole_avec_faute_de_frappe(self, db, seed_data):
        """« what is APPL » comprend AAPL malgré la faute."""
        assert engine._detect_symbol(db, "what is APPL") == "AAPL"

    def test_apercu_demote_hors_questions_generales(self, db, seed_data):
        """La fiche aperçu n'envahit plus les réponses précises."""
        reply = engine.answer(db, seed_data["user"], "Comment passer un ordre ?")
        assert all("TradeLab en un coup d" not in s for s in reply["sources"])

    def test_question_en_anglais(self, db, seed_data):
        """« what is the backtest » trouve les fiches backtest."""
        reply = engine.answer(db, seed_data["user"], "what is the backtest")
        assert "backtest" in reply["answer"].lower()

    def test_explication_carnet_repond_la_fiche(self, db, seed_data):
        """« Comment marche le carnet d'ordres ? » explique au lieu de montrer
        le carnet live vide."""
        reply = engine.answer(db, seed_data["user"], "Comment marche le carnet d'ordres ?")
        assert "Aucun ordre en attente" not in reply["answer"]
        assert "carnet" in reply["answer"].lower()

    def test_outils_live_toujours_prioritaires(self, db, seed_data):
        """Une demande de données reste servie par les outils live."""
        reply = engine.answer(db, seed_data["user"], "montre-moi mes positions")
        assert any(s.startswith("données live") for s in reply["sources"])

    def test_question_vague_repli_honnete(self, db, seed_data):
        """« ou suis je » : repli honnête, pas les fiches du sujet précédent."""
        history = [
            {"role": "user", "text": "prédis-moi AAPL"},
            {"role": "bot", "text": "Voici la prédiction pour AAPL…"},
        ]
        reply = engine.answer(db, seed_data["user"], "ou suis je", history)
        assert "Je n'ai pas trouvé" in reply["answer"]

    def test_passe_pas_confondu_avec_passer(self, db, seed_data):
        """« passer un ordre » ne fait plus sortir la fiche mot de passe."""
        reply = engine.answer(db, seed_data["user"], "Comment passer un ordre ?")
        assert all("Compte" not in s for s in reply["sources"])

    def test_repli_ne_crash_pas(self, db, seed_data):
        reply = engine.answer(db, seed_data["user"], "xyzzy blorp qwerty")
        assert "Je n'ai pas trouvé" in reply["answer"]


class TestGeneralite:
    """La v7 doit être utile pour N'IMPORTE quel utilisateur, pas seulement
    pour les phrases déjà testées : définitions, conseils, aide, politesse,
    frustration, réponses composées, clarification des ambiguïtés."""

    def test_glossaire_pe(self, db, seed_data):
        reply = engine.answer(db, seed_data["user"], "c'est quoi le P/E ?")
        assert "P/E" in reply["answer"]
        assert "bénéfice" in reply["answer"].lower()
        assert "glossaire" in reply["sources"]

    def test_glossaire_terme_nu(self, db, seed_data):
        """« VaR » seul : le message EST le terme."""
        reply = engine.answer(db, seed_data["user"], "VaR")
        assert "perte" in reply["answer"].lower()

    def test_glossaire_anglais(self, db, seed_data):
        reply = engine.answer(db, seed_data["user"], "what is ROE?")
        assert "capitaux propres" in reply["answer"].lower()

    def test_fiche_aide(self, db, seed_data):
        reply = engine.answer(db, seed_data["user"], "que peux-tu me demander ?")
        assert "familles de questions" in reply["answer"]

    def test_help_anglais(self, db, seed_data):
        reply = engine.answer(db, seed_data["user"], "help")
        assert "familles" in reply["answer"]

    def test_conseil_sur_donnees_reelles(self, db, seed_data):
        reply = engine.answer(db, seed_data["user"], "je fais quoi maintenant ?")
        assert "plan d'action" in reply["answer"]
        assert "Liquidités" in reply["answer"]
        assert "pédagogique" in reply["answer"]
        assert any("données live" in s for s in reply["sources"])

    def test_frustration_repond_depannage(self, db, seed_data):
        reply = engine.answer(db, seed_data["user"], "ca marche pas ton truc")
        assert "Désolé" in reply["answer"]
        assert "401" in reply["answer"]

    def test_politesse(self, db, seed_data):
        assert "TradeBot" in engine.answer(db, seed_data["user"], "salut")["answer"]
        reply = engine.answer(db, seed_data["user"], "au revoir")
        assert "Bonne séance" in reply["answer"]

    def test_reponse_composee_ciblee(self, db, seed_data):
        """Question ciblée → réponse composée, plus courte que le dump des
        trois fiches entières (comportement v6)."""
        question = "comment marche le stop-loss ?"
        reply = engine.answer(db, seed_data["user"], question)
        pleine = sum(len(h["texte"]) for h in knowledge.search(question, k=3))
        assert "stop" in reply["answer"].lower()
        assert len(reply["answer"]) < pleine

    def test_ambigu_clarifie(self, db, seed_data):
        """« banque » intéresse deux modules (stress testing, analyse
        fondamentale) à égalité → le bot demande lequel."""
        reply = engine.answer(db, seed_data["user"], "banque")
        assert "deux sujets" in reply["answer"]

    def test_plus_d_argent_outil(self, db, seed_data):
        """Formulation informelle : « j'ai plus d'argent » → données live."""
        reply = engine.answer(db, seed_data["user"], "j'ai plus d'argent")
        assert any("données live" in s for s in reply["sources"])


class TestContextePage:
    """v8 : le widget dit SUR QUELLE page est l'utilisateur — le bot explique
    ce qui est à l'écran, guide un débutant et re-classe les fiches."""

    def test_page_explique_ce_qui_est_a_lecran(self, db, seed_data):
        """« c'est quoi ce graphique ? » sur /ia → les figures de CETTE page."""
        reply = engine.answer(db, seed_data["user"], "c'est quoi ce graphique ?",
                              page="/ia")
        assert "contexte de page" in reply["sources"]
        assert "prédiction" in reply["answer"].lower()
        assert "bande" in reply["answer"].lower()

    def test_page_debutant_guide(self, db, seed_data):
        """Un utilisateur qui n'y connaît rien reçoit une visite guidée."""
        reply = engine.answer(db, seed_data["user"], "je débute, c'est quoi tout ça ?",
                              page="/actuariat")
        assert "Pas de panique" in reply["answer"]
        assert "VaR" in reply["answer"]

    def test_ou_suis_je_avec_page(self, db, seed_data):
        reply = engine.answer(db, seed_data["user"], "où suis-je ?", page="/classement")
        assert "Classement" in reply["answer"]
        assert "contexte de page" in reply["sources"]

    def test_ou_suis_je_sans_page_repli_honnete(self, db, seed_data):
        """Sans contexte de page : le repli honnête v6 reste intact."""
        reply = engine.answer(db, seed_data["user"], "ou suis je")
        assert "Je n'ai pas trouvé" in reply["answer"]

    def test_page_inconnue_pas_de_crash(self, db, seed_data):
        """Route hors registre : pas d'explication d'écran, mais pas de crash —
        la recherche normale prend le relais."""
        reply = engine.answer(db, seed_data["user"], "c'est quoi cette page ?",
                              page="/profil-secret")
        assert "contexte de page" not in reply["sources"]
        assert reply["answer"]

    def test_route_parametree_resolue(self, db, seed_data):
        """/analyse/BNK est rattachée à /analyse (plus long préfixe connu)."""
        reply = engine.answer(db, seed_data["user"], "c'est quoi cette page ?",
                              page="/analyse/BNK")
        assert "Analyse financière" in reply["answer"]

    def test_boost_contextuel(self, db, seed_data):
        """Sur /stress-testing, la fiche stress est re-priorisée : une question
        vague sur cette page parle de stress testing, pas de salles de jeu."""
        base = knowledge.scores_top("scenario de crise")
        booste = knowledge.scores_top("scenario de crise", boost_fiches=["stress"])
        assert booste[0] > base[0]
        avec_page = engine.answer(db, seed_data["user"], "scenario de crise",
                                  page="/stress-testing")
        assert "Stress testing" in avec_page["sources"][0]

    def test_outil_biase_par_page_sans_mot_invente(self, db, seed_data):
        """Le biais de page départage les outils qui matchent déjà — mais ne
        fait JAMAIS surgir un outil pour une phrase sans mot-clé."""
        reply = engine.answer(db, seed_data["user"], "xyzzy blorp qwerty",
                              page="/classement")
        assert "Je n'ai pas trouvé" in reply["answer"]


class TestEcranEtLLM:
    """v9 : le bot « lit » le texte visible de l'écran et, quand un LLM est
    configuré, répond à TOUT — même aux questions vagues."""

    def test_api_accepte_context_ecran(self, client):
        """Le champ context (texte de l'interface) passe sans 422."""
        resp = client.post("/api/chatbot/message", json={
            "message": "bonjour",
            "page": "/accueil",
            "context": "Valeur du portefeuille 100 000, liquidités 45 000",
        })
        assert resp.status_code == 200
        assert resp.json()["answer"]

    def test_ecran_et_page_transmis_au_llm(self, db, seed_data, monkeypatch):
        """Avec une clé LLM (mockée), le prompt contient l'écran, la page et
        le message — même pour une question vague sans fiche dédiée."""
        captures = []

        class _FausseReponse:
            def raise_for_status(self):
                pass

            def json(self):
                return {"choices": [{"message": {"content": "Réponse IA de test."}}]}

        class _FauxClient:
            def __init__(self, **kwargs):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def post(self, url, headers=None, json=None):
                captures.append(copy.deepcopy(json))
                return _FausseReponse()

        monkeypatch.setattr(engine, "_LLM_API_KEY", "cle-test")
        monkeypatch.setattr("httpx.Client", _FauxClient)
        reply = engine.answer(db, seed_data["user"], "c'est quoi ça ?",
                              page="/ia",
                              ecran="Graphique de prédiction avec bande 10-90 %")
        # v10 : la réponse passe par la boucle d'agent (le LLM répond
        # directement, sans outil, pour cette question vague).
        assert reply["mode"] == "agent"
        assert reply["answer"] == "Réponse IA de test."
        assert "tools" in captures[0]  # les schémas d'outils sont envoyés
        systeme = captures[0]["messages"][0]["content"]
        assert "TEXTE VISIBLE À L'ÉCRAN" in systeme
        assert "bande 10-90 %" in systeme
        assert "PAGE ACTUELLE DE L'UTILISATEUR" in systeme

    def test_sans_llm_question_vague_repli_avec_chips_de_page(self, db, seed_data):
        """Sans clé LLM (mode local), aucune erreur : repli honnête, mais les
        chips proposés sont ceux de la page actuelle."""
        reply = engine.answer(db, seed_data["user"], "xyzzy blorp qwerty",
                              page="/actuariat")
        assert "Je n'ai pas trouvé" in reply["answer"]
        assert "C'est quoi la VaR ?" in reply["suggestions"]


class TestCaptureVisuelle:
    """Le chatbot accepte une capture et la transmet comme image au modèle."""

    def test_construit_message_multimodal(self):
        image = "data:image/jpeg;base64,aGVsbG8="
        contenu = engine._user_message_content("Que montre ce graphique ?", image)
        assert contenu[0]["text"] == "Que montre ce graphique ?"
        assert contenu[1]["type"] == "image_url"
        assert contenu[1]["image_url"]["url"] == image

    def test_api_accepte_capture_visuelle(self, client):
        response = client.post("/api/chatbot/message", json={
            "message": "Que montre cette figure ?",
            "page": "/ia/prediction",
            "context": "Graphique de prédiction",
            "image_data_url": "data:image/jpeg;base64,aGVsbG8=",
        })
        assert response.status_code == 200
        assert response.json()["answer"]


class TestAgentBoucle:
    """v10 : boucle d'agent — le LLM enchaîne des OUTILS RÉELS (données du
    seed) puis conclut ; repli propre si l'endpoint refuse les outils."""

    def test_outils_enchaines_puis_conclusion(self, db, seed_data, monkeypatch):
        captures = []
        reponses = [
            {"choices": [{"message": {"tool_calls": [
                {"id": "c1", "function": {"name": "get_portefeuille",
                                          "arguments": "{}"}},
                {"id": "c2", "function": {"name": "get_prediction_ia",
                                          "arguments": '{"symbol": "TLT"}'}},
            ]}}]},
            {"choices": [{"message": {"content":
                          "Analyse complète avec tes chiffres."}}]},
        ]

        class _Rep:
            def __init__(self, data):
                self._d = data

            def raise_for_status(self):
                pass

            def json(self):
                return self._d

        class _Client:
            def __init__(self, **kwargs):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def post(self, url, headers=None, json=None):
                captures.append(copy.deepcopy(json))
                return _Rep(reponses[min(len(captures) - 1, len(reponses) - 1)])

        monkeypatch.setattr(engine, "_LLM_API_KEY", "cle-test")
        monkeypatch.setattr("httpx.Client", _Client)
        reply = engine.answer(
            db, seed_data["user"],
            "Mon portefeuille tiendrait le choc ? Et pour TLT ?",
            page="/portefeuille", ecran="Tableau des positions",
            image_data_url="data:image/jpeg;base64,aGVsbG8=")
        assert reply["mode"] == "agent"
        contenu_question = captures[0]["messages"][-1]["content"]
        assert contenu_question[1]["type"] == "image_url"
        assert reply["answer"] == "Analyse complète avec tes chiffres."
        # Deux outils demandés par le LLM, exécutés dans l'ordre, listés en
        # sources avec leur argument.
        assert reply["sources"] == ["get_portefeuille", "get_prediction_ia (TLT)"]
        # Le 2e appel LLM contient les résultats d'outils RÉELS (données seed) :
        msgs2 = captures[1]["messages"]
        outils = [m for m in msgs2 if m["role"] == "tool"]
        assert len(outils) == 2
        assert "Valeur totale" in outils[0]["content"]
        assert "tools" in captures[0] and "tool_choice" in captures[0]

    def test_endpoint_incompatible_repli_local(self, db, seed_data, monkeypatch):
        """Endpoint qui refuse le paramètre « tools » → exception attrapée →
        repli local, jamais de 500 ni de spinner infini."""
        class _ClientKaboum:
            def __init__(self, **kwargs):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def post(self, *args, **kwargs):
                raise RuntimeError("tools non supporté")

        monkeypatch.setattr(engine, "_LLM_API_KEY", "cle-test")
        monkeypatch.setattr("httpx.Client", _ClientKaboum)
        reply = engine.answer(db, seed_data["user"], "mes positions",
                              page="/portefeuille")
        assert reply["mode"] == "local"
        assert reply["answer"]
        assert "Liquidités" in reply["answer"] or "portefeuille" in reply["answer"].lower()

    def test_outil_inconnu_ne_provoque_pas_de_crash(self, db, seed_data, monkeypatch):
        """Le LLM invente un outil inexistant → résultat null transmis, la
        boucle continue et conclut normalement."""
        captures = []

        class _Rep:
            def __init__(self, data):
                self._d = data

            def raise_for_status(self):
                pass

            def json(self):
                return self._d

        reponses = [
            {"choices": [{"message": {"tool_calls": [
                {"id": "x", "function": {"name": "acheter_tout_le_marche",
                                         "arguments": "{}"}}]}}]},
            {"choices": [{"message": {"content": "Cet outil n'existe pas."}}]},
        ]
        compteur = [0]

        class _Client:
            def __init__(self, **kwargs):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def post(self, url, headers=None, json=None):
                captures.append(copy.deepcopy(json))
                r = _Rep(reponses[min(compteur[0], len(reponses) - 1)])
                compteur[0] += 1
                return r

        monkeypatch.setattr(engine, "_LLM_API_KEY", "cle-test")
        monkeypatch.setattr("httpx.Client", _Client)
        reply = engine.answer(db, seed_data["user"], "achète tout", page="/trading")
        assert reply["mode"] == "agent"
        assert reply["answer"] == "Cet outil n'existe pas."
        msgs2 = captures[1]["messages"]
        outils = [m for m in msgs2 if m["role"] == "tool"]
        assert len(outils) == 1
        assert "aucun résultat" in outils[0]["content"]


# ---------------------------------------------------------------------------
# Contrat HTTP
# ---------------------------------------------------------------------------


class TestChatbotEndpoint:
    def test_message_round_trip(self, client):
        resp = client.post("/api/chatbot/message", json={"message": "bonjour"})
        assert resp.status_code == 200
        data = resp.json()
        assert "TradeBot" in data["answer"]
        assert data["mode"] == "local"
        assert isinstance(data["suggestions"], list)

    def test_message_vide_reponse_gentille(self, client):
        """Un message vide n'est JAMAIS rejeté : invitation à reformuler (200)."""
        for brut in ("", "   "):
            resp = client.post("/api/chatbot/message", json={"message": brut})
            assert resp.status_code == 200
            assert resp.json()["answer"]

    def test_message_long_tronque_pas_rejete(self, client):
        resp = client.post(
            "/api/chatbot/message", json={"message": "backtest " * 500}
        )
        assert resp.status_code == 200

    def test_history_api(self, client):
        """L'historique est TOUJOURS accepté : le moteur borne, jamais de 422."""
        ok = client.post("/api/chatbot/message", json={
            "message": "bonjour",
            "history": [
                {"role": "user", "text": "prédis-moi AAPL"},
                {"role": "bot", "text": "Voici la prédiction pour AAPL…"},
            ],
        })
        assert ok.status_code == 200
        assert "TradeBot" in ok.json()["answer"]
        # Régression du bug 422 : un tour dépasse 500 caractères → 200, tronqué.
        resp = client.post("/api/chatbot/message", json={
            "message": "et maintenant ?",
            "history": [
                {"role": "user", "text": "Comment passer un ordre ?"},
                {"role": "bot", "text": "x" * 900},
            ],
        })
        assert resp.status_code == 200
        # Plus de tours que la mémoire du moteur : les 8 derniers suffisent.
        long_histoire = [{"role": "user", "text": f"message {i}"} for i in range(12)]
        resp = client.post("/api/chatbot/message",
                           json={"message": "bonjour", "history": long_histoire})
        assert resp.status_code == 200

    def test_status(self, client, monkeypatch):
        monkeypatch.setattr(engine, "_LLM_API_KEY", "")
        resp = client.get("/api/chatbot/status")
        assert resp.status_code == 200
        data = resp.json()
        assert data["module"] == "TradeBot"
        assert data["llm_configure"] is False  # pas de clé en tests
        assert data["n_topics"] >= 20
        assert len(data["modules"]) >= 10

    def test_suggestions(self, client):
        resp = client.get("/api/chatbot/suggestions")
        assert resp.status_code == 200
        assert len(resp.json()["suggestions"]) >= 4

    def test_requires_authentication(self, client):
        # Un appel sans jeton (et sans surcharge d'utilisateur) est refusé :
        # HTTPBearer répond 403, un jeton invalide 401.
        app.dependency_overrides.pop(get_current_user, None)
        resp = TestClient(app).post(
            "/api/chatbot/message", json={"message": "bonjour"}
        )
        assert resp.status_code in (401, 403)
def test_status(self, client, monkeypatch):
    monkeypatch.setattr(engine, "_LLM_API_KEY", "")
    resp = client.get("/api/chatbot/status")
    assert resp.status_code == 200
    data = resp.json()
    assert data["module"] == "TradeBot"
    assert data["llm_configure"] is False