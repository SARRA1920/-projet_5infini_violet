import { useState, useEffect } from "react";
import { api } from "../../services/api.js";
import { iaApi } from "../../services/ia.js";
import {
  fmtPct,
  toneOf,
  HORIZONS,
  ACTION_LABELS,
  ACTION_TONES,
} from "../../services/ia.js";
import AiCoach from "../../components/ai/AiCoach.jsx";
import InfoTip from "../../components/ai/InfoTip.jsx";

export default function AgentPage() {
  const [symbol, setSymbol] = useState("AAPL");
  const [horizon, setHorizon] = useState(3);
  const [assets, setAssets] = useState([]);

  // Liste des actifs disponibles (ceux qui ont un cours en base) pour le menu déroulant.
  useEffect(() => {
    api("/quotes")
      .then(setAssets)
      .catch(() => {});
  }, []);
  const [decision, setDecision] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  async function runAgent(e) {
    e.preventDefault();
    setLoading(true);
    setError("");
    setDecision(null);
    try {
      const data = await iaApi(`/agent/${symbol.toUpperCase()}`, { horizon });
      setDecision(data);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="ia-section">
      <form className="ia-form" onSubmit={runAgent}>
        <label>
          Symbole
          <select value={symbol} onChange={(e) => setSymbol(e.target.value)} required>
            {assets.length === 0 && <option value="">Chargement des actifs…</option>}
            {assets.map((a) => (
              <option key={a.symbol} value={a.symbol}>
                {a.symbol} — {a.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          Horizon
          <select value={horizon} onChange={(e) => setHorizon(Number(e.target.value))}>
            {HORIZONS.map((h) => (
              <option key={h.value} value={h.value}>
                {h.label}
              </option>
            ))}
          </select>
        </label>
        <button type="submit" disabled={loading}>
          {loading ? "Analyse…" : "Obtenir la décision"}
        </button>
      </form>

      {error && <p className="banner error">{error}</p>}

      {decision && (
        <div className="agent-result">
          <div className={`agent-action ${ACTION_TONES[decision.action] || ""}`}>
            <span className="action-label">{ACTION_LABELS[decision.action] || decision.action}</span>
            <span className="action-symbol">{decision.symbol}</span>
          </div>

          {decision.strategy && (
            <div className="agent-strategy">
              <span className="strategy-label">Stratégie proposée</span>
              <strong className="strategy-name">{decision.strategy}</strong>
              <p className="strategy-detail">{decision.strategy_detail}</p>
            </div>
          )}

          <div className="ia-metrics">
            <div className="metric">
              <span className="metric-label">
                Confiance
                <InfoTip label="Confiance">
                  Le degré de certitude de l'agent : à quel point les trois signaux
                  s'accordent entre eux (proche de 100 % = tous d'accord).
                </InfoTip>
              </span>
              <strong className="metric-value">{fmtPct(decision.confidence)}</strong>
            </div>
            <div className="metric">
              <span className="metric-label">
                Score composite
                <InfoTip label="Score composite">
                  La somme des trois signaux, entre -1 et +1. Au-delà de ±0,25 on achète
                  ou vend, sinon on conserve.
                </InfoTip>
              </span>
              <strong className={`metric-value ${toneOf(decision.composite_score)}`}>
                {decision.composite_score.toFixed(3)}
              </strong>
            </div>
            <div className="metric">
              <span className="metric-label">Rendement prédit</span>
              <strong className={`metric-value ${toneOf(decision.predicted_return)}`}>
                {fmtPct(decision.predicted_return)}
              </strong>
            </div>
            <div className="metric">
              <span className="metric-label">Horizon</span>
              <strong className="metric-value">{decision.horizon} jours</strong>
            </div>
          </div>

          <div className="agent-reasons">
            <h3>Signaux combinés</h3>
            <p className="ia-help">
              Le score composite agrège trois signaux pondérés : prédiction IA (50%), technique
              (30%), sentiment (20%). Chaque ligne indique la contribution au score final. La ligne
              « filtre » (contribution nulle) signale un achat/une vente bloqués par le filtre de
              tendance SMA20/SMA50.
            </p>
            <ul className="reason-list">
              {decision.reasons.map((r, i) => (
                <li key={i} className={`reason ${toneOf(r.contribution)}`}>
                  <span className="reason-signal">{r.signal}</span>
                  <span className="reason-detail">{r.detail}</span>
                  <span className={`reason-contrib ${toneOf(r.contribution)}`}>
                    {r.contribution >= 0 ? "+" : ""}
                    {r.contribution.toFixed(3)}
                  </span>
                </li>
              ))}
            </ul>
            <div className="reason-total">
              Total : <strong className={toneOf(decision.composite_score)}>
                {decision.composite_score.toFixed(3)}
              </strong>
              <span className="reason-threshold">
                (seuil de décision : ±{decision.threshold.toFixed(2)} — au-delà
                BUY/SELL, sinon HOLD ; un achat reste bloqué si la SMA20 est
                sous la SMA50)
              </span>
            </div>
          </div>
        </div>
      )}
      <AiCoach
        page="agent"
        title="Comment l'agent décide"
        accent="green"
        points={[
          ["La décision", "la somme de 3 signaux : prédiction IA (50 %) + technique RSI et moyennes mobiles (30 %) + sentiment des actualités (20 %)."],
          ["Le filtre de tendance", "l'achat est bloqué si la SMA20 passe sous la SMA50 : on n'achète pas dans une tendance qui chute (et symétriquement pour la vente)."],
          ["Signaux combinés", "chaque ligne montre sa contribution chiffrée : rien n'est une boîte noire, tu peux contester chaque chiffre."],
        ]}
        fact="L'agent utilise une logique transparente plutôt qu'un réseau de neurones : ici, expliquer vaut mieux qu'impressionner — et le filtre de tendance est né d'un vrai bug du backtest, documenté dans le code."
      />
    </div>
  );
}
