import { useEffect, useState } from "react";
import { api } from "../services/api.js";
import { formatDecimal } from "../services/format.js";
import { useI18n } from "../context/I18nContext.jsx";
import "./trading.css";

const SIDES = [
  { id: "buy", label: "Acheter" },
  { id: "sell", label: "Vendre" },
];

// Nos catégories d'actifs
const ASSET_GROUPS = [
  { id: "actions", label: "Actions" },
  { id: "obligations", label: "Obligations" },
  { id: "devises", label: "Devises" },
  { id: "matieres", label: "Matières Premières" },
];

// Accepte la virgule française ; reste une chaîne envoyée telle quelle.
function decimalText(value) {
  return value.trim().replace(",", ".");
}

export default function TradingPage() {
  const { t } = useI18n();
  const [quotes, setQuotes] = useState([]);
  const [portfolio, setPortfolio] = useState(null);
  const [activeGroup, setActiveGroup] = useState("actions"); // Onglet actif par défaut
  const [symbol, setSymbol] = useState("");
  const [side, setSide] = useState("buy");
  const [quantity, setQuantity] = useState("");
  const [stopLoss, setStopLoss] = useState("");
  const [takeProfit, setTakeProfit] = useState("");
  const [pending, setPending] = useState(false);
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [preview, setPreview] = useState(null);

  // Carnet d'ordre (ordres à cours limité)
  const [limitSide, setLimitSide] = useState("buy");
  const [limitQuantity, setLimitQuantity] = useState("");
  const [limitTrigger, setLimitTrigger] = useState("");
  const [limitBusy, setLimitBusy] = useState(false);
  const [limitError, setLimitError] = useState("");
  const [pendingOrders, setPendingOrders] = useState([]);

  function loadPortfolio() {
    return api("/trading/portfolio")
      .then(setPortfolio)
      .catch((err) => setNotice(`${t("Portefeuille indisponible :")} ${err.message}`));
  }

  function loadPendingOrders() {
    return api("/trading/orders/pending")
      .then(setPendingOrders)
      .catch(() => {});
  }

  useEffect(() => {
    api("/quotes")
      .then((rows) => {
        setQuotes(rows);
        // Sélectionner le premier actif de la catégorie "actions" par défaut
        const firstStock = rows.find((row) => row.group === "actions");
        if (firstStock) setSymbol(firstStock.symbol);
      })
      .catch((err) => setNotice(`${t("Cours indisponibles :")} ${err.message}`));
    loadPortfolio();
    loadPendingOrders();
  }, []);

  // Simulation de l'ordre : recalculée 0,4 s après la dernière modification.
  useEffect(() => {
    const qty = decimalText(quantity);
    if (!symbol || !qty || !(Number(qty) > 0)) {
      setPreview(null);
      return undefined;
    }
    let cancelled = false;
    const timer = setTimeout(() => {
      api("/trading/orders/preview", {
        method: "POST",
        body: JSON.stringify({ symbol, side, quantity: qty }),
      })
        .then((data) => {
          if (!cancelled) setPreview(data);
        })
        .catch(() => {
          if (!cancelled) setPreview(null); // l'erreur réelle s'affichera à l'envoi
        });
    }, 400);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [symbol, side, quantity, portfolio]);

  // Quand on change d'onglet, on met à jour le symbole sélectionné
  function changeGroup(group_id) {
    setActiveGroup(group_id);
    const firstInGroup = quotes.find((row) => row.group === group_id);
    if (firstInGroup) setSymbol(firstInGroup.symbol);
  }

  function chooseSide(next) {
    setSide(next);
    if (next === "sell") {
      setStopLoss("");
      setTakeProfit("");
    }
  }

  async function onSubmit(event) {
    event.preventDefault();
    setError("");
    setResult(null);
    if (!quantity.trim()) {
      setError(t("Indiquez une quantité."));
      return;
    }
    const body = { symbol, side, quantity: decimalText(quantity) };
    if (side === "buy") {
      if (stopLoss.trim()) body.stop_loss = decimalText(stopLoss);
      if (takeProfit.trim()) body.take_profit = decimalText(takeProfit);
    }
    setPending(true);
    try {
      const transaction = await api("/trading/orders", {
        method: "POST",
        body: JSON.stringify(body),
      });
      setResult(transaction);
      setQuantity("");
      setStopLoss("");
      setTakeProfit("");
      await loadPortfolio();
    } catch (err) {
      setError(err.message);
    } finally {
      setPending(false);
    }
  }

  async function onSubmitLimit(event) {
    event.preventDefault();
    setLimitError("");
    if (!limitQuantity.trim() || !limitTrigger.trim()) {
      setLimitError(t("Indiquez une quantité et un prix déclencheur."));
      return;
    }
    setLimitBusy(true);
    try {
      await api("/trading/orders/limit", {
        method: "POST",
        body: JSON.stringify({
          symbol,
          side: limitSide,
          quantity: decimalText(limitQuantity),
          trigger_price: decimalText(limitTrigger),
        }),
      });
      setLimitQuantity("");
      setLimitTrigger("");
      await loadPendingOrders();
    } catch (err) {
      setLimitError(err.message);
    } finally {
      setLimitBusy(false);
    }
  }

  async function cancelOrder(orderId) {
    try {
      await api(`/trading/orders/pending/${orderId}`, { method: "DELETE" });
      await loadPendingOrders();
    } catch (err) {
      setLimitError(err.message);
    }
  }

  // Filtrer les actifs pour ne montrer que ceux de l'onglet actif
  const filteredQuotes = quotes.filter((row) => row.group === activeGroup);
  const selected = quotes.find((row) => row.symbol === symbol);
  const held = portfolio?.positions.find((row) => row.symbol === symbol);

  return (
    <section className="page trade-page">
      <div className="page-head">
        <div>
          <p className="page-kicker">{t("TradeLab / Trading")}</p>
          <h1>{t("Trading")}</h1>
          <p className="page-lead">{t("Passez un ordre au marché, exécuté au dernier cours connu.")}</p>
        </div>
      </div>
      {notice && <p className="banner">{notice}</p>}

      <div className="stat-grid">
        <article className="stat-card">
          <p>{t("Cash disponible")}</p>
          <strong>{portfolio ? formatDecimal(portfolio.cash) : "—"}</strong>
        </article>
        <article className="stat-card">
          <p>{t("Valeur totale")}</p>
          <strong>{portfolio ? formatDecimal(portfolio.total_value) : "—"}</strong>
        </article>
        <article className="stat-card">
          <p>{t("Dernier cours {symbole}", { symbole: symbol })}</p>
          <strong>{selected ? selected.last : "—"}</strong>
        </article>
        <article className="stat-card">
          <p>{t("Quantité détenue")}</p>
          <strong>{held ? formatDecimal(held.quantity, 0) : "0"}</strong>
        </article>
      </div>

      <article className="panel">
        <div className="panel-head">
          <div>
            <h2>{t("Nouvel ordre")}</h2>
            <p>{t("Stop loss et take profit sont surveillés en continu et exécutés automatiquement dès que le seuil est atteint.")}</p>
          </div>
        </div>

        <div className="ranges trade-tabs">
          {ASSET_GROUPS.map((group) => (
            <button
              key={group.id}
              type="button"
              className={group.id === activeGroup ? "range active" : "range"}
              onClick={() => changeGroup(group.id)}
            >
              {t(group.label)}
            </button>
          ))}
        </div>

        <form className="trade-form" onSubmit={onSubmit}>
          <label className="trade-field">
            {t("Actif")}
            <select
              value={symbol}
              onChange={(event) => setSymbol(event.target.value)}
              disabled={filteredQuotes.length === 0}
            >
              {filteredQuotes.map((row) => (
                <option key={row.symbol} value={row.symbol}>
                  {row.symbol} — {row.name} · {row.last}
                </option>
              ))}
            </select>
          </label>
          <div className="trade-field">
            {t("Sens")}
            <div className="ranges">
              {SIDES.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  className={item.id === side ? "range active" : "range"}
                  onClick={() => chooseSide(item.id)}
                >
                  {t(item.label)}
                </button>
              ))}
            </div>
          </div>
          <label className="trade-field">
            {t("Quantité")}
            <input
              inputMode="decimal"
              value={quantity}
              onChange={(event) => setQuantity(event.target.value)}
              placeholder="ex. 10"
            />
          </label>
          <label className="trade-field">
            <span>Stop loss (optionnel)</span>
            <input
              inputMode="decimal"
              value={stopLoss}
              onChange={(event) => setStopLoss(event.target.value)}
              disabled={side === "sell"}
              placeholder={side === "sell" ? t("Achat uniquement") : t("Inférieur au cours actuel")}
            />
          </label>
          <label className="trade-field">
            <span>Take profit (optionnel)</span>
            <input
              inputMode="decimal"
              value={takeProfit}
              onChange={(event) => setTakeProfit(event.target.value)}
              disabled={side === "sell"}
              placeholder={side === "sell" ? t("Achat uniquement") : t("Supérieur au cours actuel")}
            />
          </label>
          <button className="primary-btn" type="submit" disabled={pending || !symbol}>
            {pending ? t("Envoi...") : side === "buy" ? t("Acheter") : t("Vendre")}
          </button>
        </form>
        {preview && (
          <div className="order-preview">
            <p>
              {t("Montant de l'ordre :")} <strong>{formatDecimal(preview.amount)}</strong> · {t("Cash après :")}{" "}
              <strong>{formatDecimal(preview.cash_after)}</strong>
            </p>
            <p>
              {t("Poids de {symbole} après l'ordre :", { symbole: preview.symbol })}{" "}
              <strong>{formatDecimal(preview.asset_weight_pct)} %</strong> · {t("Part de cash :")}{" "}
              <strong>{formatDecimal(preview.cash_weight_pct)} %</strong>
            </p>
            {preview.warnings.map((text) => (
              <p key={text} className="trade-warning">
                ⚠ {text}
              </p>
            ))}
          </div>
        )}
        {error && <p className="trade-error">{error}</p>}
        {result && (
          <p className="trade-ok">
            {t("Ordre exécuté :")} {result.side === "buy" ? t("achat") : t("vente")} {" "}
            {formatDecimal(result.quantity, 0)} {result.symbol} {t("au prix de")}{" "}
            {formatDecimal(result.price)}.
          </p>
        )}
      </article>

      <article className="panel">
        <div className="panel-head">
          <div>
            <h2>{t("Carnet d'ordre")}</h2>
            <p>
              {t("Ordre à cours limité sur {symbole} : reste en attente jusqu'à ce que le cours atteigne le prix déclencheur, vérifié automatiquement en tâche de fond.", { symbole: symbol || "—" })}
            </p>
          </div>
        </div>

        <form className="trade-form" onSubmit={onSubmitLimit}>
          <div className="trade-field">
            {t("Sens")}
            <div className="ranges">
              {SIDES.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  className={item.id === limitSide ? "range active" : "range"}
                  onClick={() => setLimitSide(item.id)}
                >
                  {t(item.label)}
                </button>
              ))}
            </div>
          </div>
          <label className="trade-field">
            {t("Quantité")}
            <input
              inputMode="decimal"
              value={limitQuantity}
              onChange={(event) => setLimitQuantity(event.target.value)}
              placeholder="ex. 10"
            />
          </label>
          <label className="trade-field">
            {t("Prix déclencheur")}
            <input
              inputMode="decimal"
              value={limitTrigger}
              onChange={(event) => setLimitTrigger(event.target.value)}
              placeholder={
                limitSide === "buy" ? t("Inférieur au cours actuel") : t("Supérieur au cours actuel")
              }
            />
          </label>
          <button className="primary-btn" type="submit" disabled={limitBusy || !symbol}>
            {limitBusy ? t("Envoi...") : t("Placer l'ordre")}
          </button>
        </form>
        {limitError && <p className="trade-error">{limitError}</p>}

        {pendingOrders.length > 0 ? (
          <table className="order-book-table">
            <thead>
              <tr>
                <th>{t("Actif")}</th>
                <th>{t("Type")}</th>
                <th>{t("Sens")}</th>
                <th>{t("Quantité")}</th>
                <th>{t("Seuil")}</th>
                <th>{t("Statut")}</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {pendingOrders.map((order) => (
                <tr key={order.id}>
                  <td>{order.symbol}</td>
                  <td>
                    {order.order_type === "limit"
                      ? t("Limite")
                      : order.order_type === "stop_loss"
                      ? "Stop loss"
                      : "Take profit"}
                  </td>
                  <td>{order.side === "buy" ? t("Achat") : t("Vente")}</td>
                  <td>{formatDecimal(order.quantity, 0)}</td>
                  <td>{formatDecimal(order.trigger_price)}</td>
                  <td>
                    <span className={`order-status ${order.status}`}>
                      {order.status === "pending"
                        ? t("En attente")
                        : order.status === "executed"
                        ? t("Exécuté")
                        : t("Annulé")}
                    </span>
                  </td>
                  <td>
                    {order.status === "pending" && (
                      <button type="button" className="order-cancel" onClick={() => cancelOrder(order.id)}>
                        {t("Annuler")}
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <p className="trade-warning">{t("Aucun ordre dans le carnet pour l'instant.")}</p>
        )}
      </article>
    </section>
  );
}
