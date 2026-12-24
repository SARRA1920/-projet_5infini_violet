import AiCoach from "./AiCoach.jsx";

/* Guide débutant pour TOUTE l'application : la même carte que le module IA
   (déplaçable par la barre de titre, redimensionnable par le coin bas-droit,
   repliable en pastille « ? », état mémorisé par page).

   Deux différences avec AiCoach :
   - les clés de mémorisation sont préfixées « app- » : la position choisie
     sur la page Trading n'écrase pas celle d'une page du module IA ;
   - le prop `defs` alimente les cartes « Les mots de la page » — les
     définitions des termes techniques affichés sur la page courante.

   Le toggle « Guide débutant » est partagé avec le module IA (une seule
   préférence, mémorisée dans localStorage : iaGuide.enabled). */
export default function AppCoach({ page, title, accent = "cyan", points = [], defs, fact }) {
  return (
    <AiCoach
      page={`app-${page}`}
      title={title}
      accent={accent}
      points={points}
      defs={defs}
      fact={fact}
    />
  );
}
