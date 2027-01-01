import React from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import App from "./App.jsx";
import { AuthProvider } from "./context/AuthContext.jsx";
import { I18nProvider } from "./context/I18nContext.jsx";
import { enregistrerDictionnaires } from "./services/i18nStore.js";
import { LANG_DICTIONARIES } from "./locales/index.js";
import "./App.css";
import "./shell.css";
import "./pages/admin/admin.css";

// Dictionnaires enregistrés avant le premier rendu : la première page s'affiche
// déjà dans la bonne langue (mémorisée dans localStorage ou détectée).
enregistrerDictionnaires(LANG_DICTIONARIES);

createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <BrowserRouter>
      <AuthProvider>
        <I18nProvider>
          <App />
        </I18nProvider>
      </AuthProvider>
    </BrowserRouter>
  </React.StrictMode>
);
