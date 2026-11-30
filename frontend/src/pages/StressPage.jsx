import { useEffect, useMemo, useState } from "react";
import { api } from "../services/api.js";
import { formatDecimal } from "../services/format.js";
import "./trading.css";
import "./stress.css";
import StressCompare from "./StressCompare.jsx";
import { Jauge, num, pct } from "./stressParts.jsx";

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

  const [onglet, setOnglet] = useState("verdict");
  const [recherche, setRecherche] = useState("");
  const [seulementSous, setSeulementSous] = useState(false);

  const rows = result?.results ?? [];
  const bank = useMemo(() => banks.find((b) => b.id === bankId) ?? null, [banks, bankId]);
  const row = useMemo(() => rows.find((r) => r.bank_id === bankId) ?? null, [rows, bankId]);
  const seuil = result?.threshold ?? "8.00";
  const scenarioActuel = useMemo(
    () => catalogue?.scenarios.find((s) => s.id === scenarioId) ?? null,
    [catalogue, scenarioId],
  );

  // Tableau : les banques les plus fragiles d'abord, avec recherche et filtre.
  const lignes = useMemo(() => {
    const terme = recherche.trim().toLowerCase();
    return [...rows]
      .filter((r) => (seulementSous ? r.below_threshold : true))
      .filter((r) => (terme === "" ? true : r.name.toLowerCase().includes(terme)))
      .sort((a, b) => Number(a.ratio_after) - Number(b.ratio_after));
  }, [rows, recherche, seulementSous]);

  const ONGLETS = [
    { id: "verdict", label: "Verdict du choc" },
    { id: "ia", label: "Prévision IA" },
    { id: "pourquoi", label: "Pourquoi ce risque ?" },
    { id: "comparer", label: "Comparer" },
    { id: "banques", label: `Toutes les banques${rows.length ? ` (${rows.length})` : ""}` },
  ];

  return (
    <section className="page stress-page">
      <div className="page-head">
        <div>
          <p className="page-kicker">TradeLab / Intelligence</p>
          <h1>Stress Testing</h1>
          <p className="page-lead">
            Choisis une banque et un scénario. Le verdict vient d'un calcul exact ; l'IA prévoit le ratio de l'an prochain et
            SHAP explique pourquoi. Rien n'est enregistré en base.
          </p>
        </div>
      </div>

      <p className="stress-banner">
        Données historiques de banques américaines (montants en milliers de dollars), à but pédagogique. Ce ne sont pas des
        banques tunisiennes.
      </p>

      {/* 1. Réglages, toujours visibles en haut */}
      <div className="stress-controls">
        <div className="stress-controls-row">
          <label className="trade-field stress-field-bank">
            <span>Banque</span>
            <select value={bankId ?? ""} onChange={(event) => setBankId(Number(event.target.value))}>
              {banks.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.name} (n° {b.id})
                </option>
              ))}
            </select>
          </label>
          <label className="trade-field stress-field-scenario">
            <span>Scénario</span>
            <select value={scenarioId} onChange={(event) => setScenarioId(event.target.value)}>
              {(catalogue?.scenarios ?? []).map((item) => (
                <option key={item.id} value={item.id}>
                  {item.libelle}
                </option>
              ))}
              <option value={CUSTOM}>Personnalisé</option>
            </select>
          </label>
          <label className="trade-field stress-field-small">
            <span>Sévérité (%)</span>
            <input inputMode="decimal" value={severity} onChange={(event) => setSeverity(event.target.value)} />
          </label>
          <label className="trade-field stress-field-small">
            <span>Part immobilière (%)</span>
            <input inputMode="decimal" value={share} onChange={(event) => setShare(event.target.value)} />
          </label>
        </div>
        {scenarioId === CUSTOM && (
          <div className="stress-controls-row">
            {CUSTOM_FIELDS.map(([key, label]) => (
              <label className="trade-field stress-field-small" key={key}>
                <span>{label} (%)</span>
                <input
                  inputMode="decimal"
                  value={custom[key]}
                  onChange={(event) => setCustom({ ...custom, [key]: event.target.value })}
                />
              </label>
            ))}
          </div>
        )}
        <p className="stress-hint">
          {scenarioId === CUSTOM ? "Scénario libre : tu fixes toi-même les trois pertes." : scenarioActuel?.description}
          {result &&
            ` Appliqué : pertes crédits ${formatDecimal(result.applied.credit_loss)} %, immobilier ${formatDecimal(
              result.applied.real_estate_loss,
            )} %, retrait de dépôts ${formatDecimal(result.applied.deposit_outflow)} %.`}
        </p>
        {error && <p className="trade-error">{error}</p>}
      </div>

      {/* 2. Résumé en une ligne */}
      <div className="stress-kpis">
        <article className={`stat-card stress-kpi-verdict ${row ? (row.below_threshold ? "bad" : "good") : ""}`}>
          <p>Verdict</p>
          <strong className={row ? (row.below_threshold ? "down" : "up") : ""}>
            {row ? (row.below_threshold ? "Sous le seuil" : "La banque tient") : pending ? "…" : "—"}
          </strong>
          <em>Seuil : {formatDecimal(seuil)} % des prêts</em>
        </article>
        <article className="stat-card">
          <p>Fonds propres / prêts</p>
          <strong>{row ? `${pct(row.ratio_before)} → ${pct(row.ratio_after)}` : "—"}</strong>
          <em>avant → après le choc</em>
        </article>
        <article className="stat-card">
          <p>Perte du scénario</p>
          <strong>{row ? `${formatDecimal(row.loss, 0)} k$` : "—"}</strong>
          <em>
            {row && row.below_threshold
              ? `recapitalisation : ${formatDecimal(row.recapitalisation, 0)} k$`
              : "aucune recapitalisation nécessaire"}
          </em>
        </article>
        <article className="stat-card">
          <p>Risque estimé par l'IA</p>
          <strong className={explain ? (explain.probability >= 0.5 ? "down" : "up") : ""}>
            {explain ? `${num(explain.probability * 100, false)} %` : "—"}
          </strong>
          <em>de passer sous le seuil</em>
        </article>
        <article className="stat-card">
          <p>Dans ce scénario</p>
          <strong className={result && result.below_count > 0 ? "down" : ""}>
            {result ? `${result.below_count} / ${rows.length}` : "—"}
          </strong>
          <em>banques sous le seuil</em>
        </article>
      </div>

      {/* 3. Un onglet à la fois */}
      <div className="stress-tabs" role="tablist">
        {ONGLETS.map((o) => (
          <button
            key={o.id}
            type="button"
            role="tab"
            aria-selected={o.id === onglet}
            className={o.id === onglet ? "stress-tab active" : "stress-tab"}
            onClick={() => setOnglet(o.id)}
          >
            {o.label}
          </button>
        ))}
      </div>

      {onglet === "verdict" && (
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
                <Jauge avant={row.ratio_before} apres={row.ratio_after} seuil={seuil} />
                <dl className="stress-facts">
                  <div>
                    <dt>Perte sur les crédits</dt>
                    <dd>{formatDecimal(row.loss_credit, 0)} k$</dd>
                  </div>
                  <div>
                    <dt>Perte immobilière</dt>
                    <dd>{formatDecimal(row.loss_real_estate, 0)} k$</dd>
                  </div>
                  <div>
                    <dt>Fonds propres après</dt>
                    <dd className={String(row.equity_after).startsWith("-") ? "down" : ""}>
                      {formatDecimal(row.equity_after, 0)} k$
                    </dd>
                  </div>
                  <div>
                    <dt>Crédits / dépôts</dt>
                    <dd>
                      {pct(row.loans_to_deposits_before)} → {pct(row.loans_to_deposits_after)}
                    </dd>
                  </div>
                </dl>
                <p className="stress-hint">
                  Crédits / dépôts après le retrait de dépôts : indicateur simple de pression sur le financement, hors verdict.
                </p>
              </>
            ) : (
              <p>{pending ? "Calcul…" : "—"}</p>
            )}
          </article>

          <article className="panel">
            <div className="panel-head">
              <div>
                <h2>Profil de la banque</h2>
                <p>Dernière année du jeu de données{bank ? ` (${bank.year})` : ""}.</p>
              </div>
            </div>
            {bank ? (
              <dl className="stress-facts">
                <div>
                  <dt>Prêts</dt>
                  <dd>{formatDecimal(bank.total_loans, 0)} k$</dd>
                </div>
                <div>
                  <dt>Fonds propres</dt>
                  <dd>{formatDecimal(bank.equity_capital, 0)} k$</dd>
                </div>
                <div>
                  <dt>Fonds propres / prêts</dt>
                  <dd>{pct((Number(bank.capital_ratio) * 100).toFixed(2))}</dd>
                </div>
                <div>
                  <dt>Ratio réglementaire (jeu de données)</dt>
                  <dd>{num(bank.regulatory_ratio)} %</dd>
                </div>
              </dl>
            ) : (
              <p>—</p>
            )}
            <p className="stress-hint">
              Le ratio réglementaire du jeu de données n'est pas celui du verdict : le verdict utilise fonds propres / prêts, avec
              un seuil de {formatDecimal(seuil)} %.
            </p>
            {catalogue && (
              <p className="stress-hint">
                {catalogue.avertissement} Non modélisés : {catalogue.non_modelises.map((n) => n.libelle.toLowerCase()).join(", ")}{" "}
                (données absentes du jeu).
              </p>
            )}
          </article>
        </div>
      )}

      {onglet === "ia" && (
        <article className="panel">
          <div className="panel-head">
            <div>
              <h2>Prévision IA et explication</h2>
              <p>Ratio réglementaire de l'année suivante, avec SHAP.</p>
            </div>
          </div>
          {predError && <p className="trade-error">{predError}</p>}
          {prediction ? (
            <div className="stress-two" style={{ marginTop: "0.6rem" }}>
              <div>
                <p className="verdict">
                  {num(prediction.regulatory_ratio)} % ({prediction.year}) → <strong>{num(prediction.predicted_ratio)} %</strong>{" "}
                  prévu ({num(prediction.predicted_change, true)} point)
                </p>
                <Courbe historique={prediction.history} annee={prediction.year} prevu={prediction.predicted_ratio} />
                <p className="stress-explain">{prediction.explanation}</p>
              </div>
              <div>
                <p className="verdict">Pourquoi cette prévision ? (SHAP)</p>
                <Contributions contributions={prediction.contributions} />
                {prediction.quality && (
                  <p className="stress-quality">
                    Qualité (validation croisée par banque) : erreur moyenne du modèle {num(prediction.quality.mae_modele)} point
                    contre {num(prediction.quality.mae_reference)} pour la référence « ratio suivant = ratio actuel » (
                    {num(prediction.quality.gain_mae_pct, true)} %).
                  </p>
                )}
              </div>
            </div>
          ) : (
            !predError && <p>Calcul…</p>
          )}
          {prediction && <p className="stress-quality">{prediction.disclaimer}</p>}
        </article>
      )}

      {onglet === "pourquoi" && (
        <article className="panel">
          <div className="panel-head">
            <div>
              <h2>Pourquoi cette banque est-elle vulnérable ?</h2>
              <p>Un modèle estime le risque de passer sous le seuil, et SHAP montre les facteurs qui comptent.</p>
            </div>
          </div>
          {explainError && <p className="trade-error">{explainError}</p>}
          {explain ? (
            <div className="stress-two" style={{ marginTop: "0.6rem" }}>
              <div>
                <p className="verdict">
                  Risque estimé :{" "}
                  <strong className={explain.probability >= 0.5 ? "down" : "up"}>{num(explain.probability * 100, false)} %</strong>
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
                  {num(explain.quality.exactitude_reference * 100)} % pour la réponse « toujours la plus fréquente » (AUC{" "}
                  {num(explain.quality.auc)}).
                </p>
              </div>
            </div>
          ) : (
            !explainError && <p>Calcul…</p>
          )}
          {explain && <p className="stress-quality">{explain.disclaimer}</p>}
        </article>
      )}

      {onglet === "comparer" && (
        <StressCompare banks={banks} catalogue={catalogue} scenarioBody={scenarioBody} bankId={bankId} seuil={seuil} />
      )}

      {onglet === "banques" && (
        <article className="panel">
          <div className="panel-head">
            <div>
              <h2>Toutes les banques sous ce scénario</h2>
              <p>Les plus fragiles en premier. Clique sur une ligne pour la sélectionner.</p>
            </div>
          </div>
          <div className="stress-table-tools">
            <input
              type="search"
              placeholder="Rechercher une banque…"
              value={recherche}
              onChange={(event) => setRecherche(event.target.value)}
            />
            <label className="stress-check">
              <input type="checkbox" checked={seulementSous} onChange={(event) => setSeulementSous(event.target.checked)} />
              Seulement celles sous le seuil
            </label>
            <span className="stress-hint">{lignes.length} banque(s) affichée(s)</span>
          </div>
          <div className="table-scroll stress-table-scroll">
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
                {lignes.length === 0 && (
                  <tr>
                    <td colSpan="8">{pending ? "Calcul…" : "Aucune banque."}</td>
                  </tr>
                )}
                {lignes.map((r) => (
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
      )}
    </section>
  );
}
