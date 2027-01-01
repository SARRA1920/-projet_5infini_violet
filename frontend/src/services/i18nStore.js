// Cœur de l'internationalisation (zéro dépendance).
// Le français est la langue source : les chaînes du code SONT les clés.
// Les dictionnaires (en, es, ar) traduisent ces clés ; toute clé absente
// retombe élégamment sur le français — la plateforme reste lisible même
// partiellement traduite.
//
// Architecture : ce module est volontairement hors React (comme coachStore)
// pour être utilisable aussi depuis services/api.js (messages d'erreur du
// backend) et services/format.js (formats des nombres et dates). Le contexte
// React (context/I18nContext.jsx) s'abonne via subscribe() et re-rendre.

export const LANGUES = [
  { code: "fr", label: "Français", short: "FR" },
  { code: "en", label: "English", short: "EN" },
  { code: "es", label: "Español", short: "ES" },
  { code: "ar", label: "العربية", short: "AR" },
];

const CLE = "tradelab_lang";
let listeners = new Set();
let langue = initLangue();

// Locales ICU par langue. Pour l'arabe : Tunisie avec chiffres latins
// (usage courant en finance tunisienne), séparateurs comme en français.
const LOCALES = {
  fr: "fr-FR",
  en: "en-GB",
  es: "es-ES",
  ar: "ar-TN-u-nu-latn",
};

function initLangue() {
  try {
    const stockee = localStorage.getItem(CLE);
    if (stockee && LANGUES.some((l) => l.code === stockee)) return stockee;
  } catch {
    // stockage indisponible : détection navigateur
  }
  const nav = (navigator.language || "fr").toLowerCase();
  if (nav.startsWith("ar")) return "ar";
  if (nav.startsWith("es")) return "es";
  if (nav.startsWith("en")) return "en";
  return "fr";
}

// Dictionnaires fusionnés par langue (remplis par locales/index.js).
let dictionnaires = { en: {}, es: {}, ar: {} };

export function enregistrerDictionnaires(dicts) {
  dictionnaires = dicts;
}

export function getLangue() {
  return langue;
}

export function getLocale() {
  return LOCALES[langue] || LOCALES.fr;
}

export function estRTL() {
  return langue === "ar";
}

function appliquerDocument() {
  const racine = document.documentElement;
  racine.setAttribute("lang", langue === "ar" ? "ar" : langue);
  // RTL (droite-à-gauche) pour l'arabe : la coque et les pages s'inversent.
  racine.setAttribute("dir", langue === "ar" ? "rtl" : "ltr");
}

export function setLangue(code) {
  if (!LANGUES.some((l) => l.code === code) || code === langue) return;
  langue = code;
  try {
    localStorage.setItem(CLE, code);
  } catch {
    // stockage indisponible : la langue reste valable pour la session
  }
  appliquerDocument();
  listeners.forEach((fn) => fn(code));
}

export function subscribe(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

// Traduction : t("Tableau de bord") ou t("Question {n} / {total}", { n: 1, total: 12 }).
// - français : la clé elle-même (aucun dictionnaire nécessaire) ;
// - autre langue : dictionnaire[clé], sinon repli sur le français ;
// - {param} remplacé par sa valeur.
export function t(cle, params) {
  const dict = dictionnaires[langue];
  let texte = (dict && dict[cle]) || cle;
  if (params) {
    for (const [nom, valeur] of Object.entries(params)) {
      texte = texte.split(`{${nom}}`).join(String(valeur));
    }
  }
  return texte;
}

// Applique la langue au <html> dès le chargement (avant le premier rendu).
appliquerDocument();
