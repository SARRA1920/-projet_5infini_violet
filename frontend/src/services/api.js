const TOKEN_KEY = "access_token";
const REFRESH_KEY = "refresh_token";

// Traduction des messages réseau et des détails d'erreur renvoyés par le backend.
import { t } from "./i18nStore.js";

export function getToken() {
  return localStorage.getItem(TOKEN_KEY) || sessionStorage.getItem(TOKEN_KEY);
}

export function getRefreshToken() {
  return (
    localStorage.getItem(REFRESH_KEY) || sessionStorage.getItem(REFRESH_KEY)
  );
}

// Vrai si la session a été ouverte avec « se souvenir de moi » (stockage durable).
function isRemembered() {
  return (
    localStorage.getItem(REFRESH_KEY) !== null ||
    localStorage.getItem(TOKEN_KEY) !== null
  );
}

export function setTokens(accessToken, refreshToken, remember = true) {
  clearToken();
  const store = remember ? localStorage : sessionStorage;
  store.setItem(TOKEN_KEY, accessToken);
  store.setItem(REFRESH_KEY, refreshToken);
}

export function clearToken() {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(REFRESH_KEY);
  sessionStorage.removeItem(TOKEN_KEY);
  sessionStorage.removeItem(REFRESH_KEY);
}

function errorMessage(data) {
  const detail = data?.detail;
  if (typeof detail === "string") return t(detail);
  if (Array.isArray(detail) && detail.length > 0) {
    return detail.map((item) => item.msg).join(" ");
  }
  return t("Requête refusée");
}

// Un seul renouvellement à la fois : les requêtes qui reçoivent un 401 en même
// temps attendent le même résultat. Indispensable avec la rotation, car un
// refresh token ne peut servir qu'une fois.
let refreshPromise = null;

function refreshTokens() {
  if (!refreshPromise) {
    refreshPromise = (async () => {
      const refreshToken = getRefreshToken();
      if (!refreshToken) throw new Error(t("Pas de refresh token"));

      const response = await fetch("/auth/refresh", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ refresh_token: refreshToken }),
      });
      if (!response.ok) throw new Error(t("Renouvellement refusé"));

      const data = await response.json();
      setTokens(data.access_token, data.refresh_token, isRemembered());
    })().finally(() => {
      refreshPromise = null;
    });
  }
  return refreshPromise;
}

function forceLogout() {
  clearToken();
  window.dispatchEvent(new Event("auth:logout"));
}

export async function api(path, options = {}, alreadyRetried = false) {
  const headers = { ...(options.headers || {}) };
  if (options.body) headers["Content-Type"] = "application/json";
  const token = getToken();
  if (token) headers.Authorization = `Bearer ${token}`;

  let response;
  try {
    response = await fetch(path, { ...options, headers });
  } catch {
    throw new Error(t("Backend injoignable"));
  }

  // 401 sur une route protégée : on tente un renouvellement puis on rejoue la requête.
  // Les routes de connexion/renouvellement renvoient 401 pour de mauvais identifiants :
  // pas de renouvellement pour elles.
  const isAuthRoute =
    path.startsWith("/auth/login") || path.startsWith("/auth/refresh");
  if (
    response.status === 401 &&
    !alreadyRetried &&
    !isAuthRoute &&
    getRefreshToken()
  ) {
    try {
      await refreshTokens();
    } catch {
      forceLogout();
      throw new Error(t("Session expirée, reconnectez-vous"));
    }
    return api(path, options, true);
  }

  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(errorMessage(data));
  return data;
}
