# Architecture — TradingBot

## Tâche à réaliser

Définir une architecture modulaire pour un programme Python 3.12 qui s’exécute une fois par cycle planifié, se connecte à Interactive Brokers (IBKR), récupère les données nécessaires, évalue les stratégies configurées, gère les positions et ordres d’options sur compte de paper trading, récupère le portefeuille courant, puis termine proprement son exécution.

Le document décrit les responsabilités et les échanges entre composants. Il ne constitue pas une implémentation et n’ajoute aucune règle de stratégie qui ne figure pas dans `PRODUCT.md`.

## Principes d’architecture

- Garder la logique métier indépendante du client IBKR autant que possible.
- Isoler la connexion réseau IBKR dans un composant dédié et utiliser un thread distinct pour son traitement asynchrone.
- Utiliser IBKR comme source du portefeuille courant; ne maintenir aucune copie persistante locale du portefeuille.
- Utiliser pour la recherche les données gratuites retardées ou historiques, sans demander de snapshot individuel d’action ou d’ETF.
- Maintenir les stratégies séparées et attribuer chaque signal, ordre et position à sa stratégie.
- Arrêter le processus une fois le cycle terminé, après avoir fermé proprement la connexion.
- Ne pas intégrer de dépendance ou de service supplémentaire sans besoin établi.

## Vue d’ensemble des composants

### Application / orchestrateur

L’orchestrateur dirige un cycle complet : charge la configuration, démarre le client IBKR, attend la connexion et les données requises, récupère l’état courant du compte, demande l’évaluation des positions existantes et des nouvelles entrées, coordonne les ordres, puis arrête les composants. Il ne contient pas les règles détaillées des stratégies.

### Client IBKR (`TradeApp`)

`TradeApp` hérite de `EClient` et `EWrapper`. Son instance et sa boucle de traitement réseau s’exécutent dans un thread dédié, distinct du thread d’orchestration. Les callbacks de `EWrapper` y reçoivent les réponses et événements IBKR; ils doivent les transformer en messages ou résultats utilisables par l’application sans exécuter de logique métier longue dans les callbacks.

Les demandes à IBKR et les réponses asynchrones doivent être corrélées par identifiants de requête. L’orchestrateur attend des résultats avec des limites de temps et traite explicitement les erreurs, déconnexions et réponses manquantes. Les données collectées sont exposées par une interface de courtage afin que les stratégies n’aient pas à dépendre directement de `EClient` ou `EWrapper`.

Les appels de commande destinés au client IBKR doivent être coordonnés avec le thread réseau via une file de commandes ou un mécanisme équivalent documenté au moment de l’implémentation. Les callbacks transmettent les réponses aux composants concernés sans exécuter de logique métier.

### Fournisseur de données de marché

Ce composant demande les données de sous-jacents nécessaires aux stratégies et présente des objets de données normalisés au domaine. La recherche repose uniquement sur des données gratuites retardées (généralement de 15 à 20 minutes) ou historiques, notamment les données non consolidées Cboe One, Cboe One Summary/Plus et IEX pour les actions et ETF américains. Les données historiques alimentent notamment RSI, moyennes mobiles et volume. Aucun snapshot individuel d’action ou d’ETF n’est demandé, y compris pour vérifier un prix avant l’ordre.

La recherche porte sur les actions américaines et les ETF concernés par les stratégies. Les cotations d’options ne servent pas au scan des sous-jacents. Les cotations nécessaires pour fixer le ask des ordres sont demandées seulement pour les contrats candidats; les données d’état et de P&L sont demandées pour les contrats détenus et ordres existants, selon les capacités et coûts du compte IBKR.

### Registre des stratégies

Chaque stratégie est un composant indépendant qui reçoit les données normalisées, l’état des positions qui lui sont attribuées et les informations de marché nécessaires. Elle produit des signaux structurés (entrée, maintien ou sortie) avec une justification et une référence à la stratégie. Le registre exécute les stratégies configurées et agrège leurs signaux sans transformer les préférences de régime en conditions d’activation.

Dip Collector demeure désactivé ou non exécutable tant que ses règles complètes ne sont pas fournies. Aucun comportement de cette stratégie ne doit être inventé.

### Gestionnaire d’ordres

Ce composant transforme les signaux autorisés en contrats et ordres IBKR, suit les accusés de réception, exécutions, annulations et états intermédiaires, puis met à jour l’état du portefeuille. Il route systématiquement les options admissibles sur des marchés américains avec IBKR SMART. Les achats sont des ordres limit dont le prix est fixé au ask observé lors de l’envoi, avec l’algo Adaptive en priorité Patient, time in force GTC et outside regular trading hours activé. Adaptive peut chercher un meilleur prix, mais ne doit pas dépasser le prix limite au ask. Les ventes de sortie restent limit autour du midpoint, avec SMART et GTC. Le compte est IBKR Canada Pro, de type cash sans marge, avec tarification Tiered.

À chaque cycle, après les sorties, le gestionnaire examine les ordres d’achat limit GTC de la veille. Il confirme auprès d’IBKR la quantité déjà exécutée et l’état de l’ordre. Seulement si IBKR confirme une quantité restante non exécutée, il annule ou remplace l’ordre et soumet cette quantité en market avant de scanner de nouveaux signaux. Cette reprise conserve la quantité validée et dimensionnée la veille, sans réévaluer les critères ni redimensionner selon le plafond de 2 % du nouveau cycle; elle vérifie toutefois le cash disponible et n’envoie pas un ordre qui rendrait le solde USD négatif. En cas d’état ou d’exécution non confirmé, aucun remplacement n’est envoyé. Il ne doit jamais renvoyer une quantité déjà exécutée.

Après l’envoi de tous les achats du cycle et la confirmation de leur prise en charge par IBKR, l’orchestrateur termine le cycle sans attendre les exécutions. Il relit l’état courant auprès d’IBKR au prochain démarrage.

Les décisions de sortie s’appliquent aux positions et jambes concernées selon les règles de stratégie. Pour les seuils de P&L, l’application lit le P&L non réalisé en pourcentage fourni par IBKR et le compare au seuil décrit dans `PRODUCT.md`; elle ne recalcule pas elle-même ce pourcentage.

Pour chaque nouvelle entrée issue du scan du jour, le gestionnaire utilise le solde de trésorerie USD disponible confirmé par IBKR. Le coût maximal alloué à cet achat est de 2 % de ce solde. Il choisit le plus grand nombre entier de contrats dont le coût total de l’ordre ou de la structure multi-jambes reste dans ce budget et tient compte des fonds réservés par les ordres ouverts. Aucun calcul fondé sur un budget de risque ou une perte maximale par contrat n’est effectué. Si le solde, le coût nécessaire ou les données permettant de le confirmer sont indisponibles ou invalides, aucun ordre d’entrée n’est envoyé. Si le budget ne couvre aucun contrat ou structure complète, le signal est ignoré, un message d’erreur est journalisé et le cycle se termine pour la journée. Le solde de trésorerie USD ne doit jamais devenir négatif.

### Portefeuille et ordres IBKR

Aucune copie locale persistante du portefeuille n’est conservée. À chaque démarrage, l’application récupère auprès d’IBKR les positions, ordres ouverts, exécutions et solde de trésorerie USD disponible nécessaires. Elle attend la confirmation de fin de ces réponses avant de prendre des décisions; si les données sont incomplètes, les nouvelles entrées dépendantes sont suspendues.

IBKR fournit les contrats et quantités courants, mais l’attribution à une stratégie peut être ambiguë, notamment si plusieurs stratégies détiennent le même contrat ou si les jambes d’un spread sont exécutées séparément. Le bot ne doit pas inventer cette attribution; le traitement automatique de ces cas reste à définir.

### Configuration et journalisation

La configuration non secrète (mode paper, paramètres de connexion, limites de temps) est séparée des règles métier. Les secrets de connexion sont fournis par l’environnement de déploiement ou un mécanisme local adapté, jamais inscrits dans le dépôt.

La journalisation permet de relier un cycle, une stratégie, un signal, une requête IBKR, un ordre et une position. Elle conserve les erreurs et décisions nécessaires à l’audit du comportement. Les résultats de backtest mentionnés dans le Product ne sont pas utilisés par l’application.

## Cycle d’exécution

1. Le lanceur démarre le processus au moment planifié par le système d’exploitation.
2. L’orchestrateur charge la configuration et prépare un identifiant de cycle.
3. Il démarre `TradeApp` dans son thread dédié, établit la connexion IBKR et attend la confirmation de connexion.
4. Il récupère auprès d’IBKR les positions, ordres, exécutions et le solde de trésorerie USD disponible, et attend la confirmation de toutes les réponses.
5. Il évalue d’abord les sorties admissibles des positions ouvertes et soumet ces ordres en priorité afin de libérer les fonds nécessaires.
6. Il confirme l’état des achats limit GTC de la veille auprès d’IBKR et soumet au marché toute quantité restante non exécutée, sans réévaluer le signal de la veille.
7. Il confirme auprès d’IBKR l’état actualisé des ordres et des fonds disponibles, puis demande les données de sous-jacents requises, évalue les signaux d’entrée et calcule la taille selon le plafond de coût de 2 %.
8. Le gestionnaire d’ordres soumet les nouvelles entrées autorisées en limit au ask avec Adaptive Patient et confirme leur prise en charge par IBKR.
9. Après confirmation de prise en charge des achats transmis, l’orchestrateur termine les requêtes en attente, déconnecte IBKR et arrête le thread réseau sans attendre les exécutions.
10. Le processus quitte avec un statut qui distingue une exécution réussie d’un cycle incomplet ou en erreur.

Après une panne suivant la soumission d’un ordre, le cycle suivant recommence comme une nouvelle journée, sans reprendre d’état local du cycle précédent. Il récupère toutefois l’état courant des ordres et positions depuis IBKR avant toute nouvelle décision.

## Gestion des problèmes de connexion IBKR

- À l’ouverture de la connexion, effectuer un nombre limité de nouvelles tentatives avec un délai croissant entre les tentatives. Le nombre maximal et les délais exacts restent à définir.
- Si la connexion ne peut pas être établie après ces tentatives, ne soumettre aucun ordre, journaliser l’échec et terminer le cycle avec un statut d’erreur.
- Si la connexion est perdue pendant le cycle, arrêter toute nouvelle action de marché et terminer le cycle en journalisant l’incident. Le prochain lancement repart comme une nouvelle journée et ne restaure aucun état local du cycle interrompu.
- Une réponse IBKR absente, incomplète ou non confirmée ne signifie jamais que le portefeuille ou les ordres sont vides. Attendre la confirmation de fin de requête; en cas d’échec, suspendre les actions dépendantes et terminer le cycle en erreur.
- Le solde de trésorerie USD disponible est relu auprès d’IBKR avant le dimensionnement des entrées. Si aucune liquidité utilisable ne reste, le cycle se termine en erreur avec un message explicite; aucun ordre ne doit rendre ce solde négatif.
- Les sorties admissibles sont traitées avant la recherche des nouvelles entrées. Les fonds réservés par des ordres ouverts sont exclus des fonds disponibles pour dimensionner un nouvel ordre; un ordre qui ne peut pas être couvert par les fonds disponibles est refusé.
- Après les sorties, un achat limite GTC de la veille ne peut être soumis au marché que si IBKR confirme son exécution partielle ou nulle; seule la quantité restante est soumise.
- La quantité d’entrée est réduite au plus grand nombre entier de contrats dont le coût respecte le plafond de 2 % du cash USD disponible. Si aucun contrat ou structure ne peut être financé, le signal est ignoré, aucune autre recherche ni entrée n’est effectuée ce jour-là, et le processus se termine après journalisation.

## Planification et durée de vie

Le programme est conçu pour une exécution ponctuelle par cycle, puis une fermeture, plutôt que pour un processus résident qui consomme des ressources toute la journée. La planification elle-même relève du système d’exploitation (par exemple un ordonnanceur Debian); le processus applicatif effectue un seul cycle et ne contient pas de boucle de surveillance permanente.

Le cycle est lancé chaque jour à **14 h 45**, heure de New York (`America/New_York`), y compris lorsque le marché est fermé. Le scan hors séance est intentionnel afin de pouvoir profiter des transactions hors marché. L’ordonnanceur doit donc déclencher le programme tous les jours, et non uniquement les jours d’ouverture du marché.

Le portefeuille n’est pas sauvegardé localement; il est relu depuis IBKR à chaque cycle.

## Frontières de responsabilité

- Les stratégies décident si leurs critères sont satisfaits; le gestionnaire d’ordres s’occupe de la traduction en actions IBKR et du suivi d’exécution.
- `TradeApp` gère le protocole IBKR et les callbacks; l’orchestrateur gère le cycle et les délais.
- IBKR fournit les positions et ordres courants; le processus ne conserve pas de copie locale persistante du portefeuille.
- Le dimensionnement des nouveaux achats plafonne leur coût à 2 % du solde de trésorerie USD disponible; il ne repose pas sur un calcul de risque ou de perte maximale.
- Le cycle quotidien traite les sorties avant de scanner le marché pour de nouvelles entrées.
- Les achats d’options utilisent SMART, limit au ask, Adaptive Patient et GTC; les achats de la veille restés partiellement ou non exécutés sont convertis en market pour leur quantité restante au cycle suivant, sans réévaluer le signal.
- La planification déclenche le processus; le processus ne reste pas actif entre deux cycles.

## Points à confirmer avant implémentation

- Définir la durée de conservation de l’historique des ordres et signaux.
- Confirmer comment attribuer à une stratégie les positions et exécutions IBKR après redémarrage, en particulier pour les spreads à plusieurs jambes.
- Compléter Dip Collector avant de l’inclure dans les stratégies exécutables.
- Vérifier les capacités de données, de P&L et les barèmes de commission du compte IBKR utilisé.
