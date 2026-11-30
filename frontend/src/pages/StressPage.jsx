import { useEffect, useMemo, useState } from "react";
import { api } from "../services/api.js";
import { formatDecimal } from "../services/format.js";
import "./trading.css";
import "./stress.css";

const CUSTOM = "custom";

const CUSTOM_FIELDS = [
  ["credit_loss", "Pertes sur les crédits"],
  ["real_estate_loss", "Perte sur la part immobilière"],
  ["deposit_outflow", "Retrait de dépôts"],
];

function decimalInput(text) {
  const clean = text.trim().replace(",", ".");
  return clean !== "" && !Number.isNaN(Number(clean)) ? clean : null;
}

function pct(value) {
  if (value === null || value === undefined) return "—";
  return `${formatDecimal(value)} %`;
}

// Nombre JS (float de l'API) -> texte français avec 2 décimales.
function num(value, signed = false) {
  if (value === null || value === undefined) return "—";
  const text = Math.abs(value) < 0.005 ? "0.00" : value.toFixed(2);
  const formatted = formatDecimal(text);
  return signed && value > 0 ? `+${formatted}` : formatted;
}

// Pourcentage de largeur pour la jauge (affichage seulement, aucun calcul métier).
function width(value, max) {
  const v = Math.max(0, Number(value));
  return `${Math.min(100, (v / max) * 100)}%`;
}

function Jauge({ avant, apres, seuil }) {
  const max = Math.max(Number(avant), Number(apres ?? 0), Number(seuil) * 2) * 1.1;
  const sous = apres !== null && Number(apres) < Number(seuil);
  return (
    <>
      <div className="gauge" aria-label="Ratio fonds propres sur crédits, avant et après le choc">
        <div className="gauge-fill ghost" style={{ width: width(avant, max) }} />
        <div className={sous ? "gauge-fill low" : "gauge-fill"} style={{ width: width(apres ?? 0, max) }} />
        <div className="gauge-threshold" style={{ left: width(seuil, max) }} title="Seuil" />
      </div>
      <div className="gauge-legend">
        <span>0 %</span>
        <span>seuil {formatDecimal(seuil)} %</span>
        <span>avant : {pct(avant)}</span>
      </div>
    </>
  );
}

function Courbe({ historique, annee, prevu }) {
  const points = [...historique.map((p) => ({ x: p.year, y: p.capital_ratio, prevu: false })), { x: annee + 1, y: prevu, prevu: true }];
  const xs = points.map((p) => p.x);
  const ys = points.map((p) => p.y);
  const [x0, x1] = [Math.min(...xs), Math.max(...xs)];
  const [y0, y1] = [Math.min(...ys) - 0.5, Math.max(...ys) + 0.5];
  const X = (x) => 8 + ((x - x0) / Math.max(1, x1 - x0)) * 284;
  const Y = (y) => 92 - ((y - y0) / Math.max(0.1, y1 - y0)) * 80;
  const reel = points.filter((p) => !p.prevu);
  const dernier = reel[reel.length - 1];
  const fin = points[points.length - 1];
  return (
    <svg className="stress-spark" viewBox="0 0 300 100" role="img" aria-label="Évolution du ratio réglementaire">
      <polyline fill="none" stroke="#22d3ee" strokeWidth="2" points={reel.map((p) => `${X(p.x)},${Y(p.y)}`).join(" ")} />
      <line x1={X(dernier.x)} y1={Y(dernier.y)} x2={X(fin.x)} y2={Y(fin.y)} stroke="#e0a93a" strokeWidth="2" strokeDasharray="4 3" />
      <circle cx={X(fin.x)} cy={Y(fin.y)} r="4" fill="#e0a93a" />
      <text x="8" y="98" fontSize="8" fill="#9aa3b2">{x0}</text>
      <text x="292" y="98" fontSize="8" fill="#9aa3b2" textAnchor="end">{x1} (prévu)</text>
    </svg>
  );
}

// Barres SHAP. `risque` = true : une contribution positive augmente le risque (rouge).
function Contributions({ contributions, scale = 1, minMax = 0.05, risque = false }) {
  const items = contributions.map((c) => ({ ...c, valeur_affichee: c.contribution * scale }));
  const max = Math.max(minMax, ...items.map((c) => Math.abs(c.valeur_affichee)));
  const bonne = (v) => (risque ? v <= 0 : v >= 0);
  return items.map((c) => (
    <div className="shap-row" key={c.variable}>
      <span>{c.libelle}</span>
      <div className="shap-track">
        <div
          className={c.valeur_affichee >= 0 ? "shap-bar pos" : "shap-bar neg"}
          style={{
            width: `${(Math.abs(c.valeur_affichee) / max) * 50}%`,
            background: bonne(c.valeur_affichee) ? "#3dd68c" : "#ff5d73",
          }}
        />
      </div>
      <span className={`shap-value ${bonne(c.valeur_affichee) ? "up" : "down"}`}>{num(c.valeur_affichee, true)}</span>
    </div>
  ));
}

function ImportanceGlobale({ importance }) {
  const max = Math.max(...importance.map((d) => d.importance), 0.001);
  return importance.map((d) => (
    <div className="shap-row" key={d.variable}>
      <span>{d.libelle}</span>
      <div className="shap-track plain">
        <div
          style={{ position: "absolute", top: 0, bottom: 0, left: 0, width: `${(d.importance / max) * 100}%`, background: "#22d3ee", borderRadius: 3 }}
        />
      </div>
      <span className="shap-value">{num(d.importance * 100)}</span>
    </div>
  ));
}

export default function StressPage() {
  const [banks, setBanks] = useState([]);
  const [bankId, setBankId] = useState(null);
  const [catalogue, setCatalogue] = useState(null);
  const [scenarioId, setScenarioId] = useState("recession");
  const [severity, setSeverity] = useState("100");
  const [custom, setCustom] = useState({ credit_loss: "10", real_estate_loss: "0", deposit_outflow: "0" });
  const [share, setShare] = useState("40");
  const [result, setResult] = useState(null);
  const [prediction, setPrediction] = useState(null);
  const [error, setError] = useState("");
  const [predError, setPredError] = useState("");
  const [explain, setExplain] = useState(null);
  const [explainError, setExplainError] = useState("");
  const [importance, setImportance] = useState(null);
  const [pending, setPending] = useState(false);

  useEffect(() => {
    api("/stress/banks")
      .then((data) => {
        setBanks(data);
        if (data.length > 0) setBankId((current) => current ?? data[0].id);
      })
      .catch((err) => setError(err.message));
  }, []);

  useEffect(() => {
    api("/stress/scenarios")
      .then(setCatalogue)
      .catch((err) => setError(err.message));
  }, []);

  // Corps de la demande de scénario ; null tant que les champs ne sont pas des nombres valides.
  const scenarioBody = useMemo(() => {
    const sev = decimalInput(severity);
    const part = decimalInput(share);
    if (sev === null || part === null) return null;
    const body = { scenario_id: scenarioId, severity: sev, real_estate_share: part };
    if (scenarioId === CUSTOM) {
      const values = Object.fromEntries(Object.entries(custom).map(([k, v]) => [k, decimalInput(v)]));
      if (Object.values(values).some((v) => v === null)) return null;
      body.custom = values;
    }
    return body;
  }, [scenarioId, severity, custom, share]);

  useEffect(() => {
    api("/stress/vulnerability/importance")
      .then(setImportance)
      .catch(() => setImportance(null));
  }, []);

  useEffect(() => {
    if (scenarioBody === null || bankId === null) return undefined;
    let cancelled = false;
    api("/stress/explain", { method: "POST", body: JSON.stringify({ ...scenarioBody, bank_id: bankId }) })
      .then((data) => {
        if (!cancelled) {
          setExplain(data);
          setExplainError("");
        }
      })
      .catch((err) => {
        if (!cancelled) setExplainError(err.message);
      });
    return () => {
      cancelled = true;
    };
  }, [scenarioBody, bankId]);

  useEffect(() => {
    if (scenarioBody === null) return undefined;
    const body = scenarioBody;
    let cancelled = false;
    setPending(true);
    api("/stress/run", { method: "POST", body: JSON.stringify(body) })
      .then((data) => {
        if (!cancelled) {
          setResult(data);
          setError("");
        }
      })
      .catch((err) => {
        if (!cancelled) setError(err.message);
      })
      .finally(() => {
        if (!cancelled) setPending(false);
      });
    return () => {
      cancelled = true;
    };
  }, [scenarioBody]);

  useEffect(() => {
    if (bankId === null) return undefined;
    let cancelled = false;
    setPrediction(null);
    api(`/stress/predict/${bankId}`)
      .then((data) => {
        if (!cancelled) {
          setPrediction(data);
          setPredError("");
        }
      })
      .catch((err) => {
        if (!cancelled) setPredError(err.message);
      });
    return () => {
      cancelled = true;
    };
  }, [bankId]);

  const rows = result?.results ?? [];
  const bank = useMemo(() => banks.find((b) => b.id === bankId) ?? null, [banks, bankId]);
  const row = useMemo(() => rows.find((r) => r.bank_id === bankId) ?? null, [rows, bankId]);
  const seuil = result?.threshold ?? "8.00";
  const scenarioActuel = useMemo(
    () => catalogue?.scenarios.find((s) => s.id === scenarioId) ?? null,
    [catalogue, scenarioId],
  );

  return (
    <section className="page">
      <div className="page-head">
        <div>
          <p className="page-kicker">TradeLab / Intelligence</p>
          <h1>Stress Testing</h1>
          <p className="page-lead">
            Choisis une banque et un scénario : le verdict vient d'un calcul exact (les fonds propres absorbent la perte).
            À côté, un modèle d'IA prévoit le ratio de l'an prochain et SHAP explique pourquoi. Rien n'est enregistré en base.
          </p>
        </div>
      </div>

      <p className="stress-banner">
        Données historiques de banques américaines (montants en milliers de dollars), à but pédagogique.
        Ce ne sont pas des banques tunisiennes.
      </p>

      <article className="panel">
        <div className="panel-head">
          <div>
            <h2>Banque et scénario</h2>
            <p>Le seuil de solvabilité est de {formatDecimal(seuil)} % des prêts.</p>
          </div>
        </div>
        <div className="stress-fields">
          <label className="trade-field">
            <span>Banque</span>
            <select value={bankId ?? ""} onChange={(event) => setBankId(Number(event.target.value))}>
              {banks.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.name} (n° {b.id})
                </option>
              ))}
            </select>
          </label>
          <label className="trade-field">
            <span>Sévérité (%)</span>
            <input inputMode="decimal" value={severity} onChange={(event) => setSeverity(event.target.value)} />
          </label>
          <label className="trade-field">
            <span>Part immobilière des prêts (%)</span>
            <input inputMode="decimal" value={share} onChange={(event) => setShare(event.target.value)} />
          </label>
        </div>
        <div className="ranges" style={{ marginTop: "0.8rem" }}>
          {(catalogue?.scenarios ?? []).map((item) => (
            <button
              key={item.id}
              type="button"
              className={item.id === scenarioId ? "range active" : "range"}
              onClick={() => setScenarioId(item.id)}
            >
              {item.libelle}
            </button>
          ))}
          <button
            type="button"
            className={scenarioId === CUSTOM ? "range active" : "range"}
            onClick={() => setScenarioId(CUSTOM)}
          >
            Personnalisé
          </button>
        </div>
        {scenarioId === CUSTOM ? (
          <div className="stress-fields">
            {CUSTOM_FIELDS.map(([key, label]) => (
              <label className="trade-field" key={key}>
                <span>{label} (%)</span>
                <input
                  inputMode="decimal"
                  value={custom[key]}
                  onChange={(event) => setCustom({ ...custom, [key]: event.target.value })}
                />
              </label>
            ))}
          </div>
        ) : (
          <p className="stress-hint">{scenarioActuel?.description}</p>
        )}
        {result && (
          <p className="stress-hint">
            Paramètres appliqués : pertes sur les crédits {formatDecimal(result.applied.credit_loss)} %, pertes sur la part
            immobilière {formatDecimal(result.applied.real_estate_loss)} %, retrait de dépôts {formatDecimal(result.applied.deposit_outflow)} %.
            Sévérité 100 % = scénario tel que défini ; 200 % = deux fois plus fort.
          </p>
        )}
        {catalogue && (
          <p className="stress-hint">
            {catalogue.avertissement} Non modélisés : {catalogue.non_modelises.map((n) => n.libelle.toLowerCase()).join(", ")}
            {" "}(données absentes du jeu).
          </p>
        )}
        {error && <p className="trade-error">{error}</p>}
      </article>

      {bank && (
        <div className="stat-grid" style={{ marginTop: "1rem" }}>
          <article className="stat-card">
            <p>Prêts ({bank.year})</p>
            <strong>{formatDecimal(bank.total_loans, 0)} k$</strong>
          </article>
          <article className="stat-card">
            <p>Fonds propres</p>
            <strong>{formatDecimal(bank.equity_capital, 0)} k$</strong>
          </article>
          <article className="stat-card">
            <p>Fonds propres / prêts</p>
            <strong>{pct((Number(bank.capital_ratio) * 100).toFixed(2))}</strong>
          </article>
          <article className="stat-card">
            <p>Ratio réglementaire (jeu de données)</p>
            <strong>{num(bank.regulatory_ratio)} %</strong>
          </article>
        </div>
      )}

      <div className="stress-two">
        <article className="panel">
          <div className="panel-head">
            <div>
              <h2>Verdict du choc</h2>
              <p>Calcul exact : fonds propres après perte, rapportés aux prêts.</p>
            </div>
          </div>
          {row ? (
            <>
              <p className={row.below_threshold ? "verdict down" : "verdict up"}>
                {row.below_threshold ? "Sous le seuil : la banque ne tient pas." : "Au-dessus du seuil : la banque tient."}
              </p>
              <p>
                Perte : {formatDecimal(row.loss, 0)} k$ (crédits {formatDecimal(row.loss_credit, 0)} + immobilier{" "}
                {formatDecimal(row.loss_real_estate, 0)}) · Fonds propres après : {formatDecimal(row.equity_after, 0)} k$
              </p>
              <p>
                Ratio {pct(row.ratio_before)} → <strong className={row.below_threshold ? "down" : ""}>{pct(row.ratio_after)}</strong>
              </p>
              <Jauge avant={row.ratio_before} apres={row.ratio_after} seuil={seuil} />
              {row.below_threshold && (
                <p className="stress-hint">
                  Pour revenir au seuil, il faudrait ajouter {formatDecimal(row.recapitalisation, 0)} k$ de fonds propres.
                </p>
              )}
              <p className="stress-hint">
                Crédits / dépôts : {pct(row.loans_to_deposits_before)} → {pct(row.loans_to_deposits_after)} après le retrait de dépôts
                (indicateur simple de pression sur le financement, hors verdict).
              </p>
            </>
          ) : (
            <p>{pending ? "Calcul…" : "—"}</p>
          )}
        </article>

        <article className="panel">
          <div className="panel-head">
            <div>
              <h2>Prévision IA et explication</h2>
              <p>Ratio réglementaire de l'année suivante, avec SHAP.</p>
            </div>
          </div>
          {predError && <p className="trade-error">{predError}</p>}
          {prediction ? (
            <>
              <p>
                {num(prediction.regulatory_ratio)} % ({prediction.year}) →{" "}
                <strong>{num(prediction.predicted_ratio)} %</strong> prévu ({num(prediction.predicted_change, true)} point)
              </p>
              <Courbe historique={prediction.history} annee={prediction.year} prevu={prediction.predicted_ratio} />
              <Contributions contributions={prediction.contributions} />
              <p className="stress-explain">{prediction.explanation}</p>
              {prediction.quality && (
                <p className="stress-quality">
                  Qualité (validation croisée par banque) : erreur moyenne du modèle {num(prediction.quality.mae_modele)} point
                  contre {num(prediction.quality.mae_reference)} pour la référence « ratio suivant = ratio actuel »
                  ({num(prediction.quality.gain_mae_pct, true)} %).
                </p>
              )}
              <p className="stress-quality">{prediction.disclaimer}</p>
            </>
          ) : (
            !predError && <p>Calcul…</p>
          )}
        </article>
      </div>

      <article className="panel" style={{ marginTop: "1rem" }}>
        <div className="panel-head">
          <div>
            <h2>Pourquoi cette banque est-elle vulnérable ?</h2>
            <p>Un modèle estime le risque de passer sous le seuil, et SHAP montre les facteurs qui comptent.</p>
          </div>
        </div>
        {explainError && <p className="trade-error">{explainError}</p>}
        {explain ? (
          <div className="stress-two" style={{ marginTop: 0 }}>
            <div>
              <p className="verdict">
                Risque estimé : <strong className={explain.probability >= 0.5 ? "down" : "up"}>{num(explain.probability * 100, false)} %</strong>
                {" "}· Formule : {explain.formula_below_threshold ? "sous le seuil" : "au-dessus du seuil"}
              </p>
              <p className="stress-hint">
                Contribution de chaque variable, en points de probabilité (rouge : rapproche du seuil, vert : protège).
                Moyenne du modèle : {num(explain.base_probability * 100)} %.
              </p>
              <Contributions contributions={explain.contributions} scale={100} minMax={5} risque />
              <p className="stress-explain">{explain.explanation}</p>
            </div>
            <div>
              <p className="verdict">Importance globale des variables</p>
              <p className="stress-hint">Moyenne de |SHAP| sur des banques de test, en points de probabilité.</p>
              {importance && <ImportanceGlobale importance={importance.importance} />}
              <p className="stress-quality">
                Qualité du modèle sur des banques jamais vues : exactitude {num(explain.quality.exactitude * 100)} % contre{" "}
                {num(explain.quality.exactitude_reference * 100)} % pour la réponse « toujours la plus fréquente »
                (AUC {num(explain.quality.auc)}).
              </p>
            </div>
          </div>
        ) : (
          !explainError && <p>Calcul…</p>
        )}
        {explain && <p className="stress-quality">{explain.disclaimer}</p>}
      </article>

      <div className="stat-grid" style={{ marginTop: "1rem" }}>
        <article className="stat-card">
          <p>Banques</p>
          <strong>{rows.length || "—"}</strong>
        </article>
        <article className="stat-card">
          <p>Sous le seuil</p>
          <strong className={result && result.below_count > 0 ? "down" : ""}>{result ? result.below_count : "—"}</strong>
        </article>
        <article className="stat-card">
            <p>Scénario</p>
          <strong>{result ? result.scenario_label : pending ? "…" : "—"}</strong>
        </article>
      </div>

      <article className="panel" style={{ marginTop: "1rem" }}>
        <div className="panel-head">
          <div>
            <h2>Ratio avant et après le choc, toutes les banques</h2>
            <p>Clique sur une ligne pour la sélectionner.</p>
          </div>
        </div>
        <div className="table-scroll">
          <table className="data-table">
            <thead>
              <tr>
                <th>Banque</th>
                <th>Type</th>
                <th>Perte (k$)</th>
                <th>Fonds propres après (k$)</th>
                <th>Ratio avant</th>
                <th>Ratio après</th>
                <th>Recapitalisation (k$)</th>
                <th>Crédits / dépôts après</th>
              </tr>
            </thead>
            <tbody>
              {rows.length === 0 && (
                <tr>
                  <td colSpan="8">{pending ? "Calcul…" : "Aucune banque."}</td>
                </tr>
              )}
              {rows.map((r) => (
                <tr
                  key={r.bank_id}
                  className={r.bank_id === bankId ? "stress-table-row selected" : "stress-table-row"}
                  onClick={() => setBankId(r.bank_id)}
                >
                  <td>
                    <strong>{r.name}</strong>
                  </td>
                  <td>{r.bank_type}</td>
                  <td>{formatDecimal(r.loss, 0)}</td>
                  <td className={String(r.equity_after).startsWith("-") ? "down" : ""}>{formatDecimal(r.equity_after, 0)}</td>
                  <td>{pct(r.ratio_before)}</td>
                  <td className={r.below_threshold ? "down" : ""}>{pct(r.ratio_after)}</td>
                  <td>{r.below_threshold ? formatDecimal(r.recapitalisation, 0) : "—"}</td>
                  <td>{pct(r.loans_to_deposits_after)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </article>
    </section>
  );
}
