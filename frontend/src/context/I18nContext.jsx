import { createContext, useContext, useEffect, useState } from "react";
import { getLangue, setLangue, subscribe, t as traduire } from "../services/i18nStore.js";

// Contexte React au-dessus du magasin hors-React (i18nStore) : les composants
// utilisent useI18n() → { t, langue, setLangue } et se re-rendent quand la
// langue change. t() reste utilisable directement dans les modules non-React
// (api.js, format.js) via services/i18nStore.
const I18nContext = createContext(null);

export function I18nProvider({ children }) {
  const [langue, majLangue] = useState(getLangue);

  useEffect(() => subscribe(majLangue), []);

  const value = {
    langue,
    setLangue,
    t: traduire,
  };
  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

export function useI18n() {
  return useContext(I18nContext);
}
