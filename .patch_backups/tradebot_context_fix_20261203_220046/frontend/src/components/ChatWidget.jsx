import { useCallback, useEffect, useRef, useState } from "react";
import { useLocation } from "react-router-dom";
import html2canvas from "html2canvas";
import { api } from "../services/api.js";
import "./chatbot.css";

// TradeBot is a platform-wide assistant. Every question carries the current
// route, visible page text and (when enabled) a compressed screenshot.
let compteur = 0;
const idSuivant = () => `msg-${++compteur}`;

const NOMS_PAGES = {
  "/accueil": "Tableau de bord",
  "/marches": "Marchés",
  "/trading": "Trading",
  "/portefeuille": "Portefeuille",
  "/analyse": "Analyse financière",
  "/ia": "IA & Prédictions",
  "/stress-testing": "Stress testing",
  "/actuariat": "Actuariat",
  "/formation": "Formation",
  "/salles-de-jeu": "Salles de jeu",
  "/classement": "Classement",
  "/administration": "Administration",
};

const MESSAGE_ACCUEIL = {
  id: "accueil",
  role: "bot",
  text:
    "Bonjour ! Je suis TradeBot, ton assistant pour toute la plateforme. " +
    "Je peux t'expliquer les pages, les graphiques, les chiffres et les termes " +
    "financiers, puis te guider étape par étape — même si tu débutes. " +
    "Demande-moi par exemple : « Où suis-je ? », « Que montre ce graphique ? » " +
    "ou « Comment passer un ordre ? ».",
  sources: [],
  mode: "local",
};

const MAX_SCREEN_TEXT = 6500;
const MAX_IMAGE_CHARS = 3_800_000;

function visiblePageText() {
  const target = document.querySelector(".shell-content") ||
    document.querySelector(".shell-main") || document.querySelector("main") || document.body;
  if (!target) return "";
  const clone = target.cloneNode(true);
  clone.querySelectorAll(".cb-root").forEach((element) => element.remove());

  const body = (clone.innerText || clone.textContent || "").replace(/\s+/g, " ").trim();
  const labels = Array.from(clone.querySelectorAll(
    "[aria-label], [title], button, a, select, input[placeholder]"
  )).map((el) => {
    const label = el.getAttribute("aria-label") || el.getAttribute("title") ||
      el.innerText || el.getAttribute("placeholder") || "";
    return String(label).replace(/\s+/g, " ").trim();
  }).filter(Boolean).slice(0, 100).join(" · ");

  return [body, labels ? `Éléments interactifs visibles : ${labels}` : ""]
    .filter(Boolean).join("\n").slice(0, MAX_SCREEN_TEXT);
}

// Capture only the application workspace, not the floating chatbot itself.
// The screenshot is resized/compressed before it is sent to the backend.
async function captureVisibleScreen() {
  const target = document.querySelector(".shell-main") ||
    document.querySelector(".shell-content") || document.querySelector("main") || document.body;
  if (!target) return null;

  try {
    const width = Math.max(320, Math.min(target.clientWidth || window.innerWidth, 1440));
    const height = Math.max(240, Math.min(target.clientHeight || window.innerHeight, 1000));
    const canvas = await html2canvas(target, {
      backgroundColor: getComputedStyle(document.documentElement).backgroundColor || "#ffffff",
      scale: Math.min(1, 1280 / width),
      width,
      height,
      windowWidth: width,
      windowHeight: height,
      scrollX: 0,
      scrollY: 0,
      useCORS: true,
      allowTaint: false,
      logging: false,
      ignoreElements: (element) =>
        Boolean(element.closest?.(".cb-root")) ||
        element.matches?.('input[type="password"], iframe, video'),
    });

    let dataUrl = canvas.toDataURL("image/jpeg", 0.62);
    if (dataUrl.length > MAX_IMAGE_CHARS) {
      const reduced = document.createElement("canvas");
      const factor = Math.min(0.72, 1000 / canvas.width);
      reduced.width = Math.max(320, Math.round(canvas.width * factor));
      reduced.height = Math.max(240, Math.round(canvas.height * factor));
      const ctx = reduced.getContext("2d");
      ctx.drawImage(canvas, 0, 0, reduced.width, reduced.height);
      dataUrl = reduced.toDataURL("image/jpeg", 0.48);
    }
    return dataUrl.length <= MAX_IMAGE_CHARS ? dataUrl : null;
  } catch (error) {
    // Text/route context still works if a chart, SVG or cross-origin asset
    // cannot be rendered by the browser screenshot library.
    console.warn("TradeBot: capture visuelle indisponible", error);
    return null;
  }
}

async function collectPageContext(includeScreenshot) {
  const context = visiblePageText();
  const image = includeScreenshot ? await captureVisibleScreen() : null;
  return { context, image };
}

function BullesChargement() {
  return (
    <div className="cb-msg cb-bot" aria-label="TradeBot réfléchit">
      <span className="cb-dot" />
      <span className="cb-dot" />
      <span className="cb-dot" />
    </div>
  );
}

export default function ChatWidget() {
  const [ouvert, setOuvert] = useState(false);
  const [messages, setMessages] = useState([MESSAGE_ACCUEIL]);
  const [saisie, setSaisie] = useState("");
  const [enCours, setEnCours] = useState(false);
  const [suggestions, setSuggestions] = useState([]);
  const [llmActif, setLlmActif] = useState(false);
  const [visionActive, setVisionActive] = useState(true);
  const chargeSuggestions = useRef(false);
  const finRef = useRef(null);
  const location = useLocation();

  const pageConnue = Object.entries(NOMS_PAGES).find(
    ([route]) => location.pathname === route || location.pathname.startsWith(route + "/"),
  );
  const nomPage = pageConnue?.[1] || "Espace de la plateforme";

  useEffect(() => {
    if (!ouvert || chargeSuggestions.current) return;
    chargeSuggestions.current = true;
    api("/api/chatbot/suggestions")
      .then((data) => setSuggestions(data?.suggestions || []))
      .catch(() => setSuggestions([]));
    api("/api/chatbot/status")
      .then((status) => setLlmActif(!!status?.llm_configure))
      .catch(() => setLlmActif(false));
  }, [ouvert]);

  useEffect(() => {
    finRef.current?.scrollIntoView({ block: "end", behavior: "smooth" });
  }, [messages, enCours, ouvert]);

  useEffect(() => {
    if (!ouvert) return undefined;
    const onKey = (event) => event.key === "Escape" && setOuvert(false);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [ouvert]);

  const envoyer = useCallback(async (texte) => {
    const propre = texte.trim();
    if (!propre || enCours) return;
    setSaisie("");

    const historique = messages
      .filter((message) => message.id !== "accueil")
      .slice(-8)
      .map((message) => ({
        role: message.role === "user" ? "user" : "bot",
        text: message.text.slice(0, 500),
      }));

    setMessages((current) => [...current, {
      id: idSuivant(), role: "user", text: propre,
    }]);
    setEnCours(true);

    const controle = new AbortController();
    const minuteur = setTimeout(() => controle.abort(), 90000);
    try {
      const screen = await collectPageContext(visionActive);
      const data = await api("/api/chatbot/message", {
        method: "POST",
        signal: controle.signal,
        body: JSON.stringify({
          message: propre,
          history: historique,
          page: location.pathname,
          context: screen.context,
          image_data_url: screen.image,
        }),
      });
      setMessages((current) => [...current, {
        id: idSuivant(),
        role: "bot",
        text: data?.answer || "Je n'ai pas reçu de réponse exploitable.",
        sources: data?.sources || [],
        mode: data?.mode || "local",
      }]);
      if (data?.suggestions?.length) setSuggestions(data.suggestions);
    } catch (error) {
      const detail = error?.message || "";
      setMessages((current) => [...current, {
        id: idSuivant(),
        role: "bot",
        text: detail === "Backend injoignable"
          ? "Je n'arrive pas à joindre le backend. Vérifie que Docker est lancé."
          : detail === "Le backend met trop de temps à répondre"
            ? "L'analyse prend trop de temps. Réessaie dans un instant."
            : detail && detail !== "Requête refusée"
              ? `La requête a échoué (${detail}). Vérifie « docker compose logs backend » si le problème persiste.`
              : "Une erreur est survenue. Reformule ta question ou réessaie.",
        sources: [],
        mode: "erreur",
      }]);
    } finally {
      clearTimeout(minuteur);
      setEnCours(false);
    }
  }, [enCours, messages, location.pathname, visionActive]);

  const onSubmit = (event) => {
    event.preventDefault();
    envoyer(saisie);
  };

  return (
    <div className="cb-root">
      {ouvert && (
        <section className="cb-panel" aria-label="Assistant TradeBot">
          <header className="cb-header">
            <span className="cb-logo" aria-hidden="true">🤖</span>
            <div className="cb-titre">
              <strong>TradeBot</strong>
              <small>Contexte : {nomPage}</small>
            </div>
            <button
              type="button"
              className={`cb-vision-toggle ${visionActive ? "active" : ""}`}
              onClick={() => setVisionActive((active) => !active)}
              title={visionActive ? "Désactiver l'analyse visuelle de la page" : "Activer l'analyse visuelle de la page"}
              aria-pressed={visionActive}
            >
              <span aria-hidden="true">{visionActive ? "◉" : "◎"}</span>
              <span>Écran {visionActive ? "ON" : "OFF"}</span>
            </button>
            <button
              type="button"
              className="cb-fermer"
              onClick={() => setOuvert(false)}
              aria-label="Fermer l'assistant"
            >×</button>
          </header>

          <div className="cb-context-hint">
            {visionActive
              ? "À chaque question, une capture de cette page est envoyée au fournisseur IA configuré pour lire les graphiques. Tu peux désactiver cette option."
              : "Je prends en compte la page et son texte. Aucune capture visuelle n'est envoyée."}
          </div>

          {!llmActif && (
            <div className="cb-mode-warning">
              Mode local : configure CHATBOT_LLM_API_KEY dans le backend pour activer les réponses conversationnelles et l'analyse d'images.
            </div>
          )}

          <div className="cb-messages">
            {messages.map((message) => (
              <div key={message.id} className={`cb-msg ${message.role === "user" ? "cb-user" : "cb-bot"}`}>
                <span className="cb-texte">{message.text}</span>
                {message.sources?.length > 0 && (
                  <span className="cb-sources">
                    {message.mode === "agent" || message.mode === "llm" ? "Analyse IA · " : ""}
                    {[...new Set(message.sources)].join(" · ")}
                  </span>
                )}
              </div>
            ))}
            {enCours && <BullesChargement />}
            <div ref={finRef} />
          </div>

          {suggestions.length > 0 && (
            <div className="cb-suggestions">
              {suggestions.slice(0, 4).map((suggestion) => (
                <button key={suggestion} type="button" onClick={() => envoyer(suggestion)}>
                  {suggestion}
                </button>
              ))}
            </div>
          )}

          <form className="cb-saisie" onSubmit={onSubmit}>
            <input
              value={saisie}
              onChange={(event) => setSaisie(event.target.value)}
              placeholder="Pose ta question sur cette page…"
              maxLength={2000}
              aria-label="Message à TradeBot"
            />
            <button type="submit" disabled={enCours || !saisie.trim()} aria-label="Envoyer">➤</button>
          </form>
        </section>
      )}

      <button
        type="button"
        className="cb-bulle"
        onClick={() => setOuvert((value) => !value)}
        aria-label={ouvert ? "Fermer TradeBot" : "Ouvrir TradeBot, l'assistant"}
        aria-expanded={ouvert}
      >{ouvert ? "×" : "🤖"}</button>
    </div>
  );
}
