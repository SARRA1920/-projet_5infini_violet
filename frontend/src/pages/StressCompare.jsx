import { useEffect, useMemo, useState } from "react";
import { api } from "../services/api.js";
import { formatDecimal } from "../services/format.js";
import { BarresCentrees, Jauge, num, pct } from "./stressParts.jsx";

const MODES = [
  { id: "banks", label: "Deux banques, même scénario" },
  { id: "scenarios", label: "Deux scénarios, même banque" },
];

function Carte({ cas, titre, seuil }) {
  return (
    <article className="panel" style={{ margin: 0 }}>
      <div className="panel-head">
        <div>
          <h2>{titre}</h2>
          <p>{cas.scenario_label}</p>
        </div>
      </div>
      <p className={cas.below_threshold ? "verdict down" : "verdict up"}>
        {cas.below_threshold ? "Sous le seuil" : "Au-dessus du seuil"}
      </p>
      <p>
        Ratio {pct(cas.ratio_before)} → <strong className={cas.below_threshold ? "down" : ""}>{pct(cas.ratio_after)}</strong>
      </p>
      <Jauge avant={cas.ratio_before} apres={cas.ratio_after} seuil={seuil} />
      <p className="stress-hint">
        Perte : {formatDecimal(cas.loss, 0)} k$ · Fonds propres après : {formatDecimal(cas.equity_after, 0)} k$
      </p>
      {cas.below_threshold && (
        <p className="stress-hint">Recapitalisation nécessaire : {formatDecimal(cas.recapitalisation, 0)} k$</p>
      )}
      <p className="stress-hint">
        Risque estimé par le modèle : {num(cas.probability * 100)} % · Crédits / dépôts après : {pct(cas.loans_to_deposits_after)}
      </p>
    </article>
  );
}

// Comparaison côte à côte : deux banques (même scénario) ou deux scénarios (même banque).
export default function StressCompare({ banks, catalogue, scenarioBody, bankId, seuil }) {
  const [mode, setMode] = useState("banks");
  const [bankB, setBankB] = useState(null);
  const [scenarioB, setScenarioB] = useState("chocs_combines");
  const [severityB, setSeverityB] = useState("100");
  const [data, setData] = useState(null);
  const [error, setError] = useState("");

  // Banque B par défaut : la première différente de la banque A.
  useEffect(() => {
    if (banks.length === 0) return;
    setBankB((current) => {
      if (current !== null && current !== bankId && banks.some((b) => b.id === current)) return current;
      return banks.find((b) => b.id !== bankId)?.id ?? null;
    });
  }, [banks, bankId]);

  const body = useMemo(() => {
    if (scenarioBody === null || bankId === null) return null;
    const scenarioA = { scenario_id: scenarioBody.scenario_id, severity: scenarioBody.severity };
    if (scenarioBody.custom) scenarioA.custom = scenarioBody.custom;
    const base = { mode, bank_a: bankId, scenario_a: scenarioA, real_estate_share: scenarioBody.real_estate_share };
    if (mode === "banks") {
      if (bankB === null) return null;
      return { ...base, bank_b: bankB };
    }
    const sev = severityB.trim().replace(",", ".");
    if (sev === "" || Number.isNaN(Number(sev))) return null;
    return { ...base, scenario_b: { scenario_id: scenarioB, severity: sev } };
  }, [mode, bankId, bankB, scenarioBody, scenarioB, severityB]);

  useEffect(() => {
    if (body === null) return undefined;
    let cancelled = false;
    api("/stress/compare", { method: "POST", body: JSON.stringify(body) })
      .then((res) => {
        if (!cancelled) {
          setData(res);
          setError("");
        }
      })
      .catch((err) => {
        if (!cancelled) setError(err.message);
      });
    return () => {
      cancelled = true;
    };
  }, [body]);

  const titreA = data ? (mode === "banks" ? data.a.bank_name : data.a.scenario_label) : "A";
  const titreB = data ? (mode === "banks" ? data.b.bank_name : data.b.scenario_label) : "B";

  return (
    <article className="panel">
      <div className="panel-head">
        <div>
          <h2>Comparer</h2>
          <p>
            {mode === "banks"
              ? "La banque choisie en haut est la banque A. Choisis la banque B : le scénario est celui du haut."
              : "Le scénario choisi en haut est le scénario A. Choisis le scénario B : la banque est celle du haut."}
          </p>
        </div>
      </div>
      <div className="ranges">
        {MODES.map((m) => (
          <button key={m.id} type="button" className={m.id === mode ? "range active" : "range"} onClick={() => setMode(m.id)}>
            {m.label}
          </button>
        ))}
      </div>
      <div className="stress-fields">
        {mode === "banks" ? (
          <label className="trade-field">
            <span>Banque B</span>
            <select value={bankB ?? ""} onChange={(event) => setBankB(Number(event.target.value))}>
              {banks.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.name} (n° {b.id})
                </option>
              ))}
            </select>
          </label>
        ) : (
          <>
            <label className="trade-field">
              <span>Scénario B</span>
              <select value={scenarioB} onChange={(event) => setScenarioB(event.target.value)}>
                {(catalogue?.scenarios ?? []).map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.libelle}
                  </option>
                ))}
              </select>
            </label>
            <label className="trade-field">
              <span>Sévérité B (%)</span>
              <input inputMode="decimal" value={severityB} onChange={(event) => setSeverityB(event.target.value)} />
            </label>
          </>
        )}
      </div>
      {error && <p className="trade-error">{error}</p>}

      {data && (
        <>
          <div className="stress-two">
            <Carte cas={data.a} titre={`A : ${titreA}`} seuil={seuil} />
            <Carte cas={data.b} titre={`B : ${titreB}`} seuil={seuil} />
          </div>
          <p className="stress-explain">{data.explanation}</p>

          <div className="stress-two">
            <div>
              <p className="verdict">Décomposition exacte de l'écart</p>
              <p className="stress-hint">
                Effet de chaque terme de la formule sur l'écart de ratio après choc (en points). Vert : avantage pour A, rouge :
                avantage pour B.
              </p>
              <BarresCentrees
                items={data.exact_terms.map((t) => ({ cle: t.terme, libelle: t.libelle, valeur: t.effet_sur_ratio }))}
                minMax={0.5}
              />
            </div>
            <div>
              <p className="verdict">Explication du modèle (SHAP)</p>
              <p className="stress-hint">
                Écart de contribution au risque estimé, en points de probabilité. Rouge : pèse plus sur A, vert : pèse plus sur B.
              </p>
              <BarresCentrees
                items={data.shap_differences.map((d) => ({ cle: d.variable, libelle: d.libelle, valeur: d.difference * 100 }))}
                minMax={5}
                bonne={(v) => v <= 0}
              />
            </div>
          </div>
          <p className="stress-quality">{data.disclaimer}</p>
        </>
      )}
    </article>
  );
}
