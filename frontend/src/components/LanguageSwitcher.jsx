import { useEffect, useState } from "react";
import { LANGUES, getLangue, setLangue, subscribe } from "../services/i18nStore.js";

// Sélecteur de langue : bouton compact (initiales de la langue, ex. "FR")
// et menu déroulant avec les 4 langues. Persisté dans localStorage, donc
// valable pour toutes les prochaines sessions. Placé dans la barre
// supérieure de la coque principale et sur les pages d'authentification.
export default function LanguageSwitcher() {
  const [langue, majLangue] = useState(getLangue);
  const [ouvert, setOuvert] = useState(false);
  useEffect(() => subscribe(majLangue), []);

  function choisir(code) {
    setLangue(code);
    setOuvert(false);
  }

  const courante = LANGUES.find((l) => l.code === langue) || LANGUES[0];

  return (
    <div className="lang-switch" onBlur={(e) => { if (!e.currentTarget.contains(e.relatedTarget)) setOuvert(false); }}>
      <button
        type="button"
        className="lang-btn"
        aria-haspopup="listbox"
        aria-expanded={ouvert}
        aria-label="Language / Langue / Idioma / اللغة"
        onClick={() => setOuvert(!ouvert)}
      >
        <svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true">
          <circle cx="12" cy="12" r="10" fill="none" stroke="currentColor" strokeWidth="1.8" />
          <path d="M3 12h18M12 3c2.5 2.5 3.5 5.5 3.5 9s-1 6.5-3.5 9c-2.5-2.5-3.5-5.5-3.5-9s1-6.5 3.5-9z" fill="none" stroke="currentColor" strokeWidth="1.2" />
        </svg>
        {courante.short}
      </button>
      {ouvert && (
        <div className="lang-menu" role="listbox">
          {LANGUES.map((l) => (
            <button
              key={l.code}
              type="button"
              role="option"
              aria-selected={l.code === langue}
              className={`lang-option${l.code === langue ? " active" : ""}`}
              onClick={() => choisir(l.code)}
            >
              {l.label}
              {l.code === langue && (
                <svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true">
                  <path d="M5 13l4 4L19 7" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
                </svg>
              )}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
