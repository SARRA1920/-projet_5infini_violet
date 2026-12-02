import { formatDecimal } from "../services/format.js";

// Pourcentage à partir d'un Decimal reçu en texte de l'API.
export function pct(value) {
  if (value === null || value === undefined) return "—";
  return `${formatDecimal(value)} %`;
}

// Nombre JS (float de l'API) -> texte français avec 2 décimales.
export function num(value, signed = false) {
  if (value === null || value === undefined) return "—";
  const text = Math.abs(value) < 0.005 ? "0.00" : value.toFixed(2);
  const formatted = formatDecimal(text);
  return signed && value > 0 ? `+${formatted}` : formatted;
}

// Pourcentage de largeur pour la jauge (affichage seulement, aucun calcul métier).
function width(value, max) {
  const v = Math.max(0, Number(value));
  return `${Math.min(100, (v / max) * 100)}%`;
}

export function Jauge({ avant, apres, seuil }) {
  const max = Math.max(Number(avant), Number(apres ?? 0), Number(seuil) * 2) * 1.1;
  const sous = apres !== null && Number(apres) < Number(seuil);
  return (
    <>
      <div className="gauge" aria-label="Ratio fonds propres sur crédits, avant et après le choc">
        <div className="gauge-fill ghost" style={{ width: width(avant, max) }} />
        <div className={sous ? "gauge-fill low" : "gauge-fill"} style={{ width: width(apres ?? 0, max) }} />
        <div className="gauge-threshold" style={{ left: width(seuil, max) }} title="Seuil" />
      </div>
      <div className="gauge-legend">
        <span>0 %</span>
        <span>seuil {formatDecimal(seuil)} %</span>
        <span>avant : {pct(avant)}</span>
      </div>
    </>
  );
}

// Barres de différences centrées sur zéro. `items` : { cle, libelle, valeur } ;
// `bonne(valeur)` dit si la valeur est favorable (vert) ou non (rouge).
export function BarresCentrees({ items, minMax = 0.05, bonne = (v) => v >= 0 }) {
  const max = Math.max(minMax, ...items.map((i) => Math.abs(i.valeur)));
  return items.map((i) => (
    <div className="shap-row" key={i.cle}>
      <span>{i.libelle}</span>
      <div className="shap-track">
        <div
          className={i.valeur >= 0 ? "shap-bar pos" : "shap-bar neg"}
          style={{
            width: `${(Math.abs(i.valeur) / max) * 50}%`,
            background: bonne(i.valeur) ? "#3dd68c" : "#ff5d73",
          }}
        />
      </div>
      <span className={`shap-value ${bonne(i.valeur) ? "up" : "down"}`}>{num(i.valeur, true)}</span>
    </div>
  ));
}
