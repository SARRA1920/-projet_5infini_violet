import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../services/api.js";
import "./rooms.css";

const LEVEL = {
  debutant: { label: "Débutant", color: "#2dd4bf" },
  intermediaire: { label: "Intermédiaire", color: "#a78bfa" },
  pro: { label: "Pro", color: "#f59e0b" },
};
const ORDER = ["debutant", "intermediaire", "pro"];

const minutes = (s) => `${Math.round(s / 60)} min`;
const frDate = (iso) => new Date(iso).toLocaleDateString("fr-FR", { month: "short", year: "numeric" });

export default function RoomsPage() {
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
          <p className="page-kicker">TradeLab / Communauté</p>
          <h1>Formation : salles de marché</h1>
          <p className="page-lead">
            Rejoue de vraies crises financières, jour après jour, avec un portefeuille virtuel de 100 000 $
            et un temps limité. Les salles plus difficiles se débloquent avec ton niveau.
          </p>
        </div>
      </div>
      {error && <p className="status error">{error}</p>}

      {progress && (
        <div className="rm-progress">
          {progress.next_level ? (
            <>
              <p>
                <strong>Ton niveau : {LEVEL[progress.level].label}.</strong> Valide{" "}
                {progress.required === 1 ? "la salle" : `les ${progress.required} salles`} de ton niveau pour passer{" "}
                <strong>{progress.next_label}</strong> : termine-les avant la fin du chronomètre avec au moins{" "}
                {progress.validation_score} points.
              </p>
              <div className="rm-progress-bar">
                <div style={{ width: `${(progress.done / progress.required) * 100}%` }} />
              </div>
              <span className="rm-muted">
                {progress.done} / {progress.required} salles validées
              </span>
            </>
          ) : (
            <p>
              <strong>Niveau Pro : le plus haut niveau.</strong> Améliore tes scores pour grimper dans le classement.
            </p>
          )}
        </div>
      )}

      {(themes || themesError) && (
        <div className="rm-group rm-themes">
          <h2>
            <span className="rm-dot" style={{ background: "#22d3ee" }} />
            Formations thématiques
          </h2>
          <p className="rm-story" style={{ marginBottom: "0.9rem" }}>
            Deux questionnaires pour comprendre les modules avancés de la plateforme : lis le
            glossaire, réponds, et repasse autant de fois que tu veux — seul ton meilleur score
            est conservé.
          </p>
          {themesError && (
            <p className="status error" role="alert">
              Formations IA et Actuariat indisponibles : {themesError}
            </p>
          )}
          {themes && (
          <div className="rm-grid">
            {themes.map((t) => (
              <article key={t.theme} className="rm-card rm-theme-card">
                <div className="rm-card-top">
                  <h3>{t.title}</h3>
                  {t.best_score !== null && (
                    <span className="rm-valid">
                      ✓ {t.best_score} / {t.max_score} pts
                    </span>
                  )}
                </div>
                <p className="rm-story">{t.story}</p>
                <ul className="rm-meta">
                  <li>
                    <strong>{t.terms}</strong>
                    <span>définitions</span>
                  </li>
                  <li>
                    <strong>{t.questions}</strong>
                    <span>questions</span>
                  </li>
                  <li>
                    <strong>≈ {t.minutes} min</strong>
                    <span>durée libre</span>
                  </li>
                </ul>
                <div className="rm-card-foot">
                  <span className="rm-best">
                    {t.best_score === null
                      ? "Jamais tentée"
                      : `Meilleur score : ${t.best_score} / ${t.max_score} pts · ${t.attempts} essai${t.attempts > 1 ? "s" : ""}`}
                  </span>
                  <button
                    className="rm-btn"
                    onClick={() => navigate(`/formation/theme/${t.theme}`)}
                  >
                    {t.best_score === null ? "Découvrir" : "Repasser"}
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
              Niveau {LEVEL[level].label}
            </h2>
            <div className="rm-grid">
              {group.map((room) => (
                <article key={room.key} className={`rm-card${room.locked ? " locked" : ""}`}>
                  <div className="rm-card-top">
                    <h3>{room.name}</h3>
                    {room.locked && <span className="rm-lock">🔒 Verrouillée</span>}
                    {room.validated && <span className="rm-valid">✓ Validée</span>}
                  </div>
                  <p className="rm-story">{room.story}</p>
                  <ul className="rm-meta">
                    <li>
                      <strong>{frDate(room.start)} → {frDate(room.end)}</strong>
                      <span>période rejouée</span>
                    </li>
                    <li>
                      <strong>{room.total_days} jours</strong>
                      <span>de bourse</span>
                    </li>
                    <li>
                      <strong>{minutes(room.time_limit_seconds)}</strong>
                      <span>chronomètre</span>
                    </li>
                  </ul>
                  <div className="rm-card-foot">
                    <span className="rm-best">
                      {room.best_score === null
                        ? "Jamais jouée"
                        : `Meilleur score : ${room.best_score.toLocaleString("fr-FR", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} pts · ${room.attempts} essai${room.attempts > 1 ? "s" : ""}`}
                    </span>
                    <button
                      className="rm-btn"
                      disabled={room.locked || busy === room.key}
                      onClick={() => enter(room)}
                    >
                      {room.active_run_id ? "Reprendre" : "Entrer"}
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
