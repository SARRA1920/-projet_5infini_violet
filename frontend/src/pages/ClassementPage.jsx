import { useEffect, useState } from "react";
import { api } from "../services/api.js";
import { useI18n } from "../context/I18nContext.jsx";
import { getLocale } from "../services/i18nStore.js";
import "./rooms.css";

const num = (n) => Number(n).toLocaleString(getLocale(), { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const cls = (n) => (n > 0 ? "up" : n < 0 ? "down" : "");
const medal = (rank) => (rank === 1 ? "🥇" : rank === 2 ? "🥈" : rank === 3 ? "🥉" : rank);

export default function ClassementPage() {
  const { t } = useI18n();
  const [board, setBoard] = useState(null);
  const [error, setError] = useState("");
  const [tab, setTab] = useState("overall");

  useEffect(() => {
    api("/salles-de-jeu/classement")
      .then(setBoard)
      .catch((err) => setError(err.message));
  }, []);

  if (error) return <p className="status error">{error}</p>;
  if (!board) return <p className="status">Chargement…</p>;

  const room = board.rooms.find((r) => r.key === tab);

  return (
    <section className="page rm">
      <div className="page-head">
        <div>
          <p className="page-kicker">{t("TradeLab / Communauté")}</p>
          <h1>{t("Classement")}</h1>
          <p className="page-lead">
            {t("Les meilleurs joueurs des salles de jeu (Événement, Stratégie, IA / choc, Temps réel). Seules les parties terminées comptent, avec le meilleur score de chacun par type de salle.")}
          </p>
        </div>
      </div>

      <div className="rm-tabs">
        <button className={tab === "overall" ? "active" : ""} onClick={() => setTab("overall")}>
          {t("Général")}
        </button>
        {board.rooms.map((r) => (
          <button key={r.key} className={tab === r.key ? "active" : ""} onClick={() => setTab(r.key)}>
            {r.name}
          </button>
        ))}
      </div>

      <article className="panel">
        {tab === "overall" ? (
          board.overall.length ? (
            <table className="rm-table rm-board">
              <thead>
                <tr>
                  <th>{t("Rang")}</th>
                  <th>{t("Joueur")}</th>
                  <th>{t("Types de salles joués")}</th>
                  <th>{t("Total")}</th>
                </tr>
              </thead>
              <tbody>
                {board.overall.map((e) => (
                  <tr key={e.username} className={e.is_me ? "me" : ""}>
                    <td>{medal(e.rank)}</td>
                    <td>
                      {e.username} {e.is_me && <em>{t("(toi)")}</em>}
                    </td>
                    <td>{e.rooms_done} / 4</td>
                    <td className={cls(e.total)}>{num(e.total)} {t("pts")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <p className="rm-muted">{t("Personne n'a encore terminé de salle. Sois le premier !")}</p>
          )
        ) : room.entries.length ? (
          <table className="rm-table rm-board">
            <thead>
              <tr>
                <th>{t("Rang")}</th>
                <th>{t("Joueur")}</th>
                <th>{t("Rendement")}</th>
                <th>{t("Perte max.")}</th>
                <th>{t("Score")}</th>
              </tr>
            </thead>
            <tbody>
              {room.entries.map((e) => (
                <tr key={e.username} className={e.is_me ? "me" : ""}>
                  <td>{medal(e.rank)}</td>
                  <td>
                    {e.username} {e.is_me && <em>{t("(toi)")}</em>}
                  </td>
                  <td className={cls(e.return_pct)}>{num(e.return_pct)} %</td>
                  <td className="down">−{num(e.max_drawdown_pct)} %</td>
                  <td className={cls(e.score)}>{num(e.score)} {t("pts")}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <p className="rm-muted">{t("Personne n'a encore terminé cette salle.")}</p>
        )}
      </article>
    </section>
  );
}
