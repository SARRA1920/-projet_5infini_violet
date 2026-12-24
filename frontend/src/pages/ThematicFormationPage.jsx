import { useEffect, useMemo, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { api } from "../services/api.js";
import { useI18n } from "../context/I18nContext.jsx";
import "./formation.css";

/* Formation thématique (IA / Actuariat) : objectifs → glossaire par chapitres
   → QCM avec indices dépliables → correction « coach ».

   Parcours pensé grands débutants :
   - l'intro annonce les objectifs concrets (« ce que tu sauras faire ») ;
   - le glossaire est groupé par chapitre, chaque terme porte une analogie du
     quotidien (💡) et un exemple dans TradeLab (🎯) ;
   - chaque question propose un indice qui oriente la réflexion sans révél ;
   - le résultat devient un coach : bande d'encouragement selon le score,
     comparaison « ta réponse / bonne réponse », et des cartes « Et
     maintenant ? » qui pointent vers les vraies pages du module pour
     pratiquer.

   Thème accepté : "ia" | "actuariat". */

const DIFFICULTY = { 1: "Facile", 2: "Moyen", 3: "Costaud" };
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

/* Où pratiquer après la formation : les vraies pages du module. */
const NEXT_STEPS = {
  ia: [
    {
      to: "/ia/prediction",
      title: "Lancer ta première prédiction",
      text: "Choisis un actif et lis la fourchette rendue : centre = meilleure estimation, marge = honnêteté du modèle sur l'incertitude.",
    },
    {
      to: "/ia/sentiment",
      title: "Lire l'humeur des actualités",
      text: "Regarde les titres classés positifs/négatifs et repère les contre-sens possibles qu'on t'a appris à éviter.",
    },
    {
      to: "/ia/agent",
      title: "Observer l'agent de trading",
      text: "Regarde-le décider BUY/SELL/HOLD et repense à la récompense : il fait exactement ce pour quoi il est noté.",
    },
    {
      to: "/ia/backtest",
      title: "Tester une stratégie en replay",
      text: "Rejoue le passé avec ta stratégie et garde le réflexe : trop beau = louche (surapprentissage ?).",
    },
  ],
  actuariat: [
    {
      to: "/actuariat/risque",
      title: "Lire la VaR de ton portefeuille",
      text: "Ton « mauvais jour ordinaire » : compare VaR et Expected Shortfall pour mesurer la gravité des pires jours.",
    },
    {
      to: "/actuariat/laboratoire",
      title: "Explorer mille futurs",
      text: "Lance une simulation Monte Carlo et lis l'éventail des trajectoires : un éventail, pas une promesse.",
    },
    {
      to: "/actuariat/obligations",
      title: "Comprendre le prix d'une obligation",
      text: "Fais bouger les taux et regarde la duration expliquer pourquoi certaines obligations tremblent plus que d'autres.",
    },
    {
      to: "/actuariat/optimisation",
      title: "Choisir ton point sur la frontière",
      text: "Fixe ton niveau de risque accepté et regarde le rendement espéré maximal atteignable : le compromis, sans se mentir.",
    },
  ],
};

/* Bandes d'encouragement : on félicite, on ne juge jamais. */
function coachBand(score, max) {
  const r = score / max;
  if (r === 1)
    return {
      emoji: "🏆",
      title: "Sans faute — le module n'a plus de secret pour toi !",
      text: "Passe à la pratique : les cartes ci-dessous te donnent trois rendez-vous concrets dans le module. À ce niveau, c'est en manipulant qu'on apprend encore.",
    };
  if (r >= 0.75)
    return {
      emoji: "🎉",
      title: "Excellent — tu maîtrises l'essentiel !",
      text: "Encore une ou deux explications à peaufiner et le sans-faute est à toi. Relis les points marqués ✗ : chaque erreur démontée vaut un cours.",
    };
  if (r >= 0.5)
    return {
      emoji: "💪",
      title: "Bien joué — la moitié du chemin est faite !",
      text: "Tu as les bases. Repasse le questionnaire après avoir lu les explications : la deuxième tentative progresse presque toujours, c'est l'effet coach.",
    };
  return {
    emoji: "🌱",
    title: "Tu viens de semer les graines — et c'est exactement comme ça qu'on commence !",
    text: "Aucun score n'est attendu ici : le trésor, c'est la correction ci-dessous. Lis chaque explication tranquillement, puis repasse : tu verras la différence.",
  };
}

export default function ThematicFormationPage() {
  const { theme } = useParams();
  const { t } = useI18n();
  const navigate = useNavigate();
  const [quiz, setQuiz] = useState(null);
  const [meta, setMeta] = useState(null); // meilleure tentative (score, essais)
  const [step, setStep] = useState("intro"); // intro -> glossary -> quiz -> result
  const [index, setIndex] = useState(0);
  const [answers, setAnswers] = useState({});
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [hintOpen, setHintOpen] = useState({});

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
    setHintOpen({});
    setStep("glossary");
  }

  /* Glossaire groupé par chapitre (l'ordre du JSON est conservé). */
  const chapters = useMemo(() => {
    if (!quiz) return [];
    const out = [];
    for (const g of quiz.glossary) {
      const key = g.chapter || "";
      let ch = out.find((c) => c.key === key);
      if (!ch) {
        ch = { key, terms: [] };
        out.push(ch);
      }
      ch.terms.push(g);
    }
    return out;
  }, [quiz]);

  if (!meta0) return null;
  if (error && !quiz) {
    return (
      <section className="page">
        <p className="status error">{error}</p>
        <button className="pl-btn" onClick={() => navigate("/formation")}>
          {t("← Retour aux formations")}
        </button>
      </section>
    );
  }
  if (!quiz) return <p className="status">Chargement…</p>;

  const questions = quiz.questions;
  const q = questions[index];
  const isLast = index === questions.length - 1;
  const answered = Object.keys(answers).length;
  const steps = NEXT_STEPS[theme] || [];
  const band = result ? coachBand(result.score, result.max_score) : null;

  return (
    <section className="page">
      <div className="page-head">
        <div>
          <p className="page-kicker">{t("TradeLab / Formation")}</p>
          <h1>{t(meta0.label)}</h1>
          <p className="page-lead">{t(meta0.lead)}</p>
        </div>
        <button className="pl-btn" onClick={() => navigate("/formation")}>
          {t("← Retour aux formations")}
        </button>
      </div>

      {meta && meta.best_score !== null && (
        <p className="pl-pill" style={{ marginBottom: "1rem" }}>
          {t("Ta meilleure tentative : {score} / {max} pts · {essais} essai{s}", { score: meta.best_score, max: meta.max_score, essais: meta.attempts, s: meta.attempts > 1 ? "s" : "" })}
        </p>
      )}

      {step === "intro" && (
        <section className="pl-hero">
          <span className="pl-pill">{t("Formation thématique · répétable")}</span>
          <h1 style={{ marginTop: "0.8rem" }}>{t(meta0.label)}</h1>
          <p>{t(meta0.lead)} {t("Aucune note : le but est de comprendre, l'explication de chaque réponse est donnée à la fin.")}</p>
          <ul className="pl-facts">
            <li>
              <strong>{quiz.glossary.length}</strong>
              <span>{t("définitions à lire")}</span>
            </li>
            <li>
              <strong>{questions.length}</strong>
              <span>{t("questions")}</span>
            </li>
            <li>
              <strong>≈ {quiz.minutes || Math.max(5, Math.round(questions.length * 0.8))}</strong>
              <span>{t("minutes")}</span>
            </li>
            <li>
              <strong>∞</strong>
              <span>{t("tentatives")}</span>
            </li>
          </ul>
          {quiz.objectives?.length > 0 && (
            <div className="pl-objectives">
              <h3>{t("Ce que tu sauras faire à la fin")}</h3>
              <ul>
                {quiz.objectives.map((o) => (
                  <li key={o}>
                    <span className="pl-obj-check" aria-hidden="true">✓</span>
                    {o}
                  </li>
                ))}
              </ul>
            </div>
          )}
          <p className="pl-note">
            {t("Tu peux repasser cette formation autant de fois que tu veux : seul ton meilleur score est conservé, et il ne change pas ton niveau de joueur.")}
          </p>
          <button className="pl-btn primary big" onClick={() => setStep("glossary")}>
            {t("C'est parti")}
          </button>
        </section>
      )}

      {step === "glossary" && (
        <section className="pl-panel">
          <h1>{t("Les mots à connaître")}</h1>
          <p className="pl-sub">
            {chapters.length > 1
              ? t("{n} chapitres, {m} notions : chaque mot passe par une image du quotidien (💡) puis par son usage réel dans TradeLab (🎯). Elles reviennent dans les questions.", { n: chapters.length, m: quiz.glossary.length })
              : t("Parcours ces {n} définitions : elles reviennent dans les questions — et sur les pages du module.", { n: quiz.glossary.length })}
          </p>
          {chapters.map((ch, ci) => (
            <div key={ch.key || ci} className="pl-chapter">
              {ch.key && (
                <h2 className="pl-chapter-title">
                  <span className="pl-chapter-num">{ci + 1}</span> {ch.key}
                </h2>
              )}
              <div className="pl-glossary">
                {ch.terms.map((g, i) => (
                  <article key={g.term} className="pl-term">
                    <span className="pl-term-num">{String(i + 1).padStart(2, "0")}</span>
                    <h3>{g.term}</h3>
                    <p>{g.definition}</p>
                    {g.analogy && (
                      <p className="pl-analogy">
                        <span aria-hidden="true">💡</span> {g.analogy}
                      </p>
                    )}
                    {g.example && (
                      <p className="pl-example">
                        <span aria-hidden="true">🎯</span> {g.example}
                      </p>
                    )}
                  </article>
                ))}
              </div>
            </div>
          ))}
          <div className="pl-actions end">
            <button className="pl-btn primary big" onClick={() => setStep("quiz")}>
              {t("Commencer le questionnaire")}
            </button>
          </div>
        </section>
      )}

      {step === "quiz" && (
        <section className="pl-panel">
          <div className="pl-top">
            <span>
              {t("Question")} <strong>{index + 1}</strong> / {questions.length}
            </span>
            <span className={`pl-diff d${q.points}`}>
              {t(DIFFICULTY[q.points]) || `+${q.points} pts`} · {q.points} {t("pt")}{q.points > 1 ? "s" : ""}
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
            {q.hint && (
              <div className="pl-hintbox">
                <button
                  type="button"
                  className={`pl-hint-toggle${hintOpen[q.id] ? " open" : ""}`}
                  onClick={() => setHintOpen((h) => ({ ...h, [q.id]: !h[q.id] }))}
                >
                  💡 {t("Un coup de main ?")}
                </button>
                {hintOpen[q.id] && <p className="pl-hint-text">{q.hint}</p>}
              </div>
            )}
          </div>

          {error && <p className="status error">{error}</p>}
          <div className="pl-actions">
            <button className="pl-btn" onClick={() => setIndex(index - 1)} disabled={index === 0}>
              {t("← Précédent")}
            </button>
            <span className="pl-hint">{t("Astuce : touches 1 à 4 et flèches")}</span>
            {isLast ? (
              <button className="pl-btn primary" onClick={submit} disabled={busy}>
                {busy ? t("Calcul…") : t("Terminer") + ` (${answered}/${questions.length})`}
              </button>
            ) : (
              <button className="pl-btn primary" onClick={() => setIndex(index + 1)}>
                {t("Suivant →")}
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
                {result.correct} {t("bonne{s} réponse{s} sur", { s: result.correct > 1 ? "s" : "" })}{" "}
                {result.total}
              </span>
              <h1 style={{ marginTop: "0.6rem" }}>
                <span className="pl-coach-emoji" aria-hidden="true">{band.emoji}</span> {t(band.title)}
              </h1>
              <p className="pl-sub">{t(band.text)}</p>
            </div>
          </div>

          <details className="pl-review" open>
            <summary>{t("Correction détaillée — ta réponse face à la bonne")}</summary>
            <ol>
              {questions.map((qq, i) => {
                const d = result.details[i];
                const chosen = d.chosen !== null && d.chosen !== undefined ? qq.options[d.chosen] : null;
                return (
                  <li key={qq.id} className={d.correct ? "ok" : "ko"}>
                    <strong>{qq.prompt}</strong>
                    {d.correct ? (
                      <p>✓ {t("Correct :")} {qq.options[d.answer]}</p>
                    ) : (
                      <p className="pl-review-vs">
                        <span className="pl-review-you">{t("Ta réponse :")} {chosen === null ? t("pas de réponse") : `« ${chosen} »`}</span>
                        <span className="pl-review-good">{t("Bonne réponse :")} « {qq.options[d.answer]} »</span>
                      </p>
                    )}
                    <p className="pl-expl">{d.explanation}</p>
                  </li>
                );
              })}
            </ol>
          </details>

          <div className="pl-next">
            <h2>{t("Et maintenant ? Passe à la pratique")}</h2>
            <p className="pl-sub">
              {t("La théorie vient de faire son travail — place au concret : chaque carte t'emmène sur une vraie page du module, avec une mission de 2 minutes.")}
            </p>
            <div className="pl-next-grid">
              {steps.map((s) => (
                <button key={s.to} className="pl-next-card" onClick={() => navigate(s.to)}>
                  <strong>{t(s.title)}</strong>
                  <span>{t(s.text)}</span>
                  <em aria-hidden="true">{t("Aller y →")}</em>
                </button>
              ))}
            </div>
          </div>

          <div className="pl-actions end">
            <button className="pl-btn" onClick={restart}>
              {t("Repasser le questionnaire")}
            </button>
            <button className="pl-btn primary big" onClick={() => navigate("/formation")}>
              {t("← Retour aux formations")}
            </button>
          </div>
        </section>
      )}
    </section>
  );
}
