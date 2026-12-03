import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../services/api.js";
import "./arcade.css";

// Marchés = les types d'actifs existants en base (action, obligation, matière
// première, devise). On ne choisit plus un actif precis : un actif de ce marché est
// tiré au hasard pour subir le choc + suite IA, les autres actifs jouables du même
// marché restent tradables normalement pendant la partie (vrai portefeuille diversifié).
const MARKET_LABELS = {
  stock: "Actions",
  bond: "Obligations",
  commodity: "Matières premières",
  forex: "Devises",
};
const MARKET_ORDER = ["stock", "bond", "commodity", "forex"];

export default function MultiplayerLobbyPage() {
  const navigate = useNavigate();
  const [code, setCode] = useState("");
  const [market, setMarket] = useState(""); // "" = marché tiré au hasard
  const [markets, setMarkets] = useState([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    api("/salles-de-jeu/multijoueur/marches")
      .then(({ markets }) => setMarkets(markets))
      .catch(() => {});
  }, []);

  async function createRoom() {
    setBusy(true);
    setError("");
    try {
      const state = await api("/salles-de-jeu/multijoueur/rooms", {
        method: "POST",
        body: JSON.stringify({ tick_seconds: 15, market: market || null }),
      });
      navigate(`/salles-de-jeu/temps-reel/${state.room_id}`);
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  }

  async function joinRoom(e) {
    e.preventDefault();
    if (!code.trim()) return;
    setBusy(true);
    setError("");
    try {
      const state = await api("/salles-de-jeu/multijoueur/rooms/join", {
        method: "POST",
        body: JSON.stringify({ code: code.trim().toUpperCase() }),
      });
      navigate(`/salles-de-jeu/temps-reel/${state.room_id}`);
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  }

  const byKey = Object.fromEntries(markets.map((m) => [m.market, m]));
  const orderedMarkets = MARKET_ORDER.filter((k) => byKey[k]);

  return (
    <section className="page ag">
      <div className="ag-header">
        <p className="ag-prompt">Salle de jeu · temps réel</p>
        <h1>Même salle en temps réel</h1>
        <p className="page-lead">
          La même logique que la salle avec IA (choc + suite calculée par l'IA), mais
          partagée : tous les joueurs voient le même choc, au même jour, et le jour
          avance tout seul. Choisis un marché : un de ses actifs subira le choc, les
          autres restent tradables normalement — à toi de construire ton portefeuille.
          Crée une salle ou rejoins celle d'un camarade avec son code.
        </p>
      </div>
      {error && <p className="status error">{error}</p>}

      <div className="ag-lobby-grid">
        <div className="ag-lobby-card">
          <h3>Créer une salle</h3>
          <p>Tu deviens l'hôte. Un code à 6 caractères sera généré pour inviter les autres.</p>
          <label className="ag-lobby-select-label">
            Marché
            <select
              className="ag-lobby-select"
              value={market}
              onChange={(e) => setMarket(e.target.value)}
              disabled={busy}
            >
              <option value="">Aléatoire</option>
              {orderedMarkets.map((k) => (
                <option key={k} value={k}>
                  {MARKET_LABELS[k] || k} ({byKey[k].count} actifs)
                </option>
              ))}
            </select>
          </label>
          <button className="ag-btn" disabled={busy} onClick={createRoom}>
            ▶ Créer une salle
          </button>
        </div>
        <div className="ag-lobby-card">
          <h3>Rejoindre une salle</h3>
          <p>Entre le code partagé par l'hôte pour rejoindre sa partie en cours.</p>
          <form onSubmit={joinRoom} className="ag-lobby-join">
            <input
              value={code}
              onChange={(e) => setCode(e.target.value)}
              placeholder="CODE"
              maxLength={8}
              disabled={busy}
            />
            <button className="ag-btn" type="submit" disabled={busy || !code.trim()}>
              Rejoindre
            </button>
          </form>
        </div>
      </div>
    </section>
  );
}
