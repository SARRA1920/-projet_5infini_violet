import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { createChart } from "lightweight-charts";
import { api, getToken } from "../services/api.js";
import "./arcade.css";

const MARKET_LABELS = {
  stock: "Actions",
  bond: "Obligations",
  commodity: "Matières premières",
  forex: "Devises",
};

const money = (n) => Number(n).toLocaleString("fr-FR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const pct = (n) => `${n > 0 ? "+" : ""}${Number(n).toFixed(2).replace(".", ",")} %`;
const cls = (n) => (n > 0 ? "up" : n < 0 ? "down" : "");

const BAR_COLORS = {
  reel: { up: "#26a69a", down: "#ef5350" },
  choc: { up: "#f5c242", down: "#f5c242" },
  ia: { up: "rgba(38,166,154,0.45)", down: "rgba(239,83,80,0.45)" },
};

function colorFor(bar) {
  const set = BAR_COLORS[bar.kind] || BAR_COLORS.reel;
  return bar.close >= bar.open ? set.up : set.down;
}

function sma(history, period) {
  const closes = history.map((h) => h.close);
  const out = [];
  for (let i = period - 1; i < closes.length; i++) {
    const slice = closes.slice(i - period + 1, i + 1);
    const avg = slice.reduce((a, b) => a + b, 0) / period;
    out.push({ time: history[i].time, value: avg });
  }
  return out;
}

function CandleChart({ history }) {
  const ref = useRef(null);
  const chartRef = useRef(null);
  const candleRef = useRef(null);
  const volumeRef = useRef(null);
  const maRef = useRef({});
  const [hover, setHover] = useState(null);

  useEffect(() => {
    const chart = createChart(ref.current, {
      autoSize: true,
      height: 420,
      layout: {
        background: { type: "solid", color: "transparent" },
        textColor: "#7c8494",
        fontFamily: '"IBM Plex Mono", ui-monospace, monospace',
        fontSize: 11,
      },
      grid: { vertLines: { color: "rgba(255,255,255,0.04)" }, horzLines: { color: "rgba(255,255,255,0.04)" } },
      rightPriceScale: { borderColor: "rgba(255,255,255,0.08)", scaleMargins: { top: 0.08, bottom: 0.26 } },
      timeScale: { borderColor: "rgba(255,255,255,0.08)", visible: false },
      crosshair: {
        vertLine: { color: "rgba(255,255,255,0.25)", width: 1, style: 3, labelBackgroundColor: "#1b2230" },
        horzLine: { color: "rgba(255,255,255,0.25)", width: 1, style: 3, labelBackgroundColor: "#1b2230" },
      },
    });
    const candle = chart.addCandlestickSeries({
      upColor: "#26a69a",
      downColor: "#ef5350",
      borderUpColor: "#26a69a",
      borderDownColor: "#ef5350",
      wickUpColor: "#26a69a",
      wickDownColor: "#ef5350",
    });
    const volume = chart.addHistogramSeries({
      priceFormat: { type: "volume" },
      priceScaleId: "vol",
      lastValueVisible: false,
      priceLineVisible: false,
    });
    volume.priceScale().applyOptions({ scaleMargins: { top: 0.84, bottom: 0 } });
    const ma5 = chart.addLineSeries({ color: "#e8eaed", lineWidth: 1, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false });
    const ma10 = chart.addLineSeries({ color: "#f5c242", lineWidth: 1, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false });
    const ma20 = chart.addLineSeries({ color: "#c084fc", lineWidth: 1, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false });

    candleRef.current = candle;
    volumeRef.current = volume;
    maRef.current = { ma5, ma10, ma20 };
    chartRef.current = chart;

    chart.subscribeCrosshairMove((param) => {
      if (!param.time || !param.seriesData.size) {
        setHover(null);
        return;
      }
      const bar = param.seriesData.get(candle);
      if (bar) setHover(bar);
    });

    return () => chart.remove();
  }, []);

  useEffect(() => {
    candleRef.current.setData(
      history.map((h) => ({
        time: h.time,
        open: h.open,
        high: h.high,
        low: h.low,
        close: h.close,
        color: colorFor(h),
        borderColor: colorFor(h),
        wickColor: colorFor(h),
      }))
    );
    volumeRef.current.setData(
      history.map((h) => ({
        time: h.time,
        value: h.volume || 0,
        color: h.close >= h.open ? "rgba(38,166,154,0.5)" : "rgba(239,83,80,0.5)",
      }))
    );
    maRef.current.ma5.setData(sma(history, 5));
    maRef.current.ma10.setData(sma(history, 10));
    maRef.current.ma20.setData(sma(history, 20));
    chartRef.current.timeScale().fitContent();
  }, [history]);

  const last = history[history.length - 1];
  const shown = hover || last;

  return (
    <div className="ag-chart-wrap">
      {shown && (
        <div className="ag-chart-legend">
          <span>O {money(shown.open)}</span>
          <span>H {money(shown.high)}</span>
          <span>L {money(shown.low)}</span>
          <strong className={shown.close >= shown.open ? "up" : "down"}>C {money(shown.close)}</strong>
        </div>
      )}
      <div ref={ref} className="ag-chart" />
      <div className="ag-ai-legend">
        <span><i className="ag-dot" style={{ background: BAR_COLORS.reel.up }} /> Vraies données</span>
        <span><i className="ag-dot" style={{ background: BAR_COLORS.choc.up }} /> Jour du choc</span>
        <span><i className="ag-dot" style={{ background: BAR_COLORS.ia.up }} /> Suite générée par l'IA</span>
      </div>
    </div>
  );
}

// Petit compte à rebours jusqu'au prochain jour (purement visuel, resynchronisé à
// chaque message WebSocket / rechargement d'état — l'avancée réelle vient du serveur).
function useCountdown(nextTickAt) {
  const [secondsLeft, setSecondsLeft] = useState(null);
  useEffect(() => {
    if (!nextTickAt) {
      setSecondsLeft(null);
      return;
    }
    const target = new Date(nextTickAt).getTime();
    const update = () => setSecondsLeft(Math.max(0, Math.round((target - Date.now()) / 1000)));
    update();
    const id = setInterval(update, 1000);
    return () => clearInterval(id);
  }, [nextTickAt]);
  return secondsLeft;
}

export default function MultiplayerRoomPage() {
  const { roomId } = useParams();
  const navigate = useNavigate();
  const [s, setS] = useState(null);
  const [selected, setSelected] = useState(null);
  const [error, setError] = useState("");
  const [side, setSide] = useState("buy");
  const [qty, setQty] = useState("");
  const [stopInput, setStopInput] = useState("");
  const [takeInput, setTakeInput] = useState("");
  const [busy, setBusy] = useState(false);
  const wsRef = useRef(null);

  const apply = useCallback((state) => setS(state), []);

  const refresh = useCallback(() => {
    api(`/salles-de-jeu/multijoueur/rooms/${roomId}`).then(apply).catch((err) => setError(err.message));
  }, [roomId, apply]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  // Connexion WebSocket : notifications "le jour a avancé" / "quelqu'un a tradé".
  // On ne duplique pas tout l'état côté socket : on relit juste l'état REST à chaque
  // notification, ce qui reste très léger (une salle = quelques dizaines de jours max).
  useEffect(() => {
    const token = getToken();
    if (!token) return;
    const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    const url = `${protocol}//${window.location.host}/salles-de-jeu/multijoueur/rooms/${roomId}/ws?token=${encodeURIComponent(token)}`;
    const ws = new WebSocket(url);
    wsRef.current = ws;
    ws.onmessage = () => refresh();
    ws.onerror = () => {};
    return () => ws.close();
  }, [roomId, refresh]);

  const secondsLeft = useCountdown(s?.next_tick_at);

  if (error && !s) return <p className="status error">{error}</p>;
  if (!s) return <p className="status">Chargement…</p>;

  const asset = s.assets.find((a) => a.symbol === selected) || s.assets.find((a) => a.symbol === s.symbol) || s.assets[0];
  const shockedAsset = s.assets.find((a) => a.symbol === s.symbol) || s.assets[0];
  const thresholds = s.risk_thresholds?.[asset.symbol];

  async function trade() {
    const quantity = Number(qty.replace(",", "."));
    if (!(quantity > 0)) return;
    setBusy(true);
    setError("");
    try {
      const next = await api(`/salles-de-jeu/multijoueur/rooms/${roomId}/trade`, {
        method: "POST",
        body: JSON.stringify({ symbol: asset.symbol, side, quantity }),
      });
      apply(next);
      setQty("");
    } catch (err) {
      setError(err.message);
      refresh();
    } finally {
      setBusy(false);
    }
  }

  async function setRisk(e) {
    e.preventDefault();
    const stop = stopInput ? Number(stopInput.replace(",", ".")) : null;
    const take = takeInput ? Number(takeInput.replace(",", ".")) : null;
    if (!stop && !take) return;
    setBusy(true);
    setError("");
    try {
      const next = await api(`/salles-de-jeu/multijoueur/rooms/${roomId}/risk`, {
        method: "POST",
        body: JSON.stringify({ symbol: asset.symbol, stop_loss_price: stop, take_profit_price: take }),
      });
      apply(next);
      setStopInput("");
      setTakeInput("");
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function clearRisk() {
    setBusy(true);
    setError("");
    try {
      const next = await api(`/salles-de-jeu/multijoueur/rooms/${roomId}/risk`, {
        method: "POST",
        body: JSON.stringify({ symbol: asset.symbol, stop_loss_price: null, take_profit_price: null }),
      });
      apply(next);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }


  const quantity = Number(qty.replace(",", "."));
  const valid = quantity > 0 && asset.price;
  const cost = valid ? quantity * asset.price : 0;
  const ret = (s.equity / s.initial_cash - 1) * 100;
  const active = s.status === "active";

  function fill(fraction) {
    if (!asset.price) return;
    const max = side === "buy" ? s.cash / asset.price : asset.quantity;
    setQty(String(Math.floor(max * fraction * 10000) / 10000));
  }

  function copyCode() {
    navigator.clipboard?.writeText(s.code).catch(() => {});
  }

  return (
    <section className="page ag ag-play">
      <header className="ag-bar">
        <div>
          <p className="ag-day">
            Salle en temps réel · {MARKET_LABELS[s.market] || s.market} · choc + suite calculée par l'IA
          </p>
          <h1>
            {shockedAsset.symbol} <small>{shockedAsset.name}</small>
          </h1>
          <p className="ag-day">
            {s.shock_revealed
              ? `Choc de −${String(Math.round(s.shock_pct * 1000) / 10).replace(".", ",")} % révélé sur ${shockedAsset.symbol} · jour ${s.day} / ${s.total_steps}`
              : `jour ${s.day} / ${s.total_steps} · un choc imprévisible peut survenir sur ${shockedAsset.symbol} à tout moment`}
            {active && secondsLeft !== null && ` · prochain jour dans ${secondsLeft}s`}
          </p>
        </div>
        <div className="ag-bar-right">
          <div className="ag-kpis">
            <div>
              <span>Code de la salle</span>
              <strong className="ag-room-code" onClick={copyCode} title="Copier">
                {s.code}
              </strong>
            </div>
            <div>
              <span>Valeur</span>
              <strong>{money(s.equity)} $</strong>
            </div>
            <div>
              <span>Rendement</span>
              <strong className={cls(ret)}>{pct(ret)}</strong>
            </div>
          </div>
        </div>
      </header>

      {s.day === 1 && active && (
        <div className="ag-brief">
          <strong>Contexte.</strong> Tout le monde ici joue sur le même marché ({MARKET_LABELS[s.market] || s.market})
          et la même trajectoire : même actif-choc, même jour, et — le moment venu — le
          même choc. Les autres actifs du marché sont aussi tradables, sur leurs vraies
          données. Le jour avance tout seul, vous n'avez pas besoin de cliquer pour
          passer au jour suivant.
        </div>
      )}
      {active && shockedAsset.history[shockedAsset.history.length - 1]?.kind === "choc" && (
        <div className="ag-brief ag-brief-shock">
          <strong>Choc !</strong> Le cours de {shockedAsset.symbol} vient de chuter
          brutalement pour tout le monde. La suite est désormais calculée par l'IA.
        </div>
      )}
      {error && <p className="status error">{error}</p>}

      <div className="ag-layout">
        <div className="ag-left">
          <div className="ag-watchlist">
            <h2>Actifs du marché</h2>
            <ul className="ag-assets">
              {s.assets.map((a) => (
                <li key={a.symbol} className={a.symbol === asset.symbol ? "active" : ""} onClick={() => setSelected(a.symbol)}>
                  <span>
                    <strong>{a.name}</strong>
                    <small>
                      {a.symbol}
                      {a.symbol === s.symbol && " · actif-choc"}
                    </small>
                  </span>
                  <span className="ag-assets-price">
                    {money(a.price)}
                    <em className={cls(a.change_pct)}>{pct(a.change_pct)}</em>
                  </span>
                </li>
              ))}
            </ul>
          </div>
        </div>

        <div className="ag-center">
          <div className="ag-asset-head">
            <h2>
              {asset.name} <small>{asset.symbol}</small>
            </h2>
            <strong>{money(asset.price)}</strong>
          </div>
          <CandleChart history={asset.history} />
        </div>

        <div className="ag-right">
          <div className="ag-ticket">
            <div className="ag-side-tabs">
              <button className={`buy${side === "buy" ? " active" : ""}`} onClick={() => setSide("buy")}>
                Acheter
              </button>
              <button className={`sell${side === "sell" ? " active" : ""}`} onClick={() => setSide("sell")}>
                Vendre
              </button>
            </div>
            <div className="ag-ticket-body">
              <p className="ag-muted">Sur {asset.symbol} — {asset.name}</p>
              <div className="ag-ticket-top">
                <label className="trade-field">
                  Quantité
                  <input value={qty} onChange={(e) => setQty(e.target.value)} inputMode="decimal" placeholder="0" disabled={!active} />
                </label>
                <div className="ag-quick">
                  {[0.25, 0.5, 1].map((f) => (
                    <button key={f} disabled={!active} onClick={() => fill(f)}>
                      {f * 100} %
                    </button>
                  ))}
                </div>
              </div>
              <p className="ag-cost">Montant : {valid ? `${money(cost)} $` : "—"}</p>
              <div className="ag-trade">
                <button className={side} disabled={!active || !valid || busy} onClick={trade}>
                  {side === "buy" ? "Acheter" : "Vendre"}
                </button>
              </div>
              <p className="ag-muted">Le jour avance automatiquement, sans frais.</p>
            </div>
          </div>

          <div className="ag-portfolio">
            <h3>Mon portefeuille</h3>
            {s.portfolio.length === 0 && <p className="ag-muted">Aucune position pour l'instant.</p>}
            {s.portfolio.map((p) => (
              <div className="ag-portfolio-row" key={p.symbol}>
                <span>{p.symbol}</span>
                <strong>{p.quantity} ({money(p.value)} $)</strong>
              </div>
            ))}
            <div className="ag-portfolio-row">
              <span>Liquidités</span>
              <strong>{money(s.cash)} $</strong>
            </div>
            <div className="ag-portfolio-row">
              <span>Valeur totale</span>
              <strong>{money(s.equity)} $</strong>
            </div>

            {asset.quantity > 0 && (
              <div className="ag-risk">
                <p className="ag-muted">Stop-loss / take-profit sur {asset.symbol}</p>
                {thresholds ? (
                  <div className="ag-risk-active">
                    <span>
                      {thresholds.stop_loss && `Stop-loss ${money(thresholds.stop_loss)} $`}
                      {thresholds.stop_loss && thresholds.take_profit && " · "}
                      {thresholds.take_profit && `Take-profit ${money(thresholds.take_profit)} $`}
                    </span>
                    {active && (
                      <button type="button" disabled={busy} onClick={clearRisk}>
                        Annuler
                      </button>
                    )}
                  </div>
                ) : (
                  active && (
                    <form onSubmit={setRisk} className="ag-risk-row">
                      <input
                        value={stopInput}
                        onChange={(e) => setStopInput(e.target.value)}
                        placeholder="Stop-loss ($)"
                        inputMode="decimal"
                      />
                      <input
                        value={takeInput}
                        onChange={(e) => setTakeInput(e.target.value)}
                        placeholder="Take-profit ($)"
                        inputMode="decimal"
                      />
                      <button className="ag-btn" type="submit" disabled={busy || (!stopInput && !takeInput)}>
                        Fixer
                      </button>
                    </form>
                  )
                )}
              </div>
            )}
          </div>

          <div className="ag-leaderboard">
            <h3>Classement en direct</h3>
            <ol>
              {s.leaderboard.map((p) => (
                <li key={p.user_id} className={p.is_me ? "me" : ""}>
                  <span>{p.name}{p.is_me ? " (toi)" : ""}</span>
                  <strong>{money(p.equity)} $</strong>
                </li>
              ))}
            </ol>
          </div>

          <div className="ag-feed">
            <h3>Fil d'activité</h3>
            {s.trade_feed.length === 0 && <p className="ag-muted">Aucun trade pour l'instant.</p>}
            <ul>
              {s.trade_feed.map((t, i) => (
                <li key={i}>
                  <strong>{t.user_name}</strong> {t.side === "buy" ? "a acheté" : "a vendu"} {t.quantity} {t.symbol} à {money(t.price)} $
                  <span className="ag-muted"> · jour {t.day}</span>
                  {t.note && <span className="ag-tag-auto"> ({t.note === "stop-loss" ? "stop-loss auto" : "take-profit auto"})</span>}
                </li>
              ))}
            </ul>
          </div>
        </div>
      </div>

      {!active && (
        <div className="ag-overlay">
          <div className="ag-result">
            <span className="ag-pill">Partie terminée</span>
            <h2>{shockedAsset.symbol} · salle temps réel</h2>
            <div className="ag-score">
              <strong className={cls(s.result.score)}>{s.result.score}</strong>
              <span>points</span>
            </div>
            <ul className="ag-result-list">
              <li>
                <span>Rendement</span>
                <strong className={cls(s.result.return_pct)}>{pct(s.result.return_pct)}</strong>
              </li>
              <li>
                <span>Perte maximale</span>
                <strong className="down">−{String(s.result.max_drawdown_pct).replace(".", ",")} %</strong>
              </li>
            </ul>
            <p className="ag-muted">Score = rendement − (perte maximale ÷ 2)</p>
            <div className="ag-actions">
              <button className="ag-btn" onClick={() => navigate("/salles-de-jeu")}>
                Retour aux salles de jeu
              </button>
            </div>
          </div>
        </div>
      )}
    </section>
  );
}
