import { useEffect, useState } from "react";
import { api } from "../services/api.js";
import { useI18n } from "../context/I18nContext.jsx";
import "./alerts.css";

// Modale de création d'une alerte de prix (bouton « Créer une alerte » de la
// page Marchés, ou cloche d'une ligne de cotation). Deux comportements au
// choix de l'utilisateur : se faire prévenir, ou vendre automatiquement au
// seuil (dans la limite de la position détenue à ce moment-là).
export default function AlertModal({ symbol, symbols, onClose, onCreated }) {
  const { t } = useI18n();
  const [form, setForm] = useState({
    symbol: symbol || "",
    direction: "above",
    threshold: "",
    action: "notify",
    quantity: "",
  });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (symbol) setForm((current) => ({ ...current, symbol }));
  }, [symbol]);

  function setField(name, value) {
    setForm((current) => ({ ...current, [name]: value }));
  }

  async function submit(event) {
    event.preventDefault();
    setError("");
    if (!form.symbol.trim()) {
      setError(t("Le symbole est obligatoire"));
      return;
    }
    if (!form.threshold || Number(form.threshold) <= 0) {
      setError(t("Le seuil doit être strictement positif"));
      return;
    }
    setBusy(true);
    try {
      const body = {
        symbol: form.symbol.trim().toUpperCase(),
        direction: form.direction,
        threshold: Number(form.threshold),
        action: form.action,
        label: "alert",
      };
      if (form.action === "auto_sell" && form.quantity.trim() !== "") {
        body.quantity = Number(form.quantity);
      }
      await api("/trading/alerts", { method: "POST", body: JSON.stringify(body) });
      onCreated(t("Alerte créée."));
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div
      className="alerts-overlay"
      onClick={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div className="alerts-modal" role="dialog" aria-modal="true">
        <h2>{t("Nouvelle alerte de prix")}</h2>
        <p className="modal-lead">
          {t("Surveillez un actif : soyez prévenu, ou laissez le simulateur vendre pour vous, dès que le seuil est atteint.")}
        </p>
        <form className="alerts-form" onSubmit={submit}>
          <label className="alerts-field">
            <span>{t("Actif")}</span>
            <input
              list="alerts-symbols"
              value={form.symbol}
              onChange={(event) => setField("symbol", event.target.value)}
              placeholder="AAPL"
              autoComplete="off"
            />
            <datalist id="alerts-symbols">
              {(symbols || []).map((item) => (
                <option key={item} value={item} />
              ))}
            </datalist>
          </label>

          <div className="alerts-radios">
            <button
              type="button"
              className={`alerts-radio${form.direction === "above" ? " on" : ""}`}
              onClick={() => setField("direction", "above")}
            >
              <strong>{t("passe au-dessus de")}</strong>
              <small>{t("déclenchée si le dernier cours monte au seuil")}</small>
            </button>
            <button
              type="button"
              className={`alerts-radio${form.direction === "below" ? " on" : ""}`}
              onClick={() => setField("direction", "below")}
            >
              <strong>{t("passe en dessous de")}</strong>
              <small>{t("déclenchée si le dernier cours descend au seuil")}</small>
            </button>
          </div>

          <label className="alerts-field">
            <span>{t("Seuil")}</span>
            <input
              type="number"
              step="any"
              min="0"
              value={form.threshold}
              onChange={(event) => setField("threshold", event.target.value)}
              placeholder={t("ex. 180")}
            />
          </label>

          <div>
            <p className="alerts-hint" style={{ marginBottom: "0.45rem" }}>
              {t("Action au déclenchement")}
            </p>
            <div className="alerts-radios">
              <button
                type="button"
                className={`alerts-radio${form.action === "notify" ? " on" : ""}`}
                onClick={() => setField("action", "notify")}
              >
                <strong>{t("Me notifier")}</strong>
                <small>{t("une notification, vous décidez")}</small>
              </button>
              <button
                type="button"
                className={`alerts-radio${form.action === "auto_sell" ? " on" : ""}`}
                onClick={() => setField("action", "auto_sell")}
              >
                <strong>{t("Vendre automatiquement")}</strong>
                <small>{t("un ordre de vente au dernier cours connu")}</small>
              </button>
            </div>
          </div>

          {form.action === "auto_sell" && (
            <label className="alerts-field">
              <span>{t("Quantité à vendre (facultatif : vide = toute la position)")}</span>
              <input
                type="number"
                step="any"
                min="0"
                value={form.quantity}
                onChange={(event) => setField("quantity", event.target.value)}
                placeholder={t("vends uniquement ce que vous détenez")}
              />
            </label>
          )}

          {error && <p className="alerts-error">{error}</p>}

          <div className="alerts-actions">
            <button type="button" className="ghost-btn" onClick={onClose}>
              {t("Annuler")}
            </button>
            <button type="submit" className="primary-btn" disabled={busy}>
              {busy ? t("Création...") : t("Créer l'alerte")}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
