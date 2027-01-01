import { useEffect, useRef, useState } from "react";
import {
  guideEnabled,
  readPageState,
  writePageState,
  subscribe,
} from "./coachStore.js";
import "./ai-coach.css";

/* Carte « coach IA » : aide contextuelle, non bloquante, présente sur toutes
   les pages du module IA.
   - se déplace par sa barre de titre, se redimensionne par le coin bas-droit ;
   - fermée, elle devient une pastille « ? » cliquable (rien ne disparaît) ;
   - position, taille et état ouverts/fermé sont mémorisés par page ;
   - le toggle « Guide débutant » de l'en-tête du module IA coupe tout.
   - `defs` (optionnel) : cartes de définitions de mots, pour le guide de
     toute l'application (mêmes cartes que la Formation).
   Aide autonome : aucune dépendance hors du module IA. */

const MIN_W = 260;
const MIN_H = 150;
const MAX_W = 440;
const MAX_H = 560;

const BULB = (
  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d="M9 18h6" />
    <path d="M10 21h4" />
    <path d="M12 3a6 6 0 0 0-4 10.5c.6.6 1 1.5 1 2.5h6c0-1 .4-1.9 1-2.5A6 6 0 0 0 12 3z" />
  </svg>
);

export default function AiCoach({ page, title, accent = "cyan", points, defs, fact }) {
  const [enabled, setEnabled] = useState(guideEnabled());
  const [state, setState] = useState(() => ({
    open: true,
    x: null, // null → position par défaut (bas gauche)
    y: null,
    w: 320,
    ...readPageState(page),
  }));
  const cardRef = useRef(null);
  const stateRef = useRef(state);

  useEffect(() => {
    stateRef.current = state;
  }, [state]);

  useEffect(() => subscribe(() => setEnabled(guideEnabled())), []);

  // Garde la carte dans le viewport si la fenêtre rétrécit.
  useEffect(() => {
    const onResize = () => {
      setState((s) => {
        if (s.x == null || s.y == null) return s;
        const w = Math.min(s.w || 320, window.innerWidth - 8);
        return {
          ...s,
          w,
          x: Math.min(Math.max(4, s.x), Math.max(4, window.innerWidth - w - 4)),
          y: Math.min(Math.max(4, s.y), Math.max(4, window.innerHeight - 56)),
        };
      });
    };
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, []);

  // Déplacement : mémorisé uniquement au relâchement (pas d'écriture à chaque pixel).
  function onDragStart(e) {
    if (e.button !== 0) return;
    const card = cardRef.current;
    if (!card) return;
    const rect = card.getBoundingClientRect();
    const offset = { dx: e.clientX - rect.left, dy: e.clientY - rect.top };
    e.preventDefault();
    const move = (ev) => {
      const w = card.offsetWidth;
      const h = card.offsetHeight;
      const x = Math.min(Math.max(4, ev.clientX - offset.dx), Math.max(4, window.innerWidth - w - 4));
      const y = Math.min(Math.max(4, ev.clientY - offset.dy), Math.max(4, window.innerHeight - Math.min(h, 48) - 4));
      setState((s) => ({ ...s, x, y }));
    };
    const up = () => {
      writePageState(page, stateRef.current);
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  }

  // Redimensionnement par la poignée, borné (MIN/MAX) et contraint au viewport.
  function onResizeStart(e) {
    if (e.button !== 0) return;
    e.preventDefault();
    e.stopPropagation();
    const card = cardRef.current;
    if (!card) return;
    const rect = card.getBoundingClientRect();
    const start = { x: e.clientX, y: e.clientY, w: rect.width, h: rect.height };
    const move = (ev) => {
      const w = Math.min(MAX_W, Math.max(MIN_W, start.w + ev.clientX - start.x));
      const h = Math.min(MAX_H, Math.max(MIN_H, start.h + ev.clientY - start.y));
      setState((s) => ({ ...s, w, h }));
    };
    const up = () => {
      writePageState(page, stateRef.current);
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  }

  function update(next) {
    setState((s) => {
      const merged = { ...s, ...next };
      writePageState(page, merged);
      return merged;
    });
  }

  if (!enabled) return null;

  // Position : soit celle mémorisée, soit la position par défaut (CSS : bas gauche).
  const dragged = state.x != null && state.y != null;
  const style = dragged
    ? { left: state.x, top: state.y, bottom: "auto", width: state.w, ...(state.h ? { height: state.h } : {}) }
    : { width: state.w };

  if (!state.open) {
    return (
      <button
        type="button"
        className={`ai-coach-bubble accent-${accent}`}
        onClick={() => update({ open: true })}
        aria-label={`Réouvrir l'aide : ${title}`}
        title={`Aide : ${title}`}
      >
        ?
      </button>
    );
  }

  return (
    <aside
      ref={cardRef}
      className={`ai-coach accent-${accent}`}
      style={style}
      aria-label={title}
    >
      <header className="ai-coach-head" onPointerDown={onDragStart}>
        <span className="ai-coach-icon" aria-hidden="true">
          {BULB}
        </span>
        <strong className="ai-coach-title">{title}</strong>
        <button
          type="button"
          className="ai-coach-close"
          aria-label="Réduire l'aide (une pastille « ? » restera ici)"
          title="Réduire — une pastille « ? » restera accessible"
          onClick={() => update({ open: false })}
        >
          ×
        </button>
      </header>
      <div className="ai-coach-body">
        <ul>
          {points.map((p, i) => (
            <li key={i}>
              <strong>{p[0]}</strong> — {p[1]}
            </li>
          ))}
        </ul>
        {defs && defs.length > 0 && (
          <div className="ai-coach-defs">
            <p className="ai-coach-defs-title">Les mots de la page</p>
            {defs.map((d, i) => (
              <article key={i} className="ai-coach-def">
                <h4>{d[0]}</h4>
                <p>{d[1]}</p>
              </article>
            ))}
          </div>
        )}
        {fact && (
          <p className="ai-coach-fact">
            <span>Le savais-tu ?</span> {fact}
          </p>
        )}
      </div>
      <footer className="ai-coach-foot">
        Déplace-moi par la barre de titre · coin bas-droit pour redimensionner
      </footer>
      <span className="ai-coach-resize" onPointerDown={onResizeStart} aria-hidden="true" />
    </aside>
  );
}
