import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { api } from "../services/api.js";
import "./formation.css";

/* Formation thématique (IA / Actuariat) : glossaire → QCM → correction.
   Même parcours que le test de niveau, mais :
   - répérable autant de fois qu'on veut (aucun impact sur le niveau) ;
   - les explications détaillées sont montrées à la fin ;
   - la page vit DANS la coque principale (pas un écran à part).

   Thème accepté : "ia" | "actuariat". */

const DIFFICULTY = { 1: "Facile", 2: "Moyen" };
const LETTERS = ["A", "B", "C", "D"];

const TITLES = {
  ia: {
    label: "Formation IA",
    lead: "Comprendre et utiliser le module IA & Prédictions de TradeLab : prédiction de cours, sentiment des actualités, agent de trading et backtest.",
  },
  actuariat: {
    label: "Formation Actuariat",
    lead: "Comprendre l'actuariat tel qu'il est implémenté dans TradeLab : VaR, simulations Monte Carlo, modèles stochastiques, obligations et optimisation.",
  },
};

export default function ThematicFormationPage() {
  const { theme } = useParams();
  const navigate = useNavigate();
  const [quiz, setQuiz] = useState(null);
  const [meta, setMeta] = useState(null); // meilleure tentative (score, essais)
  const [step, setStep] = useState("intro"); // intro -> glossary -> quiz -> result
  const [index, setIndex] = useState(0);
  const [answers, setAnswers] = useState({});
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const meta0 = TITLES[theme];

  useEffect(() => {
    if (!meta0) {
      navigate("/formation", { replace: true });
      return;
    }
    api(`/formation/themes/${theme}/quiz`)
      .then(setQuiz)
      .catch((err) => setError(err.message));
    api("/formation/themes")
      .then((all) => setMeta(all.find((t) => t.theme === theme) || null))
      .catch(() => {});
  }, [theme, meta0, navigate]);

  // Raccourcis clavier : 1-4 pour répondre, flèches pour naviguer (comme le test de niveau)
  useEffect(() => {
    if (step !== "quiz" || !quiz) return undefined;
    const q = quiz.questions[index];
    const onKey = (e) => {
      const n = Number(e.key);
      if (n >= 1 && n <= q.options.length) setAnswers((a) => ({ ...a, [q.id]: n - 1 }));
      if (e.key === "ArrowRight" && index < quiz.questions.length - 1) setIndex(index + 1);
      if (e.key === "ArrowLeft" && index > 0) setIndex(index - 1);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [step, index, quiz]);

  async function submit() {
    setBusy(true);
    setError("");
    try {
      const res = await api(`/formation/themes/${theme}/submit`, {
        method: "POST",
        body: JSON.stringify({ answers }),
      });
      setResult(res);
      setStep("result");
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  function restart() {
    setAnswers({});
    setIndex(0);
    setResult(null);
    setStep("glossary");
  }

  if (!meta0) return null;
  if (error && !quiz) {
    return (
      <section className="page">
        <p className="status error">{error}</p>
        <button className="pl-btn" onClick={() => navigate("/formation")}>
          ← Retour aux formations
        </button>
      </section>
    );
  }
  if (!quiz) return <p className="status">Chargement…</p>;

  const questions = quiz.questions;
  const q = questions[index];
  const isLast = index === questions.length - 1;
  const answered = Object.keys(answers).length;

  return (
    <section className="page">
      <div className="page-head">
        <div>
          <p className="page-kicker">TradeLab / Formation</p>
          <h1>{meta0.label}</h1>
          <p className="page-lead">{meta0.lead}</p>
        </div>
        <button className="pl-btn" onClick={() => navigate("/formation")}>
          ← Retour aux formations
        </button>
      </div>

      {meta && meta.best_score !== null && (
        <p className="pl-pill" style={{ marginBottom: "1rem" }}>
          Ta meilleure tentative : {meta.best_score} / {meta.max_score} pts ·{" "}
          {meta.attempts} essai{meta.attempts > 1 ? "s" : ""}
        </p>
      )}

      {step === "intro" && (
        <section className="pl-hero">
          <span className="pl-pill">Formation thématique · répétable</span>
          <h1 style={{ marginTop: "0.8rem" }}>{meta0.label}</h1>
          <p>{meta0.lead} Aucune note : le but est de comprendre, l'explication de chaque réponse est donnée à la fin.</p>
          <ul className="pl-facts">
            <li>
              <strong>{quiz.glossary.length}</strong>
              <span>définitions à lire</span>
            </li>
            <li>
              <strong>{questions.length}</strong>
              <span>questions</span>
            </li>
            <li>
              <strong>≈ {Math.max(5, Math.round(questions.length * 0.8))}</strong>
              <span>minutes</span>
            </li>
            <li>
              <strong>∞</strong>
              <span>tentatives</span>
            </li>
          </ul>
          <p className="pl-note">
            Tu peux repasser cette formation autant de fois que tu veux : seul ton meilleur
            score est conservé, et il ne change pas ton niveau de joueur.
          </p>
          <button className="pl-btn primary big" onClick={() => setStep("glossary")}>
            C'est parti
          </button>
        </section>
      )}

      {step === "glossary" && (
        <section className="pl-panel">
          <h1>Les mots à connaître</h1>
          <p className="pl-sub">
            Parcours ces {quiz.glossary.length} définitions : elles reviennent dans les questions —
            et sur les pages du module.
          </p>
          <div className="pl-glossary">
            {quiz.glossary.map((g, i) => (
              <article key={g.term} className="pl-term">
                <span className="pl-term-num">{String(i + 1).padStart(2, "0")}</span>
                <h3>{g.term}</h3>
                <p>{g.definition}</p>
              </article>
            ))}
          </div>
          <div className="pl-actions end">
            <button className="pl-btn primary big" onClick={() => setStep("quiz")}>
              Commencer le questionnaire
            </button>
          </div>
        </section>
      )}

      {step === "quiz" && (
        <section className="pl-panel">
          <div className="pl-top">
            <span>
              Question <strong>{index + 1}</strong> / {questions.length}
            </span>
            <span className={`pl-diff d${q.points}`}>
              {DIFFICULTY[q.points] || `+${q.points} pts`} · {q.points} pt{q.points > 1 ? "s" : ""}
            </span>
          </div>
          <div className="pl-steps">
            {questions.map((x, i) => (
              <button
                key={x.id}
                aria-label={`Question ${i + 1}`}
                className={`pl-dot${i === index ? " current" : ""}${answers[x.id] !== undefined ? " done" : ""}`}
                onClick={() => setIndex(i)}
              />
            ))}
          </div>

          <div key={q.id} className="pl-question">
            <h2>{q.prompt}</h2>
            <div className="pl-options">
              {q.options.map((opt, i) => (
                <button
                  key={i}
                  className={`pl-option${answers[q.id] === i ? " selected" : ""}`}
                  onClick={() => setAnswers({ ...answers, [q.id]: i })}
                >
                  <span className="pl-letter">{LETTERS[i]}</span>
                  <span>{opt}</span>
                </button>
              ))}
            </div>
          </div>

          {error && <p className="status error">{error}</p>}
          <div className="pl-actions">
            <button className="pl-btn" onClick={() => setIndex(index - 1)} disabled={index === 0}>
              ← Précédent
            </button>
            <span className="pl-hint">Astuce : touches 1 à 4 et flèches</span>
            {isLast ? (
              <button className="pl-btn primary" onClick={submit} disabled={busy}>
                {busy ? "Calcul…" : `Terminer (${answered}/${questions.length})`}
              </button>
            ) : (
              <button className="pl-btn primary" onClick={() => setIndex(index + 1)}>
                Suivant →
              </button>
            )}
          </div>
        </section>
      )}

      {step === "result" && result && (
        <section className="pl-panel">
          <div className="pl-result">
            <div className="pl-gauge pl-gauge-sm" aria-hidden="true">
              <svg viewBox="0 0 120 120">
                <circle cx="60" cy="60" r="54" className="pl-gauge-bg" />
                <circle
                  cx="60"
                  cy="60"
                  r="54"
                  className="pl-gauge-fg"
                  style={{
                    stroke: result.score / result.max_score >= 0.6 ? "#3dd68c" : "#f5b94a",
                    strokeDasharray: 2 * Math.PI * 54,
                    strokeDashoffset: 2 * Math.PI * 54 * (1 - result.score / result.max_score),
                  }}
                />
              </svg>
              <div className="pl-gauge-text">
                <strong>{result.score}</strong>
                <span>/ {result.max_score}</span>
              </div>
            </div>
            <div>
              <span className="pl-pill">
                {result.correct} bonne{result.correct > 1 ? "s" : ""} réponse{result.correct > 1 ? "s" : ""} sur{" "}
                {result.total}
              </span>
              <h1 style={{ marginTop: "0.6rem" }}>
                {result.score === result.max_score
                  ? "Sans faute — le module n'a plus de secret pour toi !"
                  : result.score / result.max_score >= 0.6
                  ? "Bien joué — relis les explications pour viser le sans-faute."
                  : "Les explications ci-dessous valent tous les cours : chaque erreur est démontée."}
              </h1>
              <p className="pl-sub">
                Ta meilleure note pour cette formation est conservée ({meta0.label}) —
                tu peux repasser le questionnaire autant de fois que tu veux.
              </p>
            </div>
          </div>

          <details className="pl-review" open>
            <summary>Correction détaillée</summary>
            <ol>
              {questions.map((qq, i) => {
                const d = result.details[i];
                return (
                  <li key={qq.id} className={d.correct ? "ok" : "ko"}>
                    <strong>{qq.prompt}</strong>
                    <p>
                      {d.correct ? "✓ Correct" : "✗ Bonne réponse"} : {qq.options[d.answer]}
                    </p>
                    <p className="pl-expl">{d.explanation}</p>
                  </li>
                );
              })}
            </ol>
          </details>

          <div className="pl-actions end">
            <button className="pl-btn" onClick={restart}>
              Repasser le questionnaire
            </button>
            <button className="pl-btn primary big" onClick={() => navigate("/formation")}>
              Retour aux formations
            </button>
          </div>
        </section>
      )}
    </section>
  );
}
