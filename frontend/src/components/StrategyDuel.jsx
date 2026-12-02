import { useEffect, useRef, useState } from "react";
import { createChart } from "lightweight-charts";
import { api } from "../services/api.js";
import { formatDecimal, formatSigned, signClass } from "../services/format.js";

const GRID = "rgba(255, 255, 255, 0.06)";
const SIDE_COLORS = ["#3dd68c", "#38bdf8"];

const STRATEGIES = [
  { key: "hold", label: "Acheter et garder" },
  { key: "sma_cross", label: "Croisement SMA 20 / 50" },
  { key: "rsi", label: "RSI : achat < 30, vente > 70" },
  { key: "macd", label: "MACD (12, 26, 9)" },
];

const pct = (value) => `${formatSigned(value.toFixed(2))} %`;

function DuelChart({ results }) {
  const ref = useRef(null);
  useEffect(() => {
    const chart = createChart(ref.current, {
      autoSize: true,
      height: 300,
      layout: {
        background: { type: "solid", color: "transparent" },
        textColor: "#8a96ad",
      },
      grid: { vertLines: { color: GRID }, horzLines: { color: GRID } },
      rightPriceScale: { borderColor: GRID },
      timeScale: { borderColor: GRID },
    });
    results.forEach((res, side) => {
      chart
        .addLineSeries({
          color: SIDE_COLORS[side],
          lineWidth: 3,
          priceLineVisible: false,
          lastValueVisible: false,
        })
        .setData(res.dates.map((time, i) => ({ time, value: res.curve[i] })));
    });
    chart.timeScale().fitContent();
    return () => chart.remove();
  }, [results]);
  return <div ref={ref} />;
}

/** Une ligne du tableau : la meilleure des deux valeurs est mise en gras. */
function Row({ label, values, format, higherIsBetter = true }) {
  const usable = values.filter((v) => v !== null);
  const best =
    usable.length === 2 && usable[0] !== usable[1]
      ? (higherIsBetter ? Math.max : Math.min)(...usable)
      : null;
  return (
    <tr>
      <td>{label}</td>
      {values.map((v, i) => (
        <td
          key={i}
          style={v !== null && v === best ? { fontWeight: 700 } : undefined}
        >
          {v === null ? "—" : format(v)}
        </td>
      ))}
    </tr>
  );
}

export default function StrategyDuel({ symbol }) {
  const [left, setLeft] = useState("sma_cross");
  const [right, setRight] = useState("macd");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [results, setResults] = useState(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  function run(event) {
    event?.preventDefault();
    if (!symbol) return;
    setError("");
    setLoading(true);
    const call = (strategy, start) =>
      api("/api/backtest/run", {
        method: "POST",
        body: JSON.stringify({
          symbol,
          strategy,
          start_date: start || null,
          end_date: endDate || null,
        }),
      });
    Promise.all([call(left, startDate), call(right, startDate)])
      .then(([a, b]) => {
        // Les indicateurs n'ont pas tous besoin du même historique : si les deux courbes
        // ne démarrent pas le même jour, on relance les deux depuis le départ le plus tardif.
        const commonStart = a.dates[0] > b.dates[0] ? a.dates[0] : b.dates[0];
        if (a.dates[0] === b.dates[0]) return [a, b];
        return Promise.all([call(left, commonStart), call(right, commonStart)]);
      })
      .then(setResults)
      .catch((err) => {
        setResults(null);
        setError(err.message);
      })
      .finally(() => setLoading(false));
  }

  // Premier calcul à l'ouverture et à chaque changement d'actif.
  useEffect(() => {
    run();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [symbol]);

  return (
    <article className="panel">
      <div className="panel-head">
        <div>
          <h2>Duel de stratégies</h2>
          <p>
            Deux stratégies au choix, rejouées sur la même période avec 10 000
            de capital, au cours de clôture et sans frais. Laissez les dates
            vides pour utiliser tout l'historique.
          </p>
        </div>
      </div>

      <form className="backtest-form" onSubmit={run}>
        <label className="trade-field">
          <span>Stratégie A</span>
          <select value={left} onChange={(e) => setLeft(e.target.value)}>
            {STRATEGIES.map((s) => (
              <option key={s.key} value={s.key}>
                {s.label}
              </option>
            ))}
          </select>
        </label>
        <label className="trade-field">
          <span>Stratégie B</span>
          <select value={right} onChange={(e) => setRight(e.target.value)}>
            {STRATEGIES.map((s) => (
              <option key={s.key} value={s.key}>
                {s.label}
              </option>
            ))}
          </select>
        </label>
        <label className="trade-field">
          <span>Du</span>
          <input
            type="date"
            value={startDate}
            onChange={(e) => setStartDate(e.target.value)}
          />
        </label>
        <label className="trade-field">
          <span>Au</span>
          <input
            type="date"
            value={endDate}
            onChange={(e) => setEndDate(e.target.value)}
          />
        </label>
        <button className="primary-btn" type="submit" disabled={loading}>
          {loading ? "Calcul…" : "Lancer le duel"}
        </button>
      </form>

      {error && <p className="trade-error">{error}</p>}

      {results && (
        <>
          <ul className="legend">
            {results.map((res, side) => (
              <li key={side}>
                <i style={{ background: SIDE_COLORS[side] }} />
                {side === 0 ? "A" : "B"} : {res.label}
              </li>
            ))}
          </ul>
          <DuelChart results={results} />

          <div className="table-scroll">
            <table className="data-table backtest-table">
              <thead>
                <tr>
                  <th>Indicateur</th>
                  {results.map((res, side) => (
                    <th key={side}>
                      <i
                        className="dot"
                        style={{ background: SIDE_COLORS[side] }}
                      />
                      {res.label}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                <Row
                  label="Capital final"
                  values={results.map((r) => r.final_capital)}
                  format={(v) => formatDecimal(v.toFixed(2))}
                />
                <Row
                  label="Rendement"
                  values={results.map((r) => r.return_pct)}
                  format={pct}
                />
                <Row
                  label="Perte maximale (drawdown)"
                  values={results.map((r) => r.max_drawdown_pct)}
                  format={(v) => `-${formatDecimal(v.toFixed(2))} %`}
                  higherIsBetter={false}
                />
                <Row
                  label="Trades gagnants (win rate)"
                  values={results.map((r) => r.win_rate_pct)}
                  format={(v) => `${formatDecimal(v.toFixed(1), 1)} %`}
                />
                <Row
                  label="Nombre de trades"
                  values={results.map((r) => r.trades)}
                  format={(v) => String(v)}
                />
                <Row
                  label="Temps investi"
                  values={results.map((r) => r.time_in_market_pct)}
                  format={(v) => `${formatDecimal(v.toFixed(1), 1)} %`}
                />
              </tbody>
            </table>
          </div>
          <p className="backtest-note">
            Période : du <b>{results[0].dates[0]}</b> au{" "}
            <b>{results[0].dates[results[0].dates.length - 1]}</b>. Rendement A
            :{" "}
            <span className={signClass(results[0].return_pct)}>
              {pct(results[0].return_pct)}
            </span>
            , B :{" "}
            <span className={signClass(results[1].return_pct)}>
              {pct(results[1].return_pct)}
            </span>
            . Les deux stratégies partent le même jour, une fois leurs
            indicateurs calculables. Un résultat passé ne garantit rien pour
            l'avenir.
          </p>
        </>
      )}
    </article>
  );
}
