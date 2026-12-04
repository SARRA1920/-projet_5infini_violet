import { useState } from "react";
import "./ai-coach.css";

/* Pastille « ? » inline : une explication d'une ligne au survol, au clic ou
   au clavier (focus). Pensée pour les labels denses (tuiles, en-têtes de
   colonnes) — le débutant comprend sans quitter la page. */
export default function InfoTip({ label, children }) {
  const [open, setOpen] = useState(false);
  return (
    <span className="info-tip-wrap">
      <button
        type="button"
        className="info-tip-btn"
        aria-label={`Aide : ${label || "explication"}`}
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
        onMouseEnter={() => setOpen(true)}
        onMouseLeave={() => setOpen(false)}
        onFocus={() => setOpen(true)}
        onBlur={() => setOpen(false)}
      >
        ?
      </button>
      {open && (
        <span className="info-tip-pop" role="tooltip">
          {children}
        </span>
      )}
    </span>
  );
}
