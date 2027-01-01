/* Contenus du « Guide débutant » pour toute l'application (hors module IA,
   qui a ses propres cartes). Chaque entrée alimente la carte AppCoach :
   - points : comment utiliser la page (paires [terme, explication]) ;
   - defs   : définitions des mots techniques affichés sur la page ;
   - fact   : une anecdote pédagogique (facultative).

   Les chemins sont testés par préfixe, du plus précis au plus général. */

const CONTENT = [
  {
    match: "/actuariat/risque",
    page: "actu-risque",
    title: "Comprendre Risk Analytics",
    accent: "cyan",
    points: [
      ["Trois méthodes de VaR", "historique, paramétrique (loi normale) et Monte Carlo : trois façons de calculer le même risque — la grille « toutes les combinaisons » les compare."],
      ["Le panier libre", "sans toucher à ton portefeuille, construis un panier avec des poids pour tester des allocations hypothétiques."],
      ["Le backtesting", "on compte les jours où la perte a dépassé la VaR (les « exceptions ») : le test de Kupiec dit si ton VaR est honnête ou trop optimiste."],
      ["La matrice de corrélation", "des actifs peu corrélés se lissent mutuellement : c'est toute la base de la diversification."],
    ],
    defs: [
      ["VaR paramétrique", "on suppose les rendements normaux (courbe en cloche) et on calcule la VaR par formule : rapide, mais la vraie vie a des queues plus épaisses."],
      ["Monte Carlo", "des milliers de scénarios aléatoires sont simulés selon les corrélations observées, puis on lit la distribution des pertes obtenues."],
      ["Test de Kupiec", "il compare le nombre d'exceptions observées au nombre attendu : si la p-valeur < 5 %, la VaR est mal calibrée."],
    ],
    fact: "Les banques doivent backtester leurs VaR depuis l'accord de Bâle de 1996 : trop d'exceptions observées = plus de capital réglementaire exigé.",
  },
  {
    match: "/actuariat/stochastique",
    page: "actu-stochastique",
    title: "Comprendre les modèles stochastiques",
    accent: "cyan",
    points: [
      ["Quatre modèles", "GBM pour les actions, Vasicek / CIR / Hull-White pour les taux : chacun a son caractère (positivité, retour à la moyenne)."],
      ["La calibration", "« Calibrer sur une série historique » estime automatiquement les paramètres (dérive, volatilité…) par maximum de vraisemblance."],
      ["Les trajectoires", "le graphe en éventail montre des milliers de futurs possibles ; les quantiles p05 / p50 / p95 résument la distribution à l'horizon."],
      ["La sensibilité", "la dernière carte fait varier la volatilité : regarde comment la dispersion des scénarios explose."],
    ],
    defs: [
      ["GBM", "mouvement brownien géométrique : le modèle de base des cours de bourse — une tendance μ, un bruit σ, et un prix toujours positif."],
      ["Retour à la moyenne", "le taux est attiré vers un niveau long terme b avec une force a : plus il s'en écarte, plus il est ramené, comme un ressort (Vasicek, CIR)."],
      ["Condition de Feller", "2ab ≥ σ² : si elle est respectée, le modèle CIR ne produit jamais de taux négatifs."],
      ["P(r < 0)", "la probabilité que le taux devienne négatif : nulle pour CIR sous Feller, mais positive pour Vasicek — sa limite la plus connue."],
    ],
    fact: "Le modèle de Vasicek (1977) permettait des taux négatifs, considéré alors comme un défaut théorique… jusqu'à ce que l'Europe en connaisse réellement en 2014.",
  },
  {
    match: "/actuariat/obligations",
    page: "actu-obligations",
    title: "Comprendre les obligations",
    accent: "cyan",
    points: [
      ["Le prix d'une obligation", "c'est la somme de ses flux futurs actualisés : chaque coupon et le remboursement, ramenés à leur valeur d'aujourd'hui."],
      ["YTM ou prix", "tu entres le rendement, la page calcule le prix — ou l'inverse. La courbe « relation prix-rendement » montre qu'ils évoluent en sens inverse."],
      ["Duration et convexité", "la duration mesure la sensibilité aux taux ; la convexité corrige l'approximation pour les grands mouvements. La DV01 l'exprime par point de base."],
      ["Les scénarios de courbe", "hausse/baisse parallèle, pentification, aplatissement, papillon : dans la réalité, la courbe des taux ne bouge jamais d'un seul bloc."],
    ],
    defs: [
      ["YTM", "rendement actuariel : le taux unique qui égalise le prix payé et l'ensemble des flux futurs — le « rendement » de l'obligation."],
      ["Duration de Macaulay", "le délai moyen pondéré où l'argent revient : elle résume le risque de taux de l'obligation."],
      ["Coupon couru", "la part du prochain coupon déjà « gagnée » par le vendeur : prix plein = prix pied de coupon + coupon couru."],
      ["Point de base (pb)", "0,01 % — l'unité des professionnels pour les taux (« la courbe a monté de 25 pb »)."],
    ],
    fact: "La « convexité » porte bien son nom : la relation prix-rendement est une courbe, pas une droite — les hausses de taux font un peu moins mal que la duration ne le prédit.",
  },
  {
    match: "/actuariat/optimisation",
    page: "actu-optimisation",
    title: "Comprendre l'optimisation",
    accent: "cyan",
    points: [
      ["L'idée de Markowitz", "ne pas chercher l'actif le plus rentable, mais la COMBINAISON d'actifs qui donne le meilleur rendement pour un niveau de risque donné."],
      ["La frontière efficiente", "la courbe montre tous les portefeuilles « efficients » ; le point Sharpe maximal est le mieux payé par unité de risque."],
      ["Les contraintes", "poids maximal par actif, vente à découvert permise ou non, rendement cible : le monde réel encadre la théorie."],
      ["Le rééquilibrage", "le tableau compare ton allocation actuelle à l'allocation optimale — indicatif : aucun ordre n'est passé."],
    ],
    defs: [
      ["Frontière efficiente", "l'ensemble des portefeuilles offrant le rendement espéré maximal pour chaque niveau de risque."],
      ["Ratio de Sharpe", "(rendement − taux sans risque) / volatilité : le « salaire » du risque pris. Le portefeuille optimal le maximise."],
      ["Variance minimale", "le portefeuille le moins secoué possible : il vise le risque le plus bas, rendement mis de côté."],
      ["Vente à découvert", "vendre un actif qu'on ne détient pas, en pariant sur sa baisse : autorisée ici en simulation, risquée en réel."],
    ],
    fact: "Harry Markowitz a publié la théorie moderne du portefeuille en 1952, à 25 ans — l'un des articles les plus cités de la finance, prix Nobel en 1990.",
  },
  {
    match: "/actuariat/pertes",
    page: "actu-pertes",
    title: "Comprendre les modèles de pertes",
    accent: "cyan",
    points: [
      ["Le modèle collectif", "la perte annuelle S = X₁ + … + X_N : un nombre aléatoire de sinistres (la fréquence) et des coûts aléatoires (la sévérité)."],
      ["Trois sources de données", "tes pertes de marché réelles, des données saisies à la main, ou des données synthétiques : de quoi explorer les concepts."],
      ["L'ajustement", "« Ajuster les lois » essaie Poisson / binomiale négative (fréquence) et Gamma / lognormale / Pareto (sévérité), puis classe les candidats par AIC et test de Kolmogorov-Smirnov."],
      ["Le capital économique", "Capital = VaR 99,5 % à un an − perte moyenne : le coussin qu'une compagnie d'assurance doit détenir pour absorber une « année noire » (esprit Solvabilité II)."],
    ],
    defs: [
      ["Queue épaisse", "une loi qui produit plus d'événements extrêmes que la cloche normale : le propre des catastrophes."],
      ["Franchise / plafond", "la franchise d reste à la charge de l'assuré ; le plafond L borne l'indemnisation : entre les deux, l'assureur paie."],
      ["AIC", "Akaike Information Criterion : un score équilibrant qualité d'ajustement et simplicité — plus bas = meilleur."],
    ],
    fact: "Solvabilité II impose aux assureurs européens un capital pour tenir une perte de niveau 99,5 % à un an : au plus une chance sur 200 de faillite par an.",
  },
  {
    match: "/actuariat/laboratoire",
    page: "actu-laboratoire",
    title: "Comprendre le laboratoire",
    accent: "cyan",
    points: [
      ["Comparer", "empile jusqu'à 6 configurations (VaR historique, Monte Carlo, lognormale…) et « Lancer et comparer » : les résultats arrivent côte à côte."],
      ["La graine", "le même calcul avec la même graine donne exactement le même résultat : c'est la reproductibilité scientifique."],
      ["L'historique", "tes 20 derniers calculs, toutes pages du module confondues : recharge-les ou exporte-les en CSV / JSON."],
      ["Les hypothèses", "chaque résultat affiche sa provenance : un chiffre sans ses hypothèses n'est pas un résultat scientifique."],
    ],
    defs: [
      ["Graine (seed)", "le point de départ du générateur pseudo-aléatoire : figée, elle rend les simulations reproductibles à l'identique."],
      ["Exposition", "sur quoi porte le calcul : ton portefeuille réel, ou un panier d'actifs à poids égaux."],
    ],
    fact: "Le nom « Monte Carlo » vient du casino de la principauté : Ulam et von Neumann (années 1940) ont baptisé la méthode en hommage à la roulette.",
  },
  {
    match: "/actuariat",
    page: "actu-dashboard",
    title: "Comprendre l'actuariat",
    accent: "cyan",
    points: [
      ["Le hub", "ce tableau de bord résume les mesures de risque calculées sur TES portefeuilles : VaR, Expected Shortfall, Sharpe, Sortino, drawdown…"],
      ["Les filtres", "portefeuille, période, niveau de confiance, horizon, taux sans risque : chaque mesure est recalculée selon tes choix."],
      ["La distribution", "l'histogramme des rendements quotidiens : la queue de gauche (les grosses pertes) est exactement ce que la VaR résume en un seul nombre."],
      ["Les facteurs de risque", "le tableau décompose le risque par actif : qui contribue le plus à ton exposition ?"],
    ],
    defs: [
      ["VaR historique", "la perte dépassée 5 jours sur 100 (à 95 %), lue directement sur tes rendements passés — aucune loi statistique supposée."],
      ["Expected Shortfall", "la perte moyenne des pires jours (ceux qui dépassent la VaR) : elle répond « combien, quand ça va vraiment mal ? »."],
      ["Sharpe / Sortino", "rendement excédentaire par unité de risque ; le Sortino ne compte que la volatilité « mauvaise » — les baisses."],
    ],
    fact: "Le ratio de Sharpe et la théorie de Markowitz ont tous deux valu le prix Nobel d'économie 1990 : ce module te fait manipuler des outils primés Nobel.",
  },
  {
    match: "/analyse-fondamentale",
    page: "analyse-fondamentale",
    title: "Comprendre l'analyse fondamentale",
    accent: "violet",
    points: [
      ["Les ratios", "P/E, ROE, rendement du dividende… : ils comparent le cours d'une action à ce que l'entreprise gagne réellement."],
      ["La médiane du secteur", "un ratio ne vaut rien seul : la plateforme le confronte à la médiane des entreprises du même secteur."],
      ["L'historique des revenus", "l'évolution du chiffre d'affaires et du résultat net sur les derniers exercices — la santé de l'entreprise dans la durée."],
      ["Le duel de stratégies", "la carte du bas compare ce qu'auraient donné plusieurs règles d'achat/vente simples sur l'historique du titre."],
    ],
    defs: [
      ["P/E", "cours / bénéfice par action : combien d'années de bénéfices tu paies pour l'action. Bas = plutôt bon marché."],
      ["ROE", "Return On Equity : le bénéfice généré pour 100 dinars de capitaux propres — l'efficacité de la machine à gagner de l'argent."],
      ["Rendement du dividende", "le dividende annuel divisé par le cours : ce que l'action rapporte chaque année, juste pour la détenir."],
      ["Dette / capitaux propres", "le levier : plus il est élevé, plus les gains — et les pertes — sont amplifiés."],
    ],
    fact: "Warren Buffett, figure de l'analyse fondamentale, dit chercher des entreprises « merveilleuses à un prix sensé » — le P/E est sa première loupe.",
  },
  {
    match: "/analyse",
    page: "analyse",
    title: "Comprendre l'analyse technique",
    accent: "violet",
    points: [
      ["Le graphique", "les chandeliers (bougies) comparent l'ouverture, la clôture, le plus haut et le plus bas de chaque séance."],
      ["La tendance", "les deux moyennes mobiles se croisent : quand la courte passe au-dessus de la longue, la tendance devient haussière."],
      ["Le RSI", "un indicateur entre 0 et 100 : au-dessus de 70 le titre est suracheté, en dessous de 30 survendu — le marché peut corriger."],
      ["La période", "3 mois, 6 mois ou 1 an : plus la période est courte, plus les signaux sont nerveux."],
    ],
    defs: [
      ["Moyenne mobile", "le cours moyen sur les n derniers jours : elle lisse le bruit et révèle la direction de fond."],
      ["RSI", "Relative Strength Index : force du titre entre 0 et 100. ≥ 70 = suracheté, ≤ 30 = survendu, entre les deux = neutre."],
      ["Chandelier", "une barre résumant la séance : le corps relie l'ouverture à la clôture, les mèches montrent les extrêmes atteints."],
    ],
    fact: "Moyennes mobiles et RSI sont les indicateurs les plus utilisés au monde — mais aucun n'est magique : ils décrivent le passé, ils ne garantissent pas le futur.",
  },
  {
    match: "/portefeuille",
    page: "portefeuille",
    title: "Comprendre ton portefeuille",
    accent: "green",
    points: [
      ["Les 3 cartes", "cash disponible, valeur des positions et valeur totale — tout est valorisé au dernier cours connu."],
      ["Performance et risque", "volatilité annualisée, VaR 95 %, drawdown maximal : trois mesures complémentaires du risque de TES choix d'investissement."],
      ["Les positions ouvertes", "chaque ligne montre le prix moyen d'achat, le cours actuel et le gain latent (+/-) qui bouge avec le marché."],
      ["L'historique", "tes 50 dernières transactions avec leur gain réalisé — le bénéfice réellement encaissé."],
    ],
    defs: [
      ["Gain latent", "le bénéfice « sur le papier » si tu vendais maintenant : il n'est pas encore définitif."],
      ["Volatilité annualisée", "l'amplitude des variations ramenée à une année : plus elle est haute, plus le voyage est secoué."],
      ["Drawdown maximal", "ta pire chute depuis un sommet : elle mesure le pire moment où acheter haut puis devoir tenir."],
    ],
    fact: "La différence entre gain latent et gain réalisé compte sur les vrais marchés : on n'est imposé que sur ce qui a été effectivement vendu.",
  },
  {
    match: "/trading",
    page: "trading",
    title: "Passer un ordre sereinement",
    accent: "amber",
    points: [
      ["Passer un ordre", "choisis l'actif, le sens (Acheter / Vendre) et la quantité — l'aperçu se met à jour en direct avant validation."],
      ["L'aperçu de l'ordre", "avant de valider, la plateforme calcule le coût, le cash restant et le poids de l'actif dans ton portefeuille."],
      ["Stop loss / Take profit", "deux prix de sécurité : le premier coupe automatiquement la perte au-delà d'un seuil, le second encaisse le gain à ton objectif."],
      ["L'ordre à cours limité", "au lieu d'acheter au prix du marché, tu fixes un prix déclencheur : l'ordre attend que le cours l'atteigne."],
    ],
    defs: [
      ["Ordre au marché", "exécution immédiate au dernier cours connu — simple, mais tu ne choisis pas le prix."],
      ["Stop loss", "vendre automatiquement si le cours tombe sous ton seuil : il limite la perte sans demander de surveillance."],
      ["Take profit", "vendre automatiquement quand le cours atteint ton objectif : il verrouille le gain."],
      ["Prix déclencheur", "le seuil à partir duquel un ordre en attente s'exécute (limite, stop loss ou take profit)."],
    ],
    fact: "Sur les vrais marchés, un ordre au marché peut s'exécuter à un prix légèrement différent de celui affiché (le « slippage ») ; ici, l'exécution se fait au dernier cours connu, sans frais.",
  },
  {
    match: "/marches",
    page: "marches",
    title: "Lire les cotations",
    accent: "cyan",
    points: [
      ["Les tuiles vedettes", "les actifs phares avec leur dernier cours et leur variation ; clique pour ouvrir la fiche complète."],
      ["Le tableau", "toutes les cotations en direct : dernier cours, variation du jour, plus haut / plus bas, volume. Filtre par classe d'actif."],
      ["La recherche", "la barre « Rechercher un actif… » en haut filtre ce tableau : tape un nom ou un symbole (AAPL, BIAT…)."],
    ],
    defs: [
      ["Action", "une part du capital d'une entreprise : son détenteur, l'actionnaire, possède une fraction de l'entreprise."],
      ["Variation", "l'évolution du cours en % depuis la clôture précédente. Verte = hausse, rouge = baisse."],
      ["Volume", "le nombre de titres échangés dans la séance : un fort volume confirme le mouvement du cours."],
    ],
    fact: "Les cours des actifs internationaux viennent d'une source de données externe ; les actions tunisiennes (BVMT) sont importées par lots.",
  },
  {
    match: "/stress-testing",
    page: "stress-testing",
    title: "Comprendre le stress testing",
    accent: "amber",
    points: [
      ["Le principe", "choisis une banque, un scénario de crise (récession, retrait massif de dépôts…) et une sévérité : la plateforme recalcule la santé de la banque après le choc."],
      ["Le verdict", "la banque « tient » si son ratio fonds propres / prêts reste au-dessus du seuil réglementaire de 8 % ; sinon, elle doit se recapitaliser."],
      ["La prévision IA", "un modèle entraîné sur d'autres banques estime le ratio après choc, et SHAP montre quelles hypothèses pèsent le plus dans la prévision."],
      ["Les trois canaux", "les pertes viennent des crédits non remboursés, de l'immobilier et des retraits de dépôts — chacun paramétrable en %."],
    ],
    defs: [
      ["Fonds propres", "le capital « dur » engagé dans la banque : il absorbe les pertes avant que les déposants ne soient inquiétés."],
      ["Ratio réglementaire", "fonds propres / prêts : les régulateurs exigent au moins 8 % — c'est le coussin de sécurité."],
      ["Recapitalisation", "injecter de l'argent frais pour reconstituer les fonds propres après une perte."],
      ["SHAP", "une méthode d'explication : elle attribue à chaque donnée d'entrée sa part dans la prévision du modèle."],
    ],
    fact: "Le stress test n'est pas théorique : depuis la crise de 2008, les grandes banques européennes y sont soumises chaque année par leurs régulateurs.",
  },
  {
    match: "/formation/salle/",
    page: "formation-run",
    title: "Jouer la salle de crise",
    accent: "green",
    points: [
      ["Le déroulé", "chaque « jour » qui passe révèle les nouveaux cours ; tes ordres s'exécutent à la clôture du jour courant, sans frais et sans vente à découvert."],
      ["Le portefeuille virtuel", "100 000 $ fictifs : ce que tu fais ici n'affecte pas ton vrai portefeuille."],
      ["Le chrono", "la salle expire si le temps imparti est écoulé ; termine la partie à temps pour figer un score."],
      ["Le score", "rendement (%) − pire chute (%) / 2 : gagner haut est bien, gagner sans creuser est mieux."],
    ],
    defs: [
      ["Validée", "partie terminée avant la fin du chrono avec au moins 3 points : elle compte pour progresser de niveau."],
      ["Pire chute (drawdown)", "la baisse maximale constatée depuis le plus haut de ta courbe : la profondeur de ta pire blessure pendant la partie."],
    ],
    fact: "Le serveur ne révèle jamais les cours des jours à venir : personne ne peut tricher, même en ouvrant les outils de développement.",
  },
  {
    match: "/formation",
    page: "formation",
    title: "Comprendre la Formation",
    accent: "green",
    points: [
      ["Le but", "rejouer de vraies crises (Covid, Brexit, 2008…) avec 100 000 $ virtuels et un chronomètre : la manière la plus rapide d'apprendre la gestion du risque."],
      ["Les niveaux", "Débutant, Intermédiaire, Pro : les salles plus difficiles se débloquent en validant des salles de ton niveau (au moins 3 points, avant la fin du chrono)."],
      ["Le score", "rendement (%) − pire chute (%) / 2 : il récompense le rendement corrigé du risque pris."],
      ["Les formations thématiques", "deux QCM en bas de page — IA et Actuariat : glossaire, questions, explications détaillées, repassables autant de fois que tu veux."],
    ],
    defs: [
      ["Validée", "salle terminée dans le temps imparti avec au moins le score de validation : elle compte pour passer au niveau suivant."],
      ["Chronomètre", "60 s de préparation + 12 à 20 s par jour de bourse selon le niveau : le temps réel du passage de la crise."],
    ],
    fact: "La crise de 2008 a fait perdre aux actions mondiales près de la moitié de leur valeur — la salle « Crise financière de 2008 » te la fait rejouer jour après jour.",
  },
  {
    match: "/salles-de-jeu",
    page: "salles-de-jeu",
    title: "Choisir ta salle de jeu",
    accent: "amber",
    points: [
      ["Quatre modes", "Trader en crise (une vraie crise tirée au hasard), Stratège du marché (day trading, swing… sur des actions BVMT), Duel contre l'IA (un choc brutal généré par un modèle stochastique) et Traders en direct (contre les autres joueurs)."],
      ["L'entraînement libre", "aucun score enregistré : la salle parfaite pour essayer sans pression."],
      ["Reprendre", "une partie commencée se reprend là où tu l'avais laissée — mais le chrono, lui, n'a pas fait de pause."],
    ],
    defs: [
      ["Day trading", "acheter et vendre dans la même séance, sur de petits mouvements amplifiés par la répétition."],
      ["Swing", "garder une position quelques jours pour attraper une vague complète du marché."],
      ["BVMT", "Bourse des Valeurs Mobilières de Tunis : les actions tunisiennes cotées (SFBT, BIAT…)."],
    ],
    fact: "Le TUNINDEX affiché en haut de l'application est l'indice phare de la BVMT — il regroupe les principales valeurs tunisiennes.",
  },
  {
    match: "/classement",
    page: "classement",
    title: "Lire le classement",
    accent: "amber",
    points: [
      ["Les onglets", "le classement général agrège tout ; les autres onglets détaillent par type de salle : événement, stratégie, IA/choc, temps réel."],
      ["Ton score", "calculé sur tes parties terminées : rendement, pire chute (perte max) et points. Seules les parties finies comptent."],
      ["Ta ligne", "elle est mise en évidence avec « (toi) » ; regarde aussi les « types de salles joués » — ne pratiquer qu'un mode, c'est se couper des autres."],
    ],
    defs: [
      ["Perte max", "ta pire chute (drawdown) en % dans la partie : elle mesure le risque pris, pas seulement le gain."],
      ["Score", "la note synthétique de la partie : le rendement, corrigé par la profondeur de ta pire chute."],
    ],
    fact: "Deux joueurs au même rendement peuvent avoir des scores très différents : celui qui a encaissé des à-coups violents a pris bien plus de risque pour le même résultat.",
  },
  {
    match: "/accueil",
    page: "accueil",
    title: "Bien démarrer sur TradeLab",
    accent: "cyan",
    points: [
      ["Tes indicateurs", "valeur du portefeuille, capital de départ, rendement total et gain réalisé : tout est calculé à partir de tes vraies transactions."],
      ["La courbe", "l'évolution de ta valeur totale (cash + positions) sur la plage choisie : 1 jour, 1 semaine, 1 mois ou 1 an."],
      ["Positions principales", "tes plus grosses lignes avec leur variation — « Voir tout » ouvre le portefeuille complet, « Passer un ordre » ouvre le trading."],
    ],
    defs: [
      ["Rendement total", "le gain (ou la perte) en % depuis le capital de départ."],
      ["Gain réalisé", "le bénéfice déjà encaissé sur les positions vendues — par opposition au gain latent, qui bouge encore avec le marché."],
      ["VaR 95 %", "Value at Risk : la perte dépassée seulement 5 jours sur 100. Un seuil de vigilance, pas une limite dure."],
    ],
    fact: "La Value at Risk est née dans les années 1980 chez JP Morgan : le PDG Dennis Weatherstone voulait chaque jour à 16 h 15 une seule page résumant le risque de toute la banque — le fameux « 4:15 report ».",
  },
];

/* Renvoie le contenu du guide pour un chemin donné (premier préfixe trouvé),
   ou null si la page n'a pas de guide (module IA : cartes dédiées ;
   administration : réservée aux admins). */
export function coachContentFor(pathname) {
  const p = (pathname || "").replace(/\/+$/, "") || "/";
  return CONTENT.find((c) => p === c.match || p.startsWith(`${c.match}/`)) || null;
}
