import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Cible du proxy : conteneur Docker par défaut, URL locale pour développer hors Docker.
const backend = process.env.BACKEND_URL || "http://backend:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    host: "0.0.0.0",
    port: 3000,
    watch: {
      usePolling: true,
    },
    proxy: {
      "/api": { target: backend, changeOrigin: true },
      "/health": { target: backend, changeOrigin: true },
      "/auth": { target: backend, changeOrigin: true },
      "/quotes": { target: backend, changeOrigin: true },
      "/assistant": { target: backend, changeOrigin: true },
      "^/trading/": { target: backend, changeOrigin: true },
      "^/admin/": { target: backend, changeOrigin: true },
      "^/analysis/": { target: backend, changeOrigin: true },
      "^/stress/": { target: backend, changeOrigin: true },
      // Seulement les routes d'API : /formation/niveau, /formation/salle/... et
      // /formation/theme/... sont des pages React.
      "^/formation/(placement|rooms|runs|guide|progress|leaderboard|themes)": { target: backend, changeOrigin: true },
      "^/salles-de-jeu/(events|event-runs|strategies|strategy-runs|active|ai|ai-runs|classement)": { target: backend, changeOrigin: true },
      "^/salles-de-jeu/multijoueur/rooms/[0-9]+/ws": { target: backend.replace("http://", "ws://"), ws: true, changeOrigin: true },
      "^/salles-de-jeu/multijoueur": { target: backend, changeOrigin: true },
    },
  },
});
