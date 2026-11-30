import { useCallback, useEffect, useState } from "react";

// Thème de l'application : "dark" (par défaut) ou "light".
// Le choix est gardé dans le navigateur (localStorage) ; aucune donnée n'est envoyée au serveur.
const CLE = "tradelab_theme";

function themeEnregistre() {
  try {
    return localStorage.getItem(CLE) === "light" ? "light" : "dark";
  } catch {
    return "dark";
  }
}

export default function useTheme() {
  const [theme, setTheme] = useState(themeEnregistre);

  // Le thème clair ne s'applique qu'à l'application (pas aux pages de connexion) :
  // on retire l'attribut quand on quitte la coque principale.
  useEffect(() => {
    const racine = document.documentElement;
    if (theme === "light") racine.setAttribute("data-theme", "light");
    else racine.removeAttribute("data-theme");
    return () => racine.removeAttribute("data-theme");
  }, [theme]);

  const basculer = useCallback(() => {
    setTheme((actuel) => {
      const suivant = actuel === "light" ? "dark" : "light";
      try {
        localStorage.setItem(CLE, suivant);
      } catch {
        // stockage indisponible : le thème reste valable pour la session
      }
      return suivant;
    });
  }, []);

  return { theme, basculer };
}
