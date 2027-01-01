import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../services/api.js";
import { formatDateTime, formatDecimal } from "../services/format.js";
import { useI18n } from "../context/I18nContext.jsx";
import "./alerts.css";

const POLL_MS = 30000; // la cloche interroge le compteur toutes les 30 s

// Cloche de notifications de la barre supérieure : alertes déclenchées
// (avertissements, ventes automatiques) et clôtures automatiques SL/TP du
// carnet d'ordre. Les événements proviennent du planificateur : ils se sont
// peut-être produits pendant que l'utilisateur n'avait pas l'écran ouvert.
export default function AlertBell() {
  const { t } = useI18n();
  const navigate = useNavigate();
  const [data, setData] = useState({ unseen: 0, items: [] });
  const [open, setOpen] = useState(false);
  const boxRef = useRef(null);

  useEffect(() => {
    let alive = true;
    const load = () =>
      api("/trading/alerts/notifications")
        .then((next) => {
          if (alive) setData(next);
        })
        .catch(() => {});
    load();
    const timer = setInterval(load, POLL_MS);
    return () => {
      alive = false;
      clearInterval(timer);
    };
  }, []);

  // Clic hors de la cloche : referme le menu (même ergonomie que le
  // sélecteur de langue).
  useEffect(() => {
    if (!open) return undefined;
    function onDocClick(event) {
      if (boxRef.current && !boxRef.current.contains(event.target)) setOpen(false);
    }
    document.addEventListener("mousedown", onDocClick);
    return () => document.removeEventListener("mousedown", onDocClick);
  }, [open]);

  async function markAllSeen() {
    try {
      await api("/trading/alerts/seen-all", { method: "POST" });
      const next = await api("/trading/alerts/notifications");
      setData(next);
    } catch {
      // réseau indisponible : la cloche retentera au prochain passage
    }
  }

  function chip(label) {
    if (label === "stop_loss") return { text: t("Stop loss"), danger: true };
    if (label === "take_profit") return { text: t("Take profit"), danger: false };
    if (label === "auto_close") return { text: t("Clôture auto."), danger: true };
    return { text: t("Alerte"), danger: false };
  }

  return (
    <div className="alert-bell" ref={boxRef}>
      <button
        type="button"
        className="alert-bell-btn"
        aria-haspopup="true"
        aria-expanded={open}
        aria-label={t("Notifications")}
        title={t("Alertes et notifications")}
        onClick={() => setOpen(!open)}
      >
        <svg viewBox="0 0 24 24" width="17" height="17" aria-hidden="true">
          <path
            d="M12 3a6 6 0 0 0-6 6v3.2c0 .5-.2 1-.5 1.4L4 16h16l-1.5-2.4a2.5 2.5 0 0 1-.5-1.4V9a6 6 0 0 0-6-6z"
            fill="none"
            stroke="currentColor"
            strokeWidth="1.8"
            strokeLinejoin="round"
          />
          <path d="M9.8 19a2.3 2.3 0 0 0 4.4 0" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
        </svg>
        {data.unseen > 0 && (
          <span className="alert-bell-badge">{data.unseen > 9 ? "9+" : data.unseen}</span>
        )}
      </button>

      {open && (
        <div className="alert-bell-menu" role="dialog" aria-label={t("Alertes et notifications")}>
          <div className="alert-bell-head">
            <strong>{t("Notifications")}</strong>
            {data.unseen > 0 && (
              <button type="button" onClick={markAllSeen}>
                {t("Tout marquer comme lu")}
              </button>
            )}
          </div>

          {data.items.length === 0 && (
            <p className="alert-bell-empty">{t("Aucune notification pour le moment.")}</p>
          )}

          {data.items.map((row) => {
            const info = chip(row.label);
            const direction =
              row.direction === "above"
                ? t("passe au-dessus de")
                : t("passe en dessous de");
            return (
              <div key={row.id} className={`alert-item${row.seen ? "" : " unseen"}`}>
                <div className="alert-item-top">
                  <span className={`alert-item-chip${info.danger ? " danger" : ""}`}>{info.text}</span>
                  <strong>{row.symbol}</strong>
                  <time>{formatDateTime(row.triggered_at)}</time>
                </div>
                <p className="alert-item-line">
                  {direction} {formatDecimal(row.threshold)}
                  {row.triggered_price !== null && row.triggered_price !== undefined && (
                    <> — {t("au cours de")} {formatDecimal(row.triggered_price)}</>
                  )}
                </p>
                {row.note && <p className="alert-item-note">{t(row.note)}</p>}
              </div>
            );
          })}

          <div className="alert-bell-foot">
            <button
              type="button"
              onClick={() => {
                setOpen(false);
                navigate("/marches");
              }}
            >
              {t("Voir toutes les alertes")}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
