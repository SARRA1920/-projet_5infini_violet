import { useEffect, useState } from "react";
import { api } from "../services/api.js";
import { formatDecimal, formatSigned, signClass } from "../services/format.js";

// Nombre -> texte français, ou « — » si la valeur manque.
const num = (value, digits = 2) =>
  value === null || value === undefined
    ? "—"
    : formatDecimal(value.toFixed(digits), digits);
const percent = (value, digits = 1) =>
  value === null || value === undefined ? "—" : `${num(value, digits)} %`;
const growth = (value) =>
  value === null ? "—" : `${formatSigned(value.toFixed(1), 1)} %`;
const big = (value) => formatDecimal(Math.round(value).toString(), 0);

/** Une carte : la valeur de la société et, en dessous, la médiane du secteur. */
function RatioCard({ label, value, median, hint }) {
  return (
    <article className="stat-card" title={hint}>
      <p>{label}</p>
      <strong>{value}</strong>
      {median !== undefined && (
        <small className="fund-median">Secteur : {median}</small>
      )}
    </article>
  );
}

export default function FundamentalPanel({ symbol }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!symbol) return;
    setData(null);
    setError("");
    api(`/api/fundamentals/${encodeURIComponent(symbol)}`)
      .then(setData)
      .catch((err) => setError(err.message));
  }, [symbol]);

  return (
    <article className="panel">
      <div className="panel-head">
        <div>
          <h2>Analyse fondamentale</h2>
          <p>
            L'analyse technique dit « où va le prix » ; l'analyse fondamentale
            dit « le prix actuel est-il justifié » au regard des comptes de la
            société.
          </p>
        </div>
      </div>

      {error && (
        <p className="backtest-note">
          {error}. Seules les sociétés dont les comptes ont été saisis sont
          couvertes.
        </p>
      )}

      {data && (
        <>
          <p className="fund-verdict">
            <b>{data.verdict}</b>
          </p>
          <p className="backtest-note">
            Exercice {data.fiscal_year} · secteur <b>{data.sector.name}</b>
            {data.sector.peers.length > 0
              ? ` · comparée à ${data.sector.peers.join(", ")} (médianes)`
              : " · aucune autre société saisie dans ce secteur"}
          </p>

          <div className="stat-grid">
            <RatioCard
              label="P/E (cours / bénéfice)"
              value={num(data.ratios.pe, 1)}
              median={num(data.sector.median_pe, 1)}
              hint="Combien d'années de bénéfice le cours représente. Plus bas = moins cher."
            />
            <RatioCard
              label="P/B (cours / valeur comptable)"
              value={num(data.ratios.pb)}
              median={num(data.sector.median_pb)}
              hint="Sous 1 : l'action cote moins que ses capitaux propres par action."
            />
            <RatioCard
              label="ROE"
              value={percent(data.ratios.roe_pct)}
              median={percent(data.sector.median_roe_pct)}
              hint="Bénéfice / capitaux propres : rentabilité de l'argent des actionnaires."
            />
            <RatioCard
              label="Rendement du dividende"
              value={percent(data.ratios.dividend_yield_pct)}
              median={percent(data.sector.median_dividend_yield_pct)}
              hint="Dividende par action / cours."
            />
          </div>

          <div className="stat-grid">
            <RatioCard label="Cours" value={num(data.ratios.price, 3)} />
            <RatioCard
              label="Bénéfice par action (EPS)"
              value={num(data.ratios.eps, 3)}
            />
            <RatioCard
              label="Marge nette"
              value={percent(data.ratios.net_margin_pct)}
            />
            <RatioCard
              label="Dette / capitaux propres"
              value={num(data.ratios.debt_to_equity)}
              hint="Peu parlant pour une banque, dont le métier est de s'endetter (dépôts)."
            />
          </div>

          <div className="table-scroll">
            <table className="data-table backtest-table">
              <thead>
                <tr>
                  <th>Exercice</th>
                  <th>Chiffre d'affaires</th>
                  <th>Croissance CA</th>
                  <th>Résultat net</th>
                  <th>Croissance résultat</th>
                  <th>Capitaux propres</th>
                  <th>EPS</th>
                </tr>
              </thead>
              <tbody>
                {data.history.map((year) => (
                  <tr key={year.fiscal_year}>
                    <td>{year.fiscal_year}</td>
                    <td>{big(year.revenue)}</td>
                    <td className={signClass(year.revenue_growth_pct)}>
                      {growth(year.revenue_growth_pct)}
                    </td>
                    <td className={signClass(year.net_income)}>
                      {big(year.net_income)}
                    </td>
                    <td className={signClass(year.net_income_growth_pct)}>
                      {growth(year.net_income_growth_pct)}
                    </td>
                    <td>{big(year.total_equity)}</td>
                    <td>{num(year.eps, 3)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <p className="backtest-note">
            Ratios calculés sur le dernier exercice publié et le dernier cours
            connu. Une action « sous-évaluée » peut l'être pour une bonne raison
            (risque, perspectives) : ce n'est pas un conseil d'achat.
          </p>
        </>
      )}
    </article>
  );
}
