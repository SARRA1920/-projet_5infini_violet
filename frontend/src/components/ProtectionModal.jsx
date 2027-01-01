import { useEffect, useState } from "react";
import { api } from "../services/api.js";
import { useI18n } from "../context/I18nContext.jsx";
import "./alerts.css";

// Modale de protection d'une position ouverte (page Portefeuille) : c'est ici
// que l'utilisateur CHOISIT son mode — vente automatique au seuil (moteur
// historique du carnet d'ordre) ou simple avertissement (alerte « notify »,
// aucune vente sans lui). Le mode en cours est rechargé à l'ouverture.
export default function ProtectionModal({ symbol, onClose, onSaved }) {
  const { t } = useI18n();
  const [state, setState] = useState(null);
  const [form, setForm] = useState({ stop_loss: "", take_profit: "", mode: "auto" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let alive = true;
    api("/trading/alerts/protection")
      .then((rows) => {
        if (!alive) return;
        const current = rows.find((row) => row.symbol === symbol) || null;
        setState(current);
        setForm({
          stop_loss: current?.stop_loss ?? "",
          take_profit: current?.take_profit ?? "",
          mode: current?.mode === "notify" ? "notify" : "auto",
        });
      })
      .catch(() => {
        if (alive) setState(null);
      });
    return () => {
      alive = false;
    };
  }, [symbol]);

  function setField(name, value) {
    setForm((current) => ({ ...current, [name]: value }));
  }

  function payload(stopLoss, takeProfit, mode) {
    return {
      stop_loss: stopLoss !== "" && stopLoss !== null ? Number(stopLoss) : null,
      take_profit: takeProfit !== "" && takeProfit !== null ? Number(takeProfit) : null,
      mode,
    };
  }

  async function save(event) {
    event.preventDefault();
    setError("");
    setBusy(true);
    try {
      await api(`/trading/alerts/protection/${encodeURIComponent(symbol)}`, {
        method: "PATCH",
        body: JSON.stringify(payload(form.stop_loss, form.take_profit, form.mode)),
      });
      onSaved(t("Protection mise à jour."));
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function clearProtection() {
    setError("");
    setBusy(true);
    try {
      await api(`/trading/alerts/protection/${encodeURIComponent(symbol)}`, {
        method: "PATCH",
        body: JSON.stringify(payload("", "", "auto")),
      });
      onSaved(t("Protection effacée."));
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
        <h2>{t("Protection de la position")} — {symbol}</h2>
        <p className="modal-lead">
          {t("Choisissez ce qui se passe quand le seuil est atteint : vente automatique, ou simple avertissement — vous gardez la main.")}
        </p>

        {!state && <p className="alerts-hint">{t("Chargement de la protection...")}</p>}

        {state && (
          <form className="alerts-form" onSubmit={save}>
            <div className="alerts-radios">
              <button
                type="button"
                className={`alerts-radio${form.mode === "auto" ? " on" : ""}`}
                onClick={() => setField("mode", "auto")}
              >
                <strong>{t("Vente automatique")}</strong>
                <small>{t("le simulateur vend au dernier cours connu dès que le seuil est atteint")}</small>
              </button>
              <button
                type="button"
                className={`alerts-radio${form.mode === "notify" ? " on" : ""}`}
                onClick={() => setField("mode", "notify")}
              >
                <strong>{t("M'avertir seulement")}</strong>
                <small>{t("aucune vente automatique : vous décidez")}</small>
              </button>
            </div>

            <div className="alerts-radios">
              <label className="alerts-field">
                <span>{t("Stop loss")}</span>
                <input
                  type="number"
                  step="any"
                  min="0"
                  value={form.stop_loss}
                  onChange={(event) => setField("stop_loss", event.target.value)}
                  placeholder={t("sous le cours actuel")}
                />
              </label>
              <label className="alerts-field">
                <span>{t("Take profit")}</span>
                <input
                  type="number"
                  step="any"
                  min="0"
                  value={form.take_profit}
                  onChange={(event) => setField("take_profit", event.target.value)}
                  placeholder={t("au-dessus du cours actuel")}
                />
              </label>
            </div>

            {error && <p className="alerts-error">{error}</p>}

            <div className="alerts-actions">
              <button type="button" className="ghost-btn" onClick={clearProtection} disabled={busy}>
                {t("Effacer la protection")}
              </button>
              <button type="submit" className="primary-btn" disabled={busy}>
                {busy ? t("Enregistrement...") : t("Enregistrer la protection")}
              </button>
            </div>
            <button
              type="button"
              className="ghost-btn"
              style={{ width: "100%" }}
              onClick={onClose}
            >
              {t("Annuler")}
            </button>
          </form>
        )}
      </div>
    </div>
  );
}
