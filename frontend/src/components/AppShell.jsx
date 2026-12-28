import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { useAuth } from "../context/AuthContext.jsx";
import { useI18n } from "../context/I18nContext.jsx";
import GuideTour from "./GuideTour.jsx";
import LanguageSwitcher from "./LanguageSwitcher.jsx";
import NewsFeed from "./NewsFeed.jsx";
import AssistantWidget from "./AssistantWidget.jsx";
import useTheme from "../hooks/useTheme.js";
import AppCoach from "./ai/AppCoach.jsx";
import { coachContentFor } from "./ai/appCoachContent.js";
import { guideEnabled, setGuideEnabled, subscribe } from "./ai/coachStore.js";
import "./ai/ai-coach.css";

const NAV = [
  {
    items: [
      { to: "/accueil", label: "Tableau de bord", icon: "grid", end: true },
      { to: "/marches", label: "Marchés", icon: "bars" },
      { to: "/trading", label: "Trading", icon: "swap" },
      { to: "/portefeuille", label: "Portefeuille", icon: "wallet" },
      { to: "/analyse", label: "Analyse", icon: "trend" },
      { to: "/analyse-fondamentale", label: "Analyse fondamentale", icon: "doc" },
    ],
  },
  {
    section: "Intelligence",
    items: [
      { to: "/ia", label: "IA & Prédictions", icon: "spark", badge: "IA" },
      { to: "/stress-testing", label: "Stress Testing", icon: "pulse" },
      { to: "/actuariat", label: "Actuariat", icon: "calc" },
    ],
  },
  {
    section: "Communauté",
    items: [
      { to: "/formation", label: "Formation", icon: "book" },
      { to: "/salles-de-jeu", label: "Salles de jeu", icon: "dice" },
      { to: "/classement", label: "Classement", icon: "trophy" },
      { to: "/administration", label: "Administration", icon: "shield" },
    ],
  },
];

function Icon({ name }) {
  const common = {
    viewBox: "0 0 24 24",
    width: 18,
    height: 18,
    fill: "none",
    stroke: "currentColor",
    strokeWidth: 1.8,
    strokeLinecap: "round",
    strokeLinejoin: "round",
  };
  if (name === "grid") {
    return (
      <svg {...common}>
        <rect x="3" y="3" width="7" height="7" rx="1.5" />
        <rect x="14" y="3" width="7" height="7" rx="1.5" />
        <rect x="3" y="14" width="7" height="7" rx="1.5" />
        <rect x="14" y="14" width="7" height="7" rx="1.5" />
      </svg>
    );
  }
  if (name === "bars") {
    return (
      <svg {...common}>
        <path d="M4 19V10M10 19V5M16 19v-7M22 19H2" />
      </svg>
    );
  }
  if (name === "swap") {
    return (
      <svg {...common}>
        <path d="M7 7h11l-3-3M17 17H6l3 3" />
      </svg>
    );
  }
  if (name === "wallet") {
    return (
      <svg {...common}>
        <rect x="3" y="6" width="18" height="13" rx="2" />
        <path d="M3 10h18M16 14h2" />
      </svg>
    );
  }
  if (name === "trend") {
    return (
      <svg {...common}>
        <path d="M4 16l5-5 4 3 7-7" />
        <path d="M14 7h6v6" />
      </svg>
    );
  }
  if (name === "spark") {
    return (
      <svg {...common}>
        <path d="M12 3l1.6 4.8L18 9.4l-4.4 1.6L12 16l-1.6-5L6 9.4l4.4-1.6L12 3zM18 14l.8 2.2L21 17l-2.2.8L18 20l-.8-2.2L15 17l2.2-.8L18 14z" />
      </svg>
    );
  }
  if (name === "pulse") {
    return (
      <svg {...common}>
        <path d="M3 12h4l2-5 4 10 2-5h6" />
      </svg>
    );
  }
  if (name === "calc") {
    return (
      <svg {...common}>
        <rect x="5" y="3" width="14" height="18" rx="2" />
        <path d="M8 7h8M8 12h2M12 12h2M16 12h0M8 16h2M12 16h2" />
      </svg>
    );
  }
  if (name === "doc") {
    return (
      <svg {...common}>
        <path d="M7 3h7l4 4v14H7z" />
        <path d="M14 3v4h4M9 12h6M9 16h6M9 8h2" />
      </svg>
    );
  }
  if (name === "book") {
    return (
      <svg {...common}>
        <path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H20v16H6.5A2.5 2.5 0 0 0 4 21.5z" />
        <path d="M4 5.5V19" />
      </svg>
    );
  }
  if (name === "trophy") {
    return (
      <svg {...common}>
        <path d="M8 4h8v5a4 4 0 0 1-8 0V4zM8 6H5a3 3 0 0 0 3 4M16 6h3a3 3 0 0 1-3 4M12 13v3M9 20h6M10 16h4" />
      </svg>
    );
  }
  if (name === "dice") {
    return (
      <svg {...common}>
        <rect x="3" y="3" width="18" height="18" rx="4" />
        <circle cx="8" cy="8" r="1" fill="currentColor" stroke="none" />
        <circle cx="16" cy="8" r="1" fill="currentColor" stroke="none" />
        <circle cx="12" cy="12" r="1" fill="currentColor" stroke="none" />
        <circle cx="8" cy="16" r="1" fill="currentColor" stroke="none" />
        <circle cx="16" cy="16" r="1" fill="currentColor" stroke="none" />
      </svg>
    );
  }
  return (
    <svg {...common}>
      <path d="M12 3l7 3v6c0 4.5-3 7.5-7 9-4-1.5-7-4.5-7-9V6l7-3z" />
    </svg>
  );
}

// Horaires reels de la BVMT (Bourse de Tunis) : session continue 9h00-14h30, heure de
// Tunis, du lundi au vendredi. Calcule a partir de l'heure de Tunis (pas celle du
// navigateur) pour que l'indicateur reste correct meme consulte depuis un autre fuseau.
const MARKET_OPEN_MINUTES = 9 * 60;       // 9h00
const MARKET_CLOSE_MINUTES = 14 * 60 + 30; // 14h30

function tunisNow() {
  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone: "Africa/Tunis",
    weekday: "short",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).formatToParts(new Date());
  const get = (type) => parts.find((p) => p.type === type)?.value;
  const weekdayIndex = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"].indexOf(get("weekday"));
  const hour = Number(get("hour")) % 24; // "24" à minuit avec hour12: false
  const minute = Number(get("minute"));
  return { weekdayIndex, minutes: hour * 60 + minute };
}

function marketStatus() {
  const { weekdayIndex, minutes } = tunisNow();
  const isWeekday = weekdayIndex >= 1 && weekdayIndex <= 5; // lundi à vendredi
  const isOpen = isWeekday && minutes >= MARKET_OPEN_MINUTES && minutes < MARKET_CLOSE_MINUTES;
  return { isOpen };
}

function useMarketStatus() {
  const [status, setStatus] = useState(marketStatus);
  useEffect(() => {
    const id = setInterval(() => setStatus(marketStatus()), 30_000);
    return () => clearInterval(id);
  }, []);
  return status;
}

export default function AppShell() {
  const { user, logout } = useAuth();
  const { t } = useI18n();
  const navigate = useNavigate();
  const location = useLocation();
  const [params] = useSearchParams();
  const [query, setQuery] = useState(params.get("q") || "");
  const [menu, setMenu] = useState(null);
  const { theme, basculer } = useTheme();
  const market = useMarketStatus();
  // Guide débutant : même préférence que le module IA (localStorage partagé),
  // donc un seul réglage pour toute la plateforme.
  const [guideOn, setGuideOn] = useState(guideEnabled());
  useEffect(() => subscribe(() => setGuideOn(guideEnabled())), []);
  // Un seul bouton « Guide » pour toute la plateforme, y compris le module IA :
  // il pilote la même préférence partagée (coachStore) que les pastilles « ? ».
  const onIaModule = location.pathname === "/ia" || location.pathname.startsWith("/ia/");
  const coach = onIaModule ? null : coachContentFor(location.pathname);

  useEffect(() => {
    setQuery(params.get("q") || "");
  }, [params]);

  function onSearch(event) {
    const value = event.target.value;
    setQuery(value);
    const next = value.trim() ? `/marches?q=${encodeURIComponent(value.trim())}` : "/marches";
    navigate(next);
  }

  function onLogout() {
    logout();
    navigate("/login");
  }

  const initials = (user?.username || "?").slice(0, 2).toUpperCase();
  const LEVEL_LABELS = {
    debutant: t("Trader Débutant"),
    intermediaire: t("Trader Intermédiaire"),
    pro: t("Trader Pro"),
  };
  const roleLabel = user?.role === "admin" ? t("Admin") : LEVEL_LABELS[user?.level] || t("Trader");
  const groups = NAV.map((group) => ({
    ...group,
    items: group.items.filter((item) => item.to !== "/administration" || user?.role === "admin"),
  })).filter((group) => group.items.length > 0);

  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="brand shell-brand">
          <span className="brand-mark" aria-hidden="true">
            <svg viewBox="0 0 24 24" width="18" height="18">
              <rect x="3" y="10" width="3" height="8" rx="1" fill="currentColor" />
              <rect x="10.5" y="6" width="3" height="12" rx="1" fill="currentColor" />
              <rect x="18" y="3" width="3" height="15" rx="1" fill="currentColor" />
            </svg>
          </span>
          <span className="brand-name">TradeLab</span>
        </div>

        <nav className="side-nav">
          {groups.map((group) => (
            <div key={group.section || "main"}>
              {group.section && <p className="nav-section">{t(group.section)}</p>}
              {group.items.map((item) => (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.end}
                  data-tour={item.to}
                  className={({ isActive }) => (isActive ? "nav-link active" : "nav-link")}
                >
                  <Icon name={item.icon} />
                  <span>{t(item.label)}</span>
                  {item.badge && <em className="nav-badge">{item.badge}</em>}
                </NavLink>
              ))}
            </div>
          ))}
        </nav>

        <div className="market-status">
          <span className={market.isOpen ? "dot" : "dot dot-closed"} />
          <div>
            <strong>{market.isOpen ? t("Marché ouvert") : t("Marché fermé")}</strong>
            <p>{market.isOpen ? t("Fermeture 14h30") : t("Ouverture 9h00 (lun.-ven.)")}</p>
          </div>
        </div>
      </aside>

      <div className="shell-main">
        <header className="topbar">
          <label className="search" data-tour="search">
            <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true">
              <circle cx="11" cy="11" r="7" fill="none" stroke="currentColor" strokeWidth="1.8" />
              <path d="M16 16l5 5" stroke="currentColor" strokeWidth="1.8" />
            </svg>
            <input
              value={query}
              onChange={onSearch}
              placeholder={t("Rechercher un actif, une actualité...")}
            />
            {query && (
              <button type="button" className="search-clear" onClick={() => onSearch({ target: { value: "" } })}>
                ×
              </button>
            )}
          </label>

          <div className="top-actions">
            <span className="index-pill">{t("TUNINDEX +0,82 %")}</span>
            <LanguageSwitcher />
            <button
              type="button"
              className="ia-guide-toggle app-guide-toggle"
              aria-pressed={guideOn}
              onClick={() => setGuideEnabled(!guideOn)}
              title={t("Affiche ou masque les cartes d'aide et les pastilles « ? » sur toute la plateforme")}
            >
              {t("Guide")} : {guideOn ? "on" : "off"}
            </button>
            <button
              type="button"
              className="icon-btn"
              aria-label={theme === "light" ? t("Passer en mode sombre") : t("Passer en mode clair")}
              title={theme === "light" ? t("Mode sombre") : t("Mode clair")}
              onClick={basculer}
            >
              {theme === "light" ? (
                <svg viewBox="0 0 24 24" width="18" height="18">
                  <path d="M20 14.5A8 8 0 0 1 9.5 4 8 8 0 1 0 20 14.5z" fill="none" stroke="currentColor" strokeWidth="1.8" />
                </svg>
              ) : (
                <svg viewBox="0 0 24 24" width="18" height="18">
                  <circle cx="12" cy="12" r="4" fill="none" stroke="currentColor" strokeWidth="1.8" />
                  <path
                    d="M12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.5 1.5M17.5 17.5L19 19M5 19l1.5-1.5M17.5 6.5L19 5"
                    stroke="currentColor"
                    strokeWidth="1.8"
                    strokeLinecap="round"
                  />
                </svg>
              )}
            </button>
            <button
              type="button"
              className="icon-btn"
              aria-label={t("Notifications")}
              onClick={() => setMenu(menu === "bell" ? null : "bell")}
            >
              <svg viewBox="0 0 24 24" width="18" height="18">
                <path d="M6 9a6 6 0 1 1 12 0c0 5 2 6 2 6H4s2-1 2-6z" fill="none" stroke="currentColor" strokeWidth="1.8" />
                <path d="M10 18a2 2 0 0 0 4 0" fill="none" stroke="currentColor" strokeWidth="1.8" />
              </svg>
            </button>
            <button
              type="button"
              className="user-chip"
              data-tour="user"
              onClick={() => setMenu(menu === "user" ? null : "user")}
            >
              <span className="avatar">{initials}</span>
              <span>
                <strong>{user.username}</strong>
                <em>{roleLabel}</em>
              </span>
            </button>
            {menu === "bell" && <p className="pop pop-bell">{t("Aucune notification pour le moment.")}</p>}
            {menu === "user" && (
              <div className="pop pop-user">
                <p>{user.email}</p>
                <button type="button" onClick={onLogout}>
                  {t("Se déconnecter")}
                </button>
              </div>
            )}
          </div>
        </header>
        <div className="shell-content">
          <Outlet />
        </div>
        {user.role !== "admin" && user.level && !user.guide_seen_at && <GuideTour />}
      </div>
      {/* Fil d'actualités en direct : pop-ups + panneau, visible sur toutes les pages. */}
      <NewsFeed />
      {/* Assistant conversationnel : bulle flottante, perimetre app + finance,
          distincte du guide AppCoach (astuces pre-ecrites). */}
      <AssistantWidget />
      {/* Guide débutant : carte d'aide contextuelle, pilotée par la page courante
          (contenu, définitions et accent changent automatiquement). */}
      {coach && guideOn && (
        <AppCoach
          page={coach.page}
          title={t(coach.title)}
          accent={coach.accent}
          points={coach.points}
          defs={coach.defs}
          fact={coach.fact}
        />
      )}
    </div>
  );
}
