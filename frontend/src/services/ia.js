// Module IA : appels API vers /api/ia et formatage.
// Les rendements et scores arrivent en fractions (0.023 = 2,3 %).
import { api } from "./api.js";

export function iaApi(path, params) {
  const query = params ? `?${new URLSearchParams(params)}` : "";
  return api(`/api/ia${path}${query}`);
}

export function postIa(path, body) {
  return api(`/api/ia${path}`, { method: "POST", body: JSON.stringify(body) });
}

// Les formats suivent la langue de l'interface (recréés à chaque appel :
// Intl met en cache en interne, le coût est négligeable).
import { getLocale, t } from "./i18nStore.js";

const percent = () => new Intl.NumberFormat(getLocale(), {
  style: "percent",
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});
const price = () => new Intl.NumberFormat(getLocale(), {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

const missing = (value) => value === null || value === undefined || Number.isNaN(value);

export const fmtPct = (value) => (missing(value) ? "—" : percent().format(value));
export const fmtPrice = (value) => (missing(value) ? "—" : price().format(value));
export const toneOf = (value) => (missing(value) || value === 0 ? "" : value > 0 ? "up" : "down");

// Étiquettes lisibles pour les actions et labels de sentiment (traduites).
export const ACTION_LABELS = { BUY: () => t("Acheter"), SELL: () => t("Vendre"), HOLD: () => t("Conserver") };
export const ACTION_TONES = { BUY: "up", SELL: "down", HOLD: "" };
export const SENTIMENT_LABELS = { positif: () => t("Positif"), neutre: () => t("Neutre"), négatif: () => t("Négatif") };
export const SENTIMENT_TONES = { positif: "up", neutre: "", négatif: "down" };

// Horizons proposés à l'utilisateur (en jours) — court terme uniquement :
// au-delà de quelques jours, la précision mesurée devient du bruit.
export const HORIZONS = [
  { value: 1, label: "J+1" },
  { value: 2, label: "J+2" },
  { value: 3, label: "J+3" },
];
