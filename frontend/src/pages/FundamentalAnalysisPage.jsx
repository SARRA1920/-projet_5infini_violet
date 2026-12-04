import { useEffect, useState } from "react";
import BacktestPanel from "../components/BacktestPanel.jsx";
import FundamentalPanel from "../components/FundamentalPanel.jsx";
import { api } from "../services/api.js";
import "./trading.css";
import "./analysis.css";

export default function FundamentalAnalysisPage() {
  const [quotes, setQuotes] = useState([]);
  const [symbol, setSymbol] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    api("/quotes")
      .then((rows) => {
        setQuotes(rows);
        if (rows.length)
          setSymbol((rows.find((r) => r.symbol === "AAPL") || rows[0]).symbol);
      })
      .catch((err) => setError(`Cours indisponibles : ${err.message}`));
  }, []);

  return (
    <section className="page">
      <div className="page-head">
        <div>
          <p className="page-kicker">TradeLab / Analyse fondamentale</p>
          <h1>Analyse fondamentale</h1>
          <p className="page-lead">
            Les ratios et comptes de la société, comparés à la médiane de son secteur.
          </p>
        </div>
      </div>
      {error && <p className="banner">{error}</p>}

      <article className="panel">
        <div className="analysis-controls">
          <label className="trade-field">
            <span>Actif</span>
            <select
              value={symbol}
              onChange={(event) => setSymbol(event.target.value)}
            >
              {quotes.map((row) => (
                <option key={row.symbol} value={row.symbol}>
                  {row.symbol} — {row.name}
                </option>
              ))}
            </select>
          </label>
        </div>
      </article>

      {symbol && <FundamentalPanel symbol={symbol} />}
      {symbol && <BacktestPanel symbol={symbol} />}
    </section>
  );
}
