import { useState, useEffect } from "react";
import { api } from "../../services/api.js";
import { iaApi, postIa } from "../../services/ia.js";
import { fmtPct, toneOf, SENTIMENT_LABELS, SENTIMENT_TONES } from "../../services/ia.js";
import AiCoach from "../../components/ai/AiCoach.jsx";
import InfoTip from "../../components/ai/InfoTip.jsx";

export default function SentimentPage() {
  const [text, setText] = useState("");
  const [result, setResult] = useState(null);
  const [symbol, setSymbol] = useState("AAPL");
  const [symbolData, setSymbolData] = useState(null);
  const [corrData, setCorrData] = useState(null);
  const [assets, setAssets] = useState([]);

  // Liste des actifs disponibles (ceux qui ont un cours en base) pour le menu déroulant.
  useEffect(() => {
    api("/quotes")
      .then(setAssets)
      .catch(() => {});
  }, []);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  async function analyzeText(e) {
    e.preventDefault();
    setLoading(true);
    setError("");
    setResult(null);
    try {
      const data = await postIa("/sentiment/analyze", { text });
      setResult(data);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  async function fetchSymbol(e) {
    e.preventDefault();
    setLoading(true);
    setError("");
    setSymbolData(null);
    setCorrData(null);
    try {
      const data = await iaApi(`/sentiment/${symbol.toUpperCase()}`);
      setSymbolData(data);
      // Corrélation concomitante sentiment ↔ rendements (mesure honnête :
      // « le sentiment capte-t-il le marché ? », quelques jours RSS seulement).
      iaApi(`/correlation/${symbol.toUpperCase()}`)
        .then(setCorrData)
        .catch(() => setCorrData(null));
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="ia-section">
      <div className="ia-panel">
        <h2>Analyser un texte</h2>
        <p className="ia-help">
          Collez un titre d'actualité ou un commentaire financier. Le moteur est
          multilingue : lexique financier français (négation, intensifiants) pour un
          texte FR, VADER ou lexique financier anglais pour un texte EN — score entre
          -1 (très négatif) et +1 (très positif). La « méthode » affiche le moteur
          réellement utilisé.
        </p>
        <form className="ia-form" onSubmit={analyzeText}>
          <textarea
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder="Ex : Apple annonce des bénéfices record au 3e trimestre, battant les attentes."
            rows={3}
            required
          />
          <button type="submit" disabled={loading}>
            {loading ? "Analyse…" : "Analyser le sentiment"}
          </button>
        </form>

        {result && (
          <div className="sentiment-result">
            <div className={`sentiment-badge ${SENTIMENT_TONES[result.label] || ""}`}>
              {SENTIMENT_LABELS[result.label] || result.label}
            </div>
            <div className="sentiment-score">
              Score : <strong className={toneOf(result.score)}>{result.score.toFixed(3)}</strong>
            </div>
            <div className="sentiment-bar">
              <div
                className="sentiment-bar-fill"
                style={{ width: `${((result.score + 1) / 2) * 100}%` }}
              />
            </div>
            <p className="sentiment-source">Méthode : {result.source}</p>
          </div>
        )}
      </div>

      <div className="ia-panel">
        <h2>Sentiment par actif</h2>
        <p className="ia-help">
          Récupère le sentiment agrégé des titres d'actualité associés à un symbole.
          Les titres proviennent du flux RSS Yahoo Finance (repli Google News) et sont
          <strong> filtrés</strong> : seuls les titres mentionnant le ticker ou le nom
          de l'entreprise sont analysés. Le scoring est multilingue (FR/EN) ; le score
          global est la moyenne des titres pertinents, entre -1 et +1.
        </p>
        <form className="ia-form" onSubmit={fetchSymbol}>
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
          <button type="submit" disabled={loading}>
            {loading ? "Chargement…" : "Récupérer"}
          </button>
        </form>

        {symbolData && (
          <div className="sentiment-result">
            <div className={`sentiment-badge ${SENTIMENT_TONES[symbolData.aggregate_label] || ""}`}>
              {SENTIMENT_LABELS[symbolData.aggregate_label] || symbolData.aggregate_label}
            </div>
            <div className="sentiment-score">
              Score global :{" "}
              <InfoTip label="Score global">
                La moyenne des scores des titres pertinents, entre -1 (très négatif) et
                +1 (très positif). 0 = ambiance neutre.
              </InfoTip>
              <strong className={toneOf(symbolData.aggregate_score)}>
                {symbolData.aggregate_score.toFixed(3)}
              </strong>
            </div>
            {symbolData.headlines.length > 0 ? (
              <ul className="headline-list">
                {symbolData.headlines.map((h, i) => (
                  <li key={i}>
                    <span>{h.title}</span>
                    <em className={SENTIMENT_TONES[h.label] || ""}>
                      {SENTIMENT_LABELS[h.label] || h.label} ({h.score.toFixed(2)})
                    </em>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="banner">
                Aucun titre pertinent pour {symbolData.symbol} pour l'instant — soit la
                source RSS (Yahoo Finance / Google News) est momentanément indisponible,
                soit aucun titre récent ne mentionne {symbolData.symbol}. Le score global
                reste neutre tant qu'aucun titre pertinent n'est trouvé.
              </p>
            )}
            {symbolData.headlines.length > 0 && (
              <p className="sentiment-source">
                Méthode : {symbolData.source} — {symbolData.headlines.length} titre(s)
                pertinent(s) après filtrage
              </p>
            )}
          </div>
        )}

        {corrData && (
          <div className="ia-corr">
            <h3>Le sentiment capte-t-il le marché ?</h3>
            {corrData.sufficient ? (
              <>
                <div className="ia-metrics">
                  <div className="metric">
                    <span className="metric-label">Corrélation (Pearson)</span>
                    <strong className={`metric-value ${toneOf(corrData.pearson)}`}>
                      {corrData.pearson >= 0 ? "+" : ""}
                      {corrData.pearson.toFixed(2)}
                    </strong>
                  </div>
                  <div className="metric">
                    <span className="metric-label">Corrélation de rang (Spearman)</span>
                    <strong className={`metric-value ${toneOf(corrData.spearman)}`}>
                      {corrData.spearman >= 0 ? "+" : ""}
                      {corrData.spearman.toFixed(2)}
                    </strong>
                  </div>
                  <div className="metric">
                    <span className="metric-label">Jours communs analysés</span>
                    <strong className="metric-value">{corrData.n_days}</strong>
                  </div>
                </div>
                <ul className="corr-points">
                  {corrData.points.map((p) => (
                    <li key={p.day}>
                      <span>{p.day}</span>
                      <span>{p.n_headlines} titre(s)</span>
                      <span className={toneOf(p.sentiment)}>
                        sentiment {p.sentiment >= 0 ? "+" : ""}
                        {p.sentiment.toFixed(2)}
                      </span>
                      <span className={toneOf(p.ret)}>
                        cours {p.ret >= 0 ? "+" : ""}
                        {(p.ret * 100).toFixed(2)} %
                      </span>
                    </li>
                  ))}
                </ul>
                <p className="ia-chart-note">{corrData.note}</p>
              </>
            ) : (
              <p className="banner">{corrData.note}</p>
            )}
          </div>
        )}
      </div>

      <AiCoach
        page="sentiment"
        title="Comprendre le sentiment"
        accent="violet"
        points={[
          ["Le score", "entre -1 (très négatif) et +1 (très positif) ; 0 = neutre. Le badge dit la même chose en mots."],
          ["Français ou anglais ?", "texte FR → lexique financier maison (gère « ne…pas », « très », les accents) ; texte EN → VADER ou lexique financier boursier."],
          ["Titres filtrés", "seuls les titres qui parlent vraiment de l'entreprise sont analysés — une news générique ne change plus le score de l'actif."],
          ["La méthode affichée", "le moteur réellement utilisé pour ton texte (règle-fr, VADER…)."],
        ]}
        fact="La section « capte-t-il le marché ? » est volontairement prudente : elle mesure une corrélation concomitante (qui bouge ensemble), pas une preuve de cause à effet."
      />
      {error && <p className="banner error">{error}</p>}
    </div>
  );
}
