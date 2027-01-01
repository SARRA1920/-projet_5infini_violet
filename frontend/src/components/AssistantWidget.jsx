// Bulle de chat flottante, presente sur toutes les pages (montee une seule
// fois dans AppShell). Agent conversationnel libre - le joueur peut poser
// n'importe quelle question sur l'application ou sur la finance ; perimetre
// et refus gere cote backend (voir app/services/assistant.py).
//
// Different du guide AppCoach (astuces pre-ecrites, figees par page) : ici
// une vraie conversation, avec reponse generee a la volee par un LLM.
//
// La conversation vit uniquement en memoire (pas de persistance, pas
// d'historique stocke cote serveur) : elle repart a zero a chaque
// rechargement de page. C'est voulu pour une premiere version simple.
import { useEffect, useRef, useState } from "react";
import { api } from "../services/api.js";
import "./assistant-widget.css";

const BUBBLE_ICON = (
  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d="M21 11.5a8.38 8.38 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.38 8.38 0 0 1-3.8-.9L3 21l1.9-5.7a8.38 8.38 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.38 8.38 0 0 1 3.8-.9h.5a8.48 8.48 0 0 1 8 8v.5z" />
  </svg>
);

const CLOSE_ICON = (
  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
    <path d="M18 6 6 18M6 6l12 12" />
  </svg>
);

export default function AssistantWidget() {
  const [open, setOpen] = useState(false);
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");
  const listRef = useRef(null);

  useEffect(() => {
    if (listRef.current) {
      listRef.current.scrollTop = listRef.current.scrollHeight;
    }
  }, [messages, open]);

  async function send(e) {
    e.preventDefault();
    const text = input.trim();
    if (!text || sending) return;

    // Seuls les derniers echanges servent de contexte (le backend n'en garde
    // que 8) ; chaque message est borne a la limite acceptee par l'API.
    const history = messages
      .slice(-8)
      .map(({ role, content }) => ({ role, content: content.slice(0, 4000) }));
    setMessages((m) => [...m, { role: "user", content: text }]);
    setInput("");
    setError("");
    setSending(true);
    try {
      const data = await api("/assistant/chat", {
        method: "POST",
        body: JSON.stringify({ message: text, history }),
      });
      setMessages((m) => [...m, { role: "assistant", content: data.reply }]);
    } catch (err) {
      setError(err.message || "L'assistant n'a pas pu répondre.");
    } finally {
      setSending(false);
    }
  }

  return (
    <div className="aw-root">
      {open && (
        <div className="aw-panel" role="dialog" aria-label="Assistant">
          <div className="aw-header">
            <span>Assistant</span>
            <button type="button" className="aw-close" onClick={() => setOpen(false)} aria-label="Fermer">
              {CLOSE_ICON}
            </button>
          </div>
          <div className="aw-list" ref={listRef}>
            {messages.length === 0 && (
              <p className="aw-hint">
                Pose-moi une question sur l'application ou sur un concept de finance.
              </p>
            )}
            {messages.map((m, i) => (
              <div key={i} className={`aw-msg aw-msg-${m.role}`}>
                {m.content}
              </div>
            ))}
            {sending && <div className="aw-msg aw-msg-assistant aw-pending">…</div>}
          </div>
          {error && <p className="aw-error">{error}</p>}
          <form className="aw-form" onSubmit={send}>
            <input
              type="text"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder="Écris ta question…"
              maxLength={1000}
              disabled={sending}
            />
            <button type="submit" disabled={sending || !input.trim()}>
              Envoyer
            </button>
          </form>
        </div>
      )}
      <button
        type="button"
        className="aw-bubble"
        onClick={() => setOpen((v) => !v)}
        aria-label={open ? "Fermer l'assistant" : "Ouvrir l'assistant"}
      >
        {open ? CLOSE_ICON : BUBBLE_ICON}
      </button>
    </div>
  );
}
