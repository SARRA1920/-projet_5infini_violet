import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useAuth } from "../context/AuthContext.jsx";
import { useI18n } from "../context/I18nContext.jsx";
import { api } from "../services/api.js";
import { formatDecimal, formatSigned, signClass } from "../services/format.js";
import { getLocale } from "../services/i18nStore.js";

function linePath(values) {
  if (values.length < 2) return { line: "", area: "" };
  const width = 640;
  const height = 180;
  const min = Math.min(...values);
  const max = Math.max(...values);
  const points = values.map((value, index) => {
    const x = (index / (values.length - 1)) * width;
    const y = height - 16 - ((value - min) / (max - min || 1)) * (height - 36);
    return [x, y];
  });
  const line = points.map(([x, y], index) => `${index ? "L" : "M"}${x},${y}`).join(" ");
  const area = `${line} L${width},${height} L0,${height} Z`;
  return { line, area };
}

// Nombre de points de la courbe gardés pour chaque période (jours de Bourse + 1).
const RANGES = { "1J": 2, "1S": 6, "1M": 22, "1A": Infinity };

// Libellés des catégories (traduits au rendu, voir buildAllocation).
const GROUPS = [
  { id: "actions", label: "Actions", color: "#3dd68c" },
  { id: "obligations", label: "Obligations", color: "#22d3ee" },
  { id: "devises", label: "Devises", color: "#a78bfa" },
  { id: "matieres", label: "Matières premières", color: "#fb923c" },
  { id: "cash", label: "Liquidités", color: "#64748b" },
];

// Valeur totale lisible dans le beignet : 100139.78 -> "100,1K".
function compact(value) {
  const n = Number(value);
  return n >= 1000 ? `${(n / 1000).toFixed(1).replace(".", ",")}K` : n.toFixed(0);
}

// Répartition réelle : valeur de chaque catégorie / valeur totale, en %.
function buildAllocation(portfolio, quotes) {
  if (!portfolio || Number(portfolio.total_value) <= 0) return [];
  const total = Number(portfolio.total_value);
  const groupOf = Object.fromEntries(quotes.map((row) => [row.symbol, row.group]));
  const sums = { cash: Number(portfolio.cash) };
  for (const position of portfolio.positions) {
    const group = groupOf[position.symbol] || "actions";
    sums[group] = (sums[group] || 0) + Number(position.market_value || 0);
  }
  return GROUPS.map((group) => ({
    label: group.label,
    color: group.color,
    value: ((sums[group.id] || 0) / total) * 100,
  })).filter((slice) => slice.value > 0);
}

export default function DashboardPage() {
  const { user } = useAuth();
  const { t } = useI18n();
  const [range, setRange] = useState("1M");
  const [risk, setRisk] = useState(null);
  const [portfolio, setPortfolio] = useState(null);
  const [quotes, setQuotes] = useState([]);
  const [curve, setCurve] = useState([]);

  // Chiffres réels du portefeuille ; en cas d'échec, les cartes affichent « — ».
  useEffect(() => {
    api("/trading/risk")
      .then(setRisk)
      .catch(() => setRisk(null));
    api("/trading/portfolio")
      .then(setPortfolio)
      .catch(() => setPortfolio(null));
    api("/trading/performance")
      .then(setCurve)
      .catch(() => setCurve([]));
    api("/quotes")
      .then(setQuotes)
      .catch(() => setQuotes([]));
  }, []);

  const allocation = buildAllocation(portfolio, quotes);

  // Courbe de la période choisie et sa variation (dernier point / premier point - 1).
  const shown = RANGES[range] === Infinity ? curve : curve.slice(-RANGES[range]);
  const chart = linePath(shown.map((point) => Number(point.value)));
  const change =
    shown.length >= 2 && Number(shown[0].value) > 0
      ? ((Number(shown[shown.length - 1].value) / Number(shown[0].value) - 1) * 100).toFixed(2)
      : null;
  // Les 5 plus grosses positions (par valeur de marché).
  const topPositions = [...(portfolio?.positions || [])]
    .sort((a, b) => Number(b.market_value || 0) - Number(a.market_value || 0))
    .slice(0, 5);
  const dateLabel = new Intl.DateTimeFormat(getLocale(), {
    weekday: "long",
    day: "numeric",
    month: "long",
  })
    .format(new Date())
    .toUpperCase();

  const gradient = allocation
    .reduce(
      (acc, slice) => {
        const end = acc.cursor + slice.value;
        acc.parts.push(`${slice.color} ${acc.cursor}% ${end}%`);
        acc.cursor = end;
        return acc;
      },
      { cursor: 0, parts: [] },
    )
    .parts.join(", ");

  return (
    <section className="page">
      <div className="page-head">
        <div>
          <p className="page-kicker">{dateLabel}</p>
          <h1>{t("Bonjour {nom}, prêt à trader ?", { nom: user.username })}</h1>
          <p className="page-lead">{t("Voici un aperçu de vos performances et des marchés aujourd'hui.")}</p>
        </div>
        <Link className="primary-btn" to="/trading">
          {t("Passer un ordre")}
        </Link>
      </div>

      <div className="stat-grid">
        <article className="stat-card">
          <p>{t("Valeur du portefeuille")}</p>
          <strong>{risk ? formatDecimal(risk.total_value) : "—"}</strong>
          <em>{t("Capital de départ :")} {risk ? formatDecimal(risk.initial_capital) : "—"}</em>
        </article>
        <article className="stat-card">
          <p>{t("Rendement total")}</p>
          <strong className={risk ? signClass(risk.total_return_pct) : ""}>
            {risk ? `${formatSigned(risk.total_return_pct)} %` : "—"}
          </strong>
          <em>{t("Depuis le début")}</em>
        </article>
        <article className="stat-card">
          <p>{t("Gain réalisé")}</p>
          <strong className={risk ? signClass(risk.realized_pnl_total) : ""}>
            {risk ? formatSigned(risk.realized_pnl_total) : "—"}
          </strong>
          <em>{t("Sur les ventes déjà effectuées")}</em>
        </article>
        <article className="stat-card">
          <p>{t("Risque (VaR 95 %, 1 jour)")}</p>
          <strong>{risk?.var_95_amount ? formatDecimal(risk.var_95_amount) : "—"}</strong>
          <em>{risk?.var_95_pct ? `${formatDecimal(risk.var_95_pct)} % ${t("du portefeuille")}` : t("Historique insuffisant")}</em>
        </article>
      </div>

      <div className="dash-grid">
        <article className="panel">
          <div className="panel-head">
            <div>
              <h2>{t("Performance du portefeuille")}</h2>
              <p>{t("Évolution de la valeur totale")}</p>
            </div>
            <div className="ranges">
              {Object.keys(RANGES).map((key) => (
                <button
                  key={key}
                  type="button"
                  className={key === range ? "range active" : "range"}
                  onClick={() => setRange(key)}
                >
                  {key}
                </button>
              ))}
            </div>
          </div>
          <p className="perf-line">
            <span className={change === null ? "" : signClass(change)}>
              {change === null ? "—" : `${formatSigned(change)} %`}
            </span>
            <span>{t("Composition actuelle appliquée à l'historique des prix")}</span>
          </p>
          <svg className="perf-chart" viewBox="0 0 640 180" role="img" aria-label="Courbe de performance">
            <defs>
              <linearGradient id="perfFill" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="#22d3ee" stopOpacity="0.35" />
                <stop offset="100%" stopColor="#22d3ee" stopOpacity="0" />
              </linearGradient>
            </defs>
            <path d={chart.area} fill="url(#perfFill)" />
            <path d={chart.line} fill="none" stroke="#22d3ee" strokeWidth="3" />
          </svg>
        </article>

        <article className="panel">
          <div className="panel-head">
            <div>
              <h2>{t("Allocation des actifs")}</h2>
              <p>{t("Répartition actuelle")}</p>
            </div>
          </div>
          <div className="alloc">
            <div className="donut" style={{ background: `conic-gradient(${gradient})` }}>
              <div>
                <strong>{portfolio ? compact(portfolio.total_value) : "—"}</strong>
                <span>{t("Total")}</span>
              </div>
            </div>
            {allocation.length === 0 && <p>{t("Répartition indisponible.")}</p>}
            <ul>
              {allocation.map((slice) => (
                <li key={slice.label}>
                  <i style={{ background: slice.color }} />
                  {t(slice.label)}
                  <b>{formatDecimal(slice.value.toFixed(1), 1)} %</b>
                </li>
              ))}
            </ul>
          </div>
        </article>
      </div>

      <article className="panel">
        <div className="panel-head">
          <div>
            <h2>{t("Positions principales")}</h2>
            <p>{t("Vos plus grosses positions ouvertes")}</p>
          </div>
          <Link to="/portefeuille">{t("Voir tout")}</Link>
        </div>
        <table className="data-table">
          <thead>
            <tr>
              <th>{t("Instrument")}</th>
              <th>{t("Quantité")}</th>
              <th>{t("Dernier")}</th>
              <th>{t("Variation")}</th>
            </tr>
          </thead>
          <tbody>
            {topPositions.length === 0 && (
              <tr>
                <td colSpan="4">{t("Aucune position ouverte.")}</td>
              </tr>
            )}
            {topPositions.map((row) => (
              <tr key={row.symbol}>
                <td>
                  <strong>{row.symbol}</strong>
                  <span>{row.name}</span>
                </td>
                <td>{formatDecimal(row.quantity, 0)}</td>
                <td>{formatDecimal(row.current_price)}</td>
                <td className={signClass(row.unrealized_pnl_pct)}>
                  {row.unrealized_pnl_pct === null || row.unrealized_pnl_pct === undefined
                    ? "—"
                    : `${formatSigned(row.unrealized_pnl_pct)} %`}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </article>
    </section>
  );
}
