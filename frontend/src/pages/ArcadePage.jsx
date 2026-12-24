import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../services/api.js";
import { useI18n } from "../context/I18nContext.jsx";
import "./arcade.css";

const TYPES = [
  {
    key: "event",
    code: "TYPE_01",
    status: "LIVE",
    title: "Crise surprise",
    text: "Rejoue une vraie crise financière tunisienne ou mondiale. À chaque partie, une crise différente est tirée au hasard dans nos données réelles.",
    cta: "Jouer",
    ready: true,
  },
  {
    key: "strategy",
    code: "TYPE_02",
    status: "LIVE",
    title: "Test de stratégie",
    text: "Choisis une stratégie de trading (day trading, position, swing, trend, scalping) et applique-la sur une vraie action BVMT.",
    cta: "Choisir une stratégie",
    ready: true,
  },
  {
    key: "ai",
    code: "TYPE_03",
    status: "LIVE",
    title: "Avec intelligence artificielle",
    text: "Un choc brutal frappe une vraie action. Plus aucune vraie donnée ensuite : l'IA calcule la suite de la courbe (modèle stochastique calibré par l'IA) et tu joues sur cette suite.",
    cta: "Jouer",
    ready: true,
  },
  {
    key: "live",
    code: "TYPE_04",
    status: "LIVE",
    title: "Même salle en temps réel",
    text: "La même logique que la salle IA, mais partagée : tous les joueurs voient le même choc, au même jour, et peuvent voir les trades des autres en direct.",
    cta: "Créer / rejoindre",
    ready: true,
  },
];

export default function ArcadePage() {
  const { t } = useI18n();
  const navigate = useNavigate();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [active, setActive] = useState({ event_run_id: null, strategy_run_id: null, ai_run_id: null });

  useEffect(() => {
    api("/salles-de-jeu/active")
      .then(setActive)
      .catch(() => {});
  }, []);

  async function playEvent() {
    if (active.event_run_id) {
      navigate(`/salles-de-jeu/evenement/${active.event_run_id}`);
      return;
    }
    setBusy(true);
    setError("");
    try {
      const state = await api("/salles-de-jeu/events/start", { method: "POST" });
      navigate(`/salles-de-jeu/evenement/${state.run_id}`);
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  }

  async function playAi() {
    if (active.ai_run_id) {
      navigate(`/salles-de-jeu/ia/${active.ai_run_id}`);
      return;
    }
    setBusy(true);
    setError("");
    try {
      const state = await api("/salles-de-jeu/ai/start", { method: "POST" });
      navigate(`/salles-de-jeu/ia/${state.run_id}`);
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  }

  function onPlay(type) {
    if (!type.ready) return;
    if (type.key === "event") playEvent();
    if (type.key === "strategy") {
      if (active.strategy_run_id) {
        navigate(`/salles-de-jeu/strategie/${active.strategy_run_id}`);
      } else {
        navigate("/salles-de-jeu/strategie");
      }
    }
    if (type.key === "ai") playAi();
    if (type.key === "live") navigate("/salles-de-jeu/temps-reel");
  }

  function ctaFor(type) {
    if (type.key === "event" && active.event_run_id) return "Reprendre";
    if (type.key === "strategy" && active.strategy_run_id) return "Reprendre";
    if (type.key === "ai" && active.ai_run_id) return "Reprendre";
    return type.cta;
  }

  return (
    <section className="page ag">
      <div className="ag-header">
        <p className="ag-prompt">{t("Entraînement libre")}</p>
        <h1>{t("Salles de jeu")}</h1>
        <p className="page-lead">
          {t("Quatre façons de s'entraîner, en dehors du parcours de Formation : crises surprises, stratégies de trading, assistance par IA et sessions en temps réel.")}
        </p>
      </div>
      {error && <p className="status error">{error}</p>}

      <div className="ag-grid">
        {TYPES.map((type) => (
          <article key={type.key} className={`ag-card${type.ready ? "" : " dim"}`}>
            <div className="ag-card-bar">
              <span className="ag-card-code">{type.code}</span>
              <span className="ag-suit">{type.status}</span>
            </div>
            <div className="ag-card-body">
              <h3>{t(type.title)}</h3>
              <p>{t(type.text)}</p>
            </div>
            <div className="ag-card-foot">
              {!type.ready && <span className="ag-soon">{t("en préparation")}</span>}
              <button className="ag-btn" disabled={!type.ready || busy} onClick={() => onPlay(type)}>
                {type.ready ? "▶" : "—"} {t(ctaFor(type))}
              </button>
            </div>
          </article>
        ))}
      </div>
    </section>
  );
}
