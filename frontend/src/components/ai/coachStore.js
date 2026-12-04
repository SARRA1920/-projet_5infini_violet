// État partagé du guide débutant du module IA, persisté dans localStorage.
// Toggle global  : "iaGuide.enabled"  → "1"/"0"
// État par page  : "iaGuide.page.<page>" → { open, x, y, w, h }

const KEY_ENABLED = "iaGuide.enabled";
const KEY_PAGE = "iaGuide.page.";

export function guideEnabled() {
  try {
    return localStorage.getItem(KEY_ENABLED) !== "0";
  } catch {
    return true;
  }
}

export function setGuideEnabled(on) {
  try {
    localStorage.setItem(KEY_ENABLED, on ? "1" : "0");
  } catch {
    /* stockage indisponible : on ignore, l'état restera volatil */
  }
  // Synchronise tous les composants ouverts dans la même page.
  window.dispatchEvent(new CustomEvent("ia-guide-changed"));
}

export function readPageState(page) {
  try {
    return JSON.parse(localStorage.getItem(KEY_PAGE + page) || "null");
  } catch {
    return null;
  }
}

export function writePageState(page, state) {
  try {
    localStorage.setItem(KEY_PAGE + page, JSON.stringify(state));
  } catch {
    /* ignore */
  }
}

export function subscribe(fn) {
  window.addEventListener("ia-guide-changed", fn);
  return () => window.removeEventListener("ia-guide-changed", fn);
}
