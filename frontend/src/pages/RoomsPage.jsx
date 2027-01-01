import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../services/api.js";
import { useI18n } from "../context/I18nContext.jsx";
import { getLocale, t as traduire } from "../services/i18nStore.js";
import "./rooms.css";

const LEVEL = {
  debutant: { label: "Débutant", color: "#2dd4bf" },
  intermediaire: { label: "Intermédiaire", color: "#a78bfa" },
  pro: { label: "Pro", color: "#f59e0b" },
};
const ORDER = ["debutant", "intermediaire", "pro"];

const minutes = (s) => `${Math.round(s / 60)} ${traduire("min")}`;
const frDate = (iso) => new Date(iso).toLocaleDateString(getLocale(), { month: "short", year: "numeric" });

export default function RoomsPage() {
  const { t } = useI18n();
  const navigate = useNavigate();
  const [rooms, setRooms] = useState(null);
  const [themes, setThemes] = useState(null);
  const [themesError, setThemesError] = useState("");
  const [progress, setProgress] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");

  useEffect(() => {
    api("/formation/rooms")
      .then(setRooms)
      .catch((err) => setError(err.message));
    api("/formation/progress")
      .then(setProgress)
      .catch(() => {});
    api("/formation/themes")
      .then((data) => {
        setThemes(data);
        setThemesError("");
      })
      .catch((err) => setThemesError(err.message));
  }, []);

  async function enter(room) {
    setBusy(room.key);
    setError("");
    try {
      const state = await api(`/formation/rooms/${room.key}/start`, { method: "POST" });
      navigate(`/formation/salle/${state.run_id}`);
    } catch (err) {
      setError(err.message);
      setBusy("");
    }
  }

  if (error && !rooms) return <p className="status error">{error}</p>;
  if (!rooms) return <p className="status">Chargement…</p>;

  return (
    <section className="page rm">
      <div className="page-head">
        <div>
          <p className="page-kicker">{t("TradeLab / Communauté")}</p>
          <h1>{t("Formation : salles de marché")}</h1>
          <p className="page-lead">
            {t("Rejoue de vraies crises financières, jour après jour, avec un portefeuille virtuel de 100 000 $ et un temps limité. Les salles plus difficiles se débloquent avec ton niveau.")}
          </p>
        </div>
      </div>
      {error && <p className="status error">{error}</p>}

      {progress && (
        <div className="rm-progress">
          {progress.next_level ? (
            <>
              <p>
                <strong>{t("Ton niveau :")} {t(LEVEL[progress.level].label)}.</strong> {t("Valide")}{" "}
                {progress.required === 1 ? t("la salle") : t("les {n} salles", { n: progress.required })} {t("de ton niveau pour passer")}{" "}
                <strong>{t(progress.next_label)}</strong> {t("termine-les avant la fin du chronomètre avec au moins {score} points.", { score: progress.validation_score })}
              </p>
              <div className="rm-progress-bar">
                <div style={{ width: `${(progress.done / progress.required) * 100}%` }} />
              </div>
              <span className="rm-muted">
                {progress.done} / {progress.required} {t("salles validées")}
              </span>
            </>
          ) : (
            <p>
              <strong>{t("Niveau Pro : le plus haut niveau.")}</strong> {t("Améliore tes scores pour grimper dans le classement.")}
            </p>
          )}
        </div>
      )}

      {(themes || themesError) && (
        <div className="rm-group rm-themes">
          <h2>
            <span className="rm-dot" style={{ background: "#22d3ee" }} />
            {t("Formations thématiques")}
          </h2>
          <p className="rm-story" style={{ marginBottom: "0.9rem" }}>
            {t("Deux questionnaires pour comprendre les modules avancés de la plateforme : lis le glossaire, réponds, et repasse autant de fois que tu veux — seul ton meilleur score est conservé.")}
          </p>
          {themesError && (
            <p className="status error" role="alert">
              {t("Formations IA et Actuariat indisponibles :")} {themesError}
            </p>
          )}
          {themes && (
          <div className="rm-grid">
            {themes.map((th) => (
              <article key={th.theme} className="rm-card rm-theme-card">
                <div className="rm-card-top">
                  <h3>{t(th.title)}</h3>
                  {th.best_score !== null && (
                    <span className="rm-valid">
                      ✓ {th.best_score} / {th.max_score} pts
                    </span>
                  )}
                </div>
                <p className="rm-story">{t(th.story)}</p>
                <ul className="rm-meta">
                  <li>
                    <strong>{th.terms}</strong>
                    <span>{t("définitions")}</span>
                  </li>
                  <li>
                    <strong>{th.questions}</strong>
                    <span>{t("questions")}</span>
                  </li>
                  <li>
                    <strong>≈ {th.minutes} min</strong>
                    <span>{t("durée libre")}</span>
                  </li>
                </ul>
                <div className="rm-card-foot">
                  <span className="rm-best">
                    {th.best_score === null
                      ? t("Jamais tentée")
                      : t("Meilleur score : {score} / {max} pts · {essais} essai{s}", { score: th.best_score, max: th.max_score, essais: th.attempts, s: th.attempts > 1 ? "s" : "" })}
                  </span>
                  <button
                    className="rm-btn"
                    onClick={() => navigate(`/formation/theme/${th.theme}`)}
                  >
                    {th.best_score === null ? t("Découvrir") : t("Repasser")}
                  </button>
                </div>
              </article>
            ))}
          </div>
          )}
        </div>
      )}

      {ORDER.map((level) => {
        const group = rooms.filter((r) => r.level === level);
        if (!group.length) return null;
        return (
          <div key={level} className="rm-group">
            <h2>
              <span className="rm-dot" style={{ background: LEVEL[level].color }} />
              {t("Niveau {niveau}", { niveau: t(LEVEL[level].label) })}
            </h2>
            <div className="rm-grid">
              {group.map((room) => (
                <article key={room.key} className={`rm-card${room.locked ? " locked" : ""}`}>
                  <div className="rm-card-top">
                    <h3>{room.name}</h3>
                    {room.locked && <span className="rm-lock">🔒 {t("Verrouillée")}</span>}
                    {room.validated && <span className="rm-valid">✓ {t("Validée")}</span>}
                  </div>
                  <p className="rm-story">{room.story}</p>
                  <ul className="rm-meta">
                    <li>
                      <strong>{frDate(room.start)} → {frDate(room.end)}</strong>
                      <span>{t("période rejouée")}</span>
                    </li>
                    <li>
                      <strong>{room.total_days} {t("jours")}</strong>
                      <span>{t("de bourse")}</span>
                    </li>
                    <li>
                      <strong>{minutes(room.time_limit_seconds)}</strong>
                      <span>{t("chronomètre")}</span>
                    </li>
                  </ul>
                  <div className="rm-card-foot">
                    <span className="rm-best">
                      {room.best_score === null
                        ? t("Jamais jouée")
                        : t("Meilleur score : {score} / {max} pts · {essais} essai{s}", { score: room.best_score.toLocaleString(getLocale(), { minimumFractionDigits: 2, maximumFractionDigits: 2 }), max: "", essais: room.attempts, s: room.attempts > 1 ? "s" : "" })}
                    </span>
                    <button
                      className="rm-btn"
                      disabled={room.locked || busy === room.key}
                      onClick={() => enter(room)}
                    >
                      {room.active_run_id ? t("Reprendre") : t("Entrer")}
                    </button>
                  </div>
                </article>
              ))}
            </div>
          </div>
        );
      })}
    </section>
  );
}
