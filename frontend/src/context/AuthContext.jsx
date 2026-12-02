import { createContext, useContext, useEffect, useState } from "react";
import {
  api,
  clearToken,
  getRefreshToken,
  getToken,
  setTokens,
} from "../services/api.js";

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    if (!getToken() && !getRefreshToken()) {
      setReady(true);
      return;
    }
    api("/auth/me")
      .then(setUser)
      .catch(() => {
        clearToken();
        setUser(null);
      })
      .finally(() => setReady(true));
  }, []);

  // Déconnexion forcée : api.js l'envoie quand le renouvellement échoue
  // (refresh token expiré, révoqué ou réutilisé).
  useEffect(() => {
    const onForcedLogout = () => setUser(null);
    window.addEventListener("auth:logout", onForcedLogout);
    return () => window.removeEventListener("auth:logout", onForcedLogout);
  }, []);

  async function login(email, password, remember = true) {
    const data = await api("/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    });
    setTokens(data.access_token, data.refresh_token, remember);
    const me = await api("/auth/me");
    setUser(me);
  }

  async function register(email, username, password) {
    await api("/auth/register", {
      method: "POST",
      body: JSON.stringify({ email, username, password }),
    });
    await login(email, password);
  }

  async function refreshUser() {
    const me = await api("/auth/me");
    setUser(me);
  }

  function logout() {
    clearToken();
    setUser(null);
  }

  return (
    <AuthContext.Provider
      value={{ user, ready, login, register, logout, refreshUser }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  return useContext(AuthContext);
}
