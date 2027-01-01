import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../services/api.js";
import { formatDateTime, formatDecimal, formatSigned, signClass } from "../services/format.js";
import { useI18n } from "../context/I18nContext.jsx";
import ProtectionModal from "../components/ProtectionModal.jsx";
import "./trading.css";

const pct = (value) => (value === null || value === undefined ? "—" : `${formatDecimal(value)} %`);

export default function PortfolioPage() {
  const { t } = useI18n();
  const [portfolio, setPortfolio] = useState(null);
  const [transactions, setTransactions] = useState([]);
  const [risk, setRisk] = useState(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  // Protection d'une position : symbole sélectionné (null = modale fermée).
  const [protectionSymbol, setProtectionSymbol] = useState(null);

  function loadPortfolio() {
    Promise.all([api("/trading/portfolio"), api("/trading/transactions")])
      .then(([nextPortfolio, nextTransactions]) => {
        setPortfolio(nextPortfolio);
        setTransactions(nextTransactions);
      })
      .catch((err) => setError(err.message));
  }

  useEffect(loadPortfolio, []);

  useEffect(() => {
    api("/trading/risk")
      .then(setRisk)
      .catch(() => setRisk(null));
  }, []);

  const positions = portfolio?.positions || [];
  const unpriced = positions.filter((row) => row.price_error).map((row) => row.symbol);

  return (
    <section className="page trade-page">
      <div className="page-head">
        <div>
          <p className="page-kicker">{t("TradeLab / Portefeuille")}</p>
          <h1>{t("Portefeuille")}</h1>
          <p className="page-lead">{t("Positions ouvertes valorisées au dernier cours connu.")}</p>
        </div>
        <Link className="primary-btn" to="/trading">
          {t("Passer un ordre")}
        </Link>
      </div>
      {error && <p className="banner">{t("Portefeuille indisponible :")} {error}</p>}
      {!portfolio && !error && <p className="banner">{t("Chargement du portefeuille...")}</p>}
      {portfolio && !portfolio.valuation_complete && (
        <p className="banner trade-warning">
          {t("Valorisation incomplète : cours indisponible pour {liste}. La valeur des positions et la valeur totale ne comptent pas ces lignes.", { liste: unpriced.join(", ") })}
        </p>
      )}

      {protectionSymbol !== null && (
        <ProtectionModal
          symbol={protectionSymbol}
          onClose={() => setProtectionSymbol(null)}
          onSaved={(message) => {
            setProtectionSymbol(null);
            setError("");
            setNotice(message);
            loadPortfolio();
            api("/trading/risk").then(setRisk).catch(() => {});
          }}
        />
      )}

      {notice && <p className="banner">{notice}</p>}

      <div className="stat-grid">
        <article className="stat-card">
          <p>{t("Cash")}</p>
          <strong>{portfolio ? formatDecimal(portfolio.cash) : "—"}</strong>
        </article>
        <article className="stat-card">
          <p>{t("Valeur des positions")}</p>
          <strong>{portfolio ? formatDecimal(portfolio.positions_value) : "—"}</strong>
        </article>
        <article className="stat-card">
          <p>{t("Valeur totale")}</p>
          <strong>{portfolio ? formatDecimal(portfolio.total_value) : "—"}</strong>
        </article>
        <article className="stat-card">
          <p>{t("Positions ouvertes")}</p>
          <strong>{portfolio ? positions.length : "—"}</strong>
        </article>
      </div>

      <article className="panel">
        <div className="panel-head">
          <div>
            <h2>{t("Performance et risque")}</h2>
            <p>
              {risk
                ? t("Calculés sur les proportions actuelles du portefeuille et {jours} jours d'historique de prix (simulation historique).", { jours: risk.days_used })
                : t("Indicateurs indisponibles pour le moment.")}
            </p>
          </div>
        </div>
        <div className="stat-grid risk-grid">
          <article className="stat-card">
            <p>{t("Rendement total")}</p>
            <strong className={risk ? signClass(risk.total_return_pct) : ""}>
              {risk ? `${formatSigned(risk.total_return_pct)} %` : "—"}
            </strong>
            <em>{risk ? t("depuis {capital} de capital", { capital: formatDecimal(risk.initial_capital, 0) }) : ""}</em>
          </article>
          <article className="stat-card">
            <p>{t("Gain réalisé")}</p>
            <strong className={risk ? signClass(risk.realized_pnl_total) : ""}>
              {risk ? formatSigned(risk.realized_pnl_total) : "—"}
            </strong>
            <em>{t("sur les ventes effectuées")}</em>
          </article>
          <article className="stat-card">
            <p>{t("Volatilité annualisée")}</p>
            <strong>{risk ? pct(risk.volatility_pct) : "—"}</strong>
            <em>{t("amplitude des variations")}</em>
          </article>
          <article className="stat-card">
            <p>{t("VaR 95 % sur 1 jour")}</p>
            <strong>{risk ? pct(risk.var_95_pct) : "—"}</strong>
            <em>{risk && risk.var_95_amount ? t("perte dépassée 5 jours sur 100 :") + " " + formatDecimal(risk.var_95_amount) : ""}</em>
          </article>
          <article className="stat-card">
            <p>{t("Drawdown maximal")}</p>
            <strong>{risk ? pct(risk.max_drawdown_pct) : "—"}</strong>
            <em>{risk && risk.max_drawdown_amount ? t("pire chute depuis un sommet :") + " " + formatDecimal(risk.max_drawdown_amount) : ""}</em>
          </article>
        </div>
      </article>

      <article className="panel">
        <div className="panel-head">
          <div>
            <h2>{t("Positions ouvertes")}</h2>
            <p>{t("Gain ou perte latent par rapport au prix moyen d'achat.")}</p>
          </div>
        </div>
        <div className="table-scroll">
          <table className="data-table">
            <thead>
              <tr>
                <th>{t("Instrument")}</th>
                <th>{t("Quantité")}</th>
                <th>{t("Prix moyen")}</th>
                <th>{t("Prix actuel")}</th>
                <th>{t("Valeur")}</th>
                <th>{t("+/- latent")}</th>
                <th>{t("+/- %")}</th>
                <th>{t("Stop loss")}</th>
                <th>{t("Take profit")}</th>
                <th>{t("Protection")}</th>
              </tr>
            </thead>
            <tbody>
              {portfolio && positions.length === 0 && (
                <tr>
                  <td colSpan="10">
                    {t("Aucune position ouverte.")} <Link to="/trading">{t("Passez un premier ordre")}</Link>.
                  </td>
                </tr>
              )}
              {positions.map((row) => (
                <tr key={row.symbol}>
                  <td>
                    <strong>{row.symbol}</strong>
                    <span>{row.name}</span>
                  </td>
                  <td>{formatDecimal(row.quantity, 0)}</td>
                  <td>{formatDecimal(row.average_buy_price)}</td>
                  <td>
                    {row.price_error ? <span title={row.price_error}>{t("Cours indisponible")}</span> : formatDecimal(row.current_price)}
                  </td>
                  <td>{formatDecimal(row.market_value)}</td>
                  <td className={signClass(row.unrealized_pnl)}>{formatSigned(row.unrealized_pnl)}</td>
                  <td className={signClass(row.unrealized_pnl_pct)}>
                    {row.unrealized_pnl_pct === null ? "—" : `${formatSigned(row.unrealized_pnl_pct)} %`}
                  </td>
                  <td>{row.stop_loss ? formatDecimal(row.stop_loss) : "—"}</td>
                  <td>{row.take_profit ? formatDecimal(row.take_profit) : "—"}</td>
                  <td>
                    <button
                      type="button"
                      className="alert-row-btn"
                      onClick={() => setProtectionSymbol(row.symbol)}
                    >
                      {t("Régler")}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </article>

      <article className="panel">
        <div className="panel-head">
          <div>
            <h2>{t("Historique des transactions")}</h2>
            <p>{t("Les 50 derniers ordres, du plus récent au plus ancien.")}</p>
          </div>
        </div>
        <div className="table-scroll">
          <table className="data-table">
            <thead>
              <tr>
                <th>{t("Date")}</th>
                <th>{t("Instrument")}</th>
                <th>{t("Sens")}</th>
                <th>{t("Quantité")}</th>
                <th>{t("Prix d'exécution")}</th>
                <th>{t("Stop loss")}</th>
                <th>{t("Take profit")}</th>
                <th>{t("Gain réalisé")}</th>
              </tr>
            </thead>
            <tbody>
              {portfolio && transactions.length === 0 && (
                <tr>
                  <td colSpan="8">{t("Aucune transaction pour le moment.")}</td>
                </tr>
              )}
              {transactions.map((row) => (
                <tr key={row.id}>
                  <td>{formatDateTime(row.executed_at)}</td>
                  <td>
                    <strong>{row.symbol}</strong>
                  </td>
                  <td className={row.side === "buy" ? "up" : "down"}>
                    {row.side === "buy" ? t("Achat") : t("Vente")}
                  </td>
                  <td>{formatDecimal(row.quantity, 0)}</td>
                  <td>{formatDecimal(row.price)}</td>
                  <td>{formatDecimal(row.stop_loss)}</td>
                  <td>{formatDecimal(row.take_profit)}</td>
                  <td className={signClass(row.realized_pnl)}>
                    {row.realized_pnl === null || row.realized_pnl === undefined ? "—" : formatSigned(row.realized_pnl)}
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