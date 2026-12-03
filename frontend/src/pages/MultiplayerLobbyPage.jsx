import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../services/api.js";
import "./arcade.css";

// Regroupement par marché : les types d'actifs existent déjà en base (action,
// obligation, matière première, devise) et correspondent à ce que Sarra décrit
// (marché actions, matières premières comme l'or, devises...).
const GROUP_LABELS = {
  stock: "Actions",
  bond: "Obligations",
  commodity: "Matières premières",
  forex: "Devises",
};
const GROUP_ORDER = ["stock", "bond", "commodity", "forex"];

export default function MultiplayerLobbyPage() {
  const navigate = useNavigate();
  const [code, setCode] = useState("");
  const [symbol, setSymbol] = useState(""); // "" = aléatoire
  const [groups, setGroups] = useState({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    api("/salles-de-jeu/multijoueur/actifs-eligibles")
      .then(({ assets }) => {
        const byType = {};
        for (const a of assets) {
          (byType[a.asset_type] ||= []).push(a);
        }
        setGroups(byType);
      })
      .catch(() => {});
  }, []);

  async function createRoom() {
    setBusy(true);
    setError("");
    try {
      const state = await api("/salles-de-jeu/multijoueur/rooms", {
        method: "POST",
        body: JSON.stringify({ tick_seconds: 15, symbol: symbol || null }),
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

  const hasGroups = Object.keys(groups).length > 0;

  return (
    <section className="page ag">
      <div className="ag-header">
        <p className="ag-prompt">Salle de jeu · temps réel</p>
        <h1>Même salle en temps réel</h1>
        <p className="page-lead">
          La même logique que la salle avec IA (choc + suite calculée par l'IA), mais
          partagée : tous les joueurs voient le même choc, au même jour, et le jour
          avance tout seul. Crée une salle ou rejoins celle d'un camarade avec son code.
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
              value={symbol}
              onChange={(e) => setSymbol(e.target.value)}
              disabled={busy}
            >
              <option value="">Aléatoire</option>
              {hasGroups &&
                GROUP_ORDER.filter((g) => groups[g]?.length).map((g) => (
                  <optgroup key={g} label={GROUP_LABELS[g] || g}>
                    {groups[g].map((a) => (
                      <option key={a.symbol} value={a.symbol}>
                        {a.name}
                      </option>
                    ))}
                  </optgroup>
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
