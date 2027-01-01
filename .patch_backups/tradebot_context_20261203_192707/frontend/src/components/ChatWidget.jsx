import { useCallback, useEffect, useRef, useState } from "react";
import { useLocation } from "react-router-dom";
import { api } from "../services/api.js";
import "./chatbot.css";

// Assistant plateforme (TradeBot) : bulle flottante + panneau de discussion.
// Le backend expose /api/chatbot (POST message, GET suggestions) avec le
// même JWT que le reste de l'application. Le widget envoie aussi la ROUTE
// courante : le backend sait sur quelle interface se trouve l'utilisateur
// et peut expliquer « ce graphique », « cette page », guider un débutant.

let compteur = 0;
const idSuivant = () => `msg-${++compteur}`;

// Noms lisibles pour le badge « Contexte » (l'affichage uniquement — le
// registre complet, côté backend, reste la source de vérité).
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
    "Bonjour ! Je suis TradeBot, l'agent intelligent de la plateforme. Je " +
    "vois la page où tu es, je consulte tes données en direct et j'enchaîne " +
    "les analyses : essaie « mon portefeuille tiendrait-il le choc d'une " +
    "crise ? » ou pose ta question depuis n'importe quel écran. Que veux-tu " +
    "savoir ?",
  sources: [],
  mode: "local",
};

// Capture du TEXTE visible de la page principale : le bot ne reçoit pas
// seulement le nom de la route, il « lit » l'interface réelle (titres,
// tableaux, chiffres affichés). Extrait compact, tronqué — le payload reste
// minuscule et le serveur re-tronque de toute façon.
function captureEcran() {
  const cible = document.querySelector("main") || document.body;
  if (!cible) return "";
  return (cible.innerText || "")
    .replace(/\s+/g, " ")
    .trim()
    .slice(0, 1500);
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
  const [llmActif, setLlmActif] = useState(true);
  const chargeSuggestions = useRef(false);
  const finRef = useRef(null);
  const location = useLocation();
  // Route préfixée reconnue (ex. /analyse/BNK → « Analyse financière »).
  const pageConnue = Object.entries(NOMS_PAGES).find(
    ([route]) => location.pathname === route || location.pathname.startsWith(route + "/"),
  );

  // Questions d'exemple + statut IA : récupérés à la première ouverture.
  // Si aucun LLM n'est configuré côté backend, on le dit à l'utilisateur :
  // sans clé, le bot reste en mode local à règles (réponses reconnues).
  useEffect(() => {
    if (!ouvert || chargeSuggestions.current) return;
    chargeSuggestions.current = true;
    api("/api/chatbot/suggestions")
      .then((data) => setSuggestions(data?.suggestions || []))
      .catch(() => setSuggestions([]));
    api("/api/chatbot/status")
      .then((s) => setLlmActif(!!s?.llm_configure))
      .catch(() => {});
  }, [ouvert]);

  // Défilement automatique vers le dernier message.
  useEffect(() => {
    if (finRef.current) finRef.current.scrollIntoView({ block: "end" });
  }, [messages, enCours, ouvert]);

  // Échap ferme le panneau.
  useEffect(() => {
    if (!ouvert) return;
    const onKey = (e) => e.key === "Escape" && setOuvert(false);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [ouvert]);

  const envoyer = useCallback(
    async (texte) => {
      const propre = texte.trim();
      if (!propre || enCours) return;
      setSaisie("");
      // Mémoire multi-tours : on renvoie les derniers échanges (hors
      // message d'accueil) pour les relances (« et maintenant ? »).
      // Chaque tour est tronqué : le payload reste minuscule même après une
      // longue soutenance — et le serveur tronque aussi (jamais de 422).
      const historique = messages
        .filter((m) => m.id !== "accueil")
        .slice(-6)
        .map((m) => ({
          role: m.role === "user" ? "user" : "bot",
          text: m.text.slice(0, 300),
        }));
      setMessages((m) => [...m, { id: idSuivant(), role: "user", text: propre }]);
      setEnCours(true);
      // Garde-fou réseau : au-delà de 90 s (mode agent : le LLM peut
      // enchaîner plusieurs outils avant de conclure), on abandonne avec un
      // message explicite plutôt que de laisser le spinner tourner.
      const controle = new AbortController();
      const minuteur = setTimeout(() => controle.abort(), 90000);
      try {
        const data = await api("/api/chatbot/message", {
          method: "POST",
          body: JSON.stringify({
            message: propre,
            history: historique,
            page: location.pathname,
            context: captureEcran(),
          }),
          signal: controle.signal,
        });
        setMessages((m) => [
          ...m,
          {
            id: idSuivant(),
            role: "bot",
            text: data?.answer || "Réponse vide du serveur.",
            sources: data?.sources || [],
            mode: data?.mode || "local",
          },
        ]);
        if (data?.suggestions?.length) setSuggestions(data.suggestions);
      } catch (e) {
        const detail = e?.message || "";
        setMessages((m) => [
          ...m,
          {
            id: idSuivant(),
            role: "bot",
            text:
              detail === "Backend injoignable"
                ? "Je n'arrive pas à joindre le backend : vérifie qu'il est lancé."
                : detail === "Le backend met trop de temps à répondre"
                  ? "Le backend met trop de temps à répondre (calcul IA lourd ?). Réessaie dans un instant."
                  : detail && detail !== "Requête refusée"
                    ? `La requête a échoué (${detail}). Réessaie ; si ça persiste, la cause exacte est dans « docker compose logs backend ».`
                    : "Oups, une erreur est survenue. Reformule ta question.",
            sources: [],
            mode: "erreur",
          },
        ]);
      } finally {
        clearTimeout(minuteur);
        setEnCours(false);
      }
    },
    [enCours, messages, location.pathname],
  );

  const onSubmit = (e) => {
    e.preventDefault();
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
              <small>
                {pageConnue
                  ? `Contexte : ${pageConnue[1]}`
                  : "Assistant de la plateforme"}
              </small>
            </div>
            <button
              type="button"
              className="cb-fermer"
              onClick={() => setOuvert(false)}
              aria-label="Fermer l'assistant"
            >
              ×
            </button>
          </header>

          <div className="cb-messages">
            {messages.map((m) => (
              <div key={m.id} className={`cb-msg ${m.role === "user" ? "cb-user" : "cb-bot"}`}>
                <span className="cb-texte">{m.text}</span>
                {m.id === "accueil" && !llmActif && (
                  <span className="cb-sources">
                    Mode local actif : pour des réponses IA sur n'importe quelle
                    question (même vague), ajoute CHATBOT_LLM_API_KEY à la
                    configuration du backend.
                  </span>
                )}
                {m.sources?.length > 0 && (
                  <span className="cb-sources">
                    {m.mode === "llm" ? "IA + " : ""}
                    {[...new Set(m.sources)].join(" · ")}
                  </span>
                )}
              </div>
            ))}
            {enCours && <BullesChargement />}
            <div ref={finRef} />
          </div>

          {suggestions.length > 0 && (
            <div className="cb-suggestions">
              {suggestions.slice(0, 4).map((s) => (
                <button key={s} type="button" onClick={() => envoyer(s)}>
                  {s}
                </button>
              ))}
            </div>
          )}

          <form className="cb-saisie" onSubmit={onSubmit}>
            <input
              value={saisie}
              onChange={(e) => setSaisie(e.target.value)}
              placeholder="Pose ta question…"
              maxLength={1000}
              aria-label="Message à TradeBot"
            />
            <button type="submit" disabled={enCours || !saisie.trim()} aria-label="Envoyer">
              ➤
            </button>
          </form>
        </section>
      )}

      <button
        type="button"
        className="cb-bulle"
        onClick={() => setOuvert((v) => !v)}
        aria-label={ouvert ? "Fermer TradeBot" : "Ouvrir TradeBot, l'assistant"}
        aria-expanded={ouvert}
      >
        {ouvert ? "×" : "🤖"}
      </button>
    </div>
  );
}
