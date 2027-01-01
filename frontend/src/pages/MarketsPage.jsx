import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { filters, quotes as maquetteQuotes } from "../data/maquette.js";
import { api } from "../services/api.js";
import { formatDateTime, formatDecimal } from "../services/format.js";
import { useI18n } from "../context/I18nContext.jsx";
import AlertModal from "../components/AlertModal.jsx";

function Sparkline({ points, up, id }) {
  const line = points.map((y, index) => `${index ? "L" : "M"}${index * 16},${y}`).join(" ");
  const area = `${line} L${(points.length - 1) * 16},28 L0,28 Z`;
  const color = up ? "#3dd68c" : "#ff5d73";
  const gradientId = `spark-fill-${String(id).replace(/[^a-zA-Z0-9]/g, "")}`;
  return (
    <svg className="spark" viewBox="0 0 96 28" width="96" height="28" aria-hidden="true">
      <defs>
        <linearGradient id={gradientId} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor={color} stopOpacity="0.28" />
          <stop offset="100%" stopColor={color} stopOpacity="0" />
        </linearGradient>
      </defs>
      <path d={area} fill={`url(#${gradientId})`} stroke="none" />
      <path d={line} fill="none" stroke={color} strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

// Ordre d'affichage : actions, puis devises, puis matières premières ; ensuite par symbole.
const GROUP_ORDER = { actions: 0, devises: 1, matieres: 2 };

function compareRows(a, b) {
  return (
    (GROUP_ORDER[a.group] ?? 9) - (GROUP_ORDER[b.group] ?? 9) ||
    a.symbol.localeCompare(b.symbol)
  );
}

const GROUP_COLOR = { actions: "var(--g-actions)", devises: "var(--g-devises)", matieres: "var(--g-matieres)" };

// Initiales affichees dans l'avatar : deux lettres les plus significatives du nom.
function initials(name) {
  const words = name.replace(/[^\p{L}\s]/gu, "").trim().split(/\s+/).filter(Boolean);
  if (words.length >= 2) return (words[0][0] + words[1][0]).toUpperCase();
  return (words[0] || "?").slice(0, 2).toUpperCase();
}

export default function MarketsPage() {
  const { t } = useI18n();
  const [params] = useSearchParams();
  const [group, setGroup] = useState("tous");
  const [notice, setNotice] = useState("");
  const [quotes, setQuotes] = useState(maquetteQuotes);
  const [live, setLive] = useState(false);
  // Alertes de prix : symbole sélectionné (null = modale fermée) + liste de
  // l'utilisateur pour le panneau « Mes alertes de prix ».
  const [alertSymbol, setAlertSymbol] = useState(null);
  const [alerts, setAlerts] = useState([]);
  const query = (params.get("q") || "").trim().toLowerCase();

  useEffect(() => {
    fetch("/quotes")
      .then((response) => {
        if (!response.ok) throw new Error("cours indisponibles");
        return response.json();
      })
      .then((rows) => {
        const bySymbol = new Map(rows.map((row) => [row.symbol, row]));
        const maquetteSymbols = new Set(maquetteQuotes.map((row) => row.symbol));
        // Les lignes de la maquette gardent leur place (remplacées par le vrai cours
        // quand il existe), puis on ajoute tous les autres actifs de la base.
        const merged = maquetteQuotes.map((row) => bySymbol.get(row.symbol) || row);
        const others = rows.filter((row) => !maquetteSymbols.has(row.symbol));
        setQuotes([...merged, ...others]);
        setLive(rows.length > 0);
      })
      .catch(() => setLive(false));
  }, []);

  function loadAlerts() {
    api("/trading/alerts")
      .then(setAlerts)
      .catch(() => setAlerts([]));
  }

  useEffect(loadAlerts, []);

  const rows = useMemo(
    () =>
      quotes
        .filter((row) => {
          const matchesGroup = group === "tous" || row.group === group;
          const matchesQuery =
            !query ||
            row.symbol.toLowerCase().includes(query) ||
            row.name.toLowerCase().includes(query);
          return matchesGroup && matchesQuery;
        })
        .sort(compareRows),
    [quotes, group, query],
  );

  const cards = quotes.filter((row) => ["SFBT", "BIAT", "AAPL", "TSLA"].includes(row.symbol));

  return (
    <section className="page">
      <div className="page-head">
        <div>
          <p className="page-kicker">{t("TradeLab / Marchés")}</p>
          <h1>{t("Marchés")}</h1>
          <p className="page-lead">
            {live
              ? t("Cours importés par Twelve Data. Les titres absents de cet import restent la maquette.")
              : t("Cours de la maquette : l'historique Twelve Data n'est pas encore importé.")}
          </p>
        </div>
        <button type="button" className="primary-btn" onClick={() => setAlertSymbol("")}>
          {t("Créer une alerte")}
        </button>
      </div>
      {notice && <p className="banner">{notice}</p>}

      {alertSymbol !== null && (
        <AlertModal
          symbol={alertSymbol}
          symbols={quotes.map((row) => row.symbol)}
          onClose={() => setAlertSymbol(null)}
          onCreated={(message) => {
            setAlertSymbol(null);
            setNotice(message);
            loadAlerts();
          }}
        />
      )}

      <div className="ticker-grid">
        {cards.map((row) => (
          <article key={row.symbol} className="ticker-card">
            <p>{row.symbol}</p>
            <strong>{row.last}</strong>
            <em className={row.up ? "up" : "down"}>{row.change}</em>
          </article>
        ))}
      </div>

      <article className="panel">
        <div className="panel-head">
          <div>
            <h2>{t("Cotations en direct")}</h2>
            <p>{live ? t("Dernier cours enregistré dans l'historique Twelve Data.") : t("Chiffres de la maquette.")}</p>
          </div>
          <div className="ranges">
            {filters.map((item) => (
              <button
                key={item.id}
                type="button"
                className={item.id === group ? "range active" : "range"}
                onClick={() => setGroup(item.id)}
              >
                {t(item.label)}
              </button>
            ))}
          </div>
        </div>
        <table className="data-table">
          <thead>
            <tr>
              <th>{t("Instrument")}</th>
              <th>{t("Dernier")}</th>
              <th>{t("Variation")}</th>
              <th>{t("Plus haut")}</th>
              <th>{t("Plus bas")}</th>
              <th>{t("Volume")}</th>
              <th>{t("Tendance")}</th>
              <th>{t("Alerte")}</th>
            </tr>
          </thead>
          <tbody>
            {rows.length === 0 && (
              <tr>
                <td colSpan="8">{t("Aucun actif ne correspond à cette recherche.")}</td>
              </tr>
            )}
            {rows.map((row) => (
              <tr key={row.symbol}>
                <td>
                  <div className="instrument">
                    <span className="instrument-avatar" style={{ "--g": GROUP_COLOR[row.group] }}>
                      {initials(row.name)}
                    </span>
                    <span className="instrument-id">
                      <strong>{row.name}</strong>
                      <span>{row.symbol}</span>
                    </span>
                  </div>
                </td>
                <td className="price">
                  <strong>{row.last}</strong>
                </td>
                <td>
                  <span className={`trend-value ${row.up ? "up" : "down"}`}>{row.change}</span>
                </td>
                <td>{row.high}</td>
                <td>{row.low}</td>
                <td>{row.volume}</td>
                <td>
                  <Sparkline points={row.spark} up={row.up} id={row.symbol} />
                </td>
                <td>
                  <button
                    type="button"
                    className="alert-row-btn"
                    title={t("Créer une alerte sur cet actif")}
                    onClick={() => setAlertSymbol(row.symbol)}
                  >
                    <svg viewBox="0 0 24 24" width="13" height="13" aria-hidden="true">
                      <path
                        d="M12 3a6 6 0 0 0-6 6v3.2c0 .5-.2 1-.5 1.4L4 16h16l-1.5-2.4a2.5 2.5 0 0 1-.5-1.4V9a6 6 0 0 0-6-6z"
                        fill="none"
                        stroke="currentColor"
                        strokeWidth="1.8"
                        strokeLinejoin="round"
                      />
                    </svg>
                    {t("Créer une alerte")}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </article>

      <article className="panel">
        <div className="panel-head">
          <div>
            <h2>{t("Mes alertes de prix")}</h2>
            <p>{t("Surveillez vos actifs : soyez prévenu, ou vendez automatiquement, dès que le seuil est atteint.")}</p>
          </div>
          <button type="button" className="primary-btn" onClick={() => setAlertSymbol("")}>
            {t("Créer une alerte")}
          </button>
        </div>
        <div className="table-scroll">
          <table className="data-table">
            <thead>
              <tr>
                <th>{t("Actif")}</th>
                <th>{t("Condition")}</th>
                <th>{t("Seuil")}</th>
                <th>{t("Action au déclenchement")}</th>
                <th>{t("Statut")}</th>
                <th>{t("Supprimer")}</th>
              </tr>
            </thead>
            <tbody>
              {alerts.length === 0 && (
                <tr>
                  <td colSpan="6">{t("Aucune alerte pour le moment.")}</td>
                </tr>
              )}
              {alerts.map((row) => (
                <tr key={row.id}>
                  <td>
                    <strong>{row.symbol}</strong>
                  </td>
                  <td>
                    {row.direction === "above"
                      ? t("passe au-dessus de")
                      : t("passe en dessous de")}
                  </td>
                  <td>{formatDecimal(row.threshold)}</td>
                  <td>
                    {row.action === "auto_sell"
                      ? t("Vendre automatiquement")
                      : t("Me notifier")}
                    {row.quantity ? ` (${formatDecimal(row.quantity, 0)})` : ""}
                  </td>
                  <td>
                    {row.active ? (
                      <span className="alert-status">
                        <span className="dot" />
                        {t("Active")}
                      </span>
                    ) : (
                      <span className="alert-status done">
                        <span className="dot" />
                        {t("Déclenchée")}
                        {row.triggered_price !== null && row.triggered_price !== undefined &&
                          ` — ${formatDecimal(row.triggered_price)}`}
                        {row.triggered_at &&
                          ` · ${formatDateTime(row.triggered_at)}`}
                      </span>
                    )}
                  </td>
                  <td>
                    <button
                      type="button"
                      className="alert-row-btn"
                      onClick={async () => {
                        try {
                          await api(`/trading/alerts/${row.id}`, { method: "DELETE" });
                          setNotice(t("Alerte supprimée."));
                          loadAlerts();
                        } catch (err) {
                          setNotice(err.message);
                        }
                      }}
                    >
                      {t("Supprimer")}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </article>
    </section>
  );
}
