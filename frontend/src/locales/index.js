import { en } from "./en.js";
import { es } from "./es.js";
import { ar } from "./ar.js";

// Point d'entrée des dictionnaires : importé une seule fois par main.jsx,
// avant le premier rendu (voir services/i18nStore.js).
export const LANG_DICTIONARIES = { en, es, ar };
