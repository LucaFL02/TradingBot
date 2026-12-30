# Product — TradingBot

## Résumé

TradingBot est un robot d’options destiné à fonctionner sur un serveur. Il utilise l’API d’Interactive Brokers (IBKR) pour lire des données de marché et, en mode autorisé, envoyer des ordres sur un compte de paper trading. Le produit vise cinq stratégies d’options distinctes pouvant coexister. Les quatre stratégies dont les règles sont définies peuvent être évaluées; Dip Collector reste non exécutable jusqu’à ce que ses règles soient complétées.

Le déploiement préféré est sur Debian, principalement parce que cet environnement est familier au propriétaire du projet. La compatibilité avec d’autres systèmes pourra être envisagée, mais Debian est la cible de référence. Le projet ne doit pas supposer que la vitesse brute d’un système d’exploitation est le critère principal tant que les besoins de latence ne sont pas mesurés.

## Objectifs du produit

- Analyser quotidiennement les données de marché disponibles auprès d’IBKR.
- Analyser uniquement les données du marché qui concernent les actions ou les ETF
- Repérer des occasions selon les règles propres à chaque stratégie.
- Négocier des options, avec un compte de paper trading comme périmètre actuel.
- Limiter la recherche aux actions américaines et négocier uniquement des options américaines cotées sur des marchés américains.
- Effectuer la recherche globale uniquement avec les données gratuites de marché retardées (généralement de 15 à 20 minutes) ou historiques; ne pas demander de snapshots individuels pour les actions ou ETF américains.
- Router systématiquement les ordres d’options par IBKR SMART et utiliser le barème de commission Tiered du compte IBKR Canada Pro.
- Limiter le coût affecté à chaque nouvel achat à 2 % du solde de trésorerie USD disponible dans le compte IBKR.
- Exécuter un cycle ponctuel chaque jour à 14 h 45, heure de New York, puis fermer le programme après l’envoi des ordres.
- Maintenir un solde de trésorerie USD non négatif; si les liquidités disponibles ne permettent pas de négocier, arrêter le cycle avec un message d’erreur explicite.
- Faire fonctionner ensemble les stratégies dont les règles sont complètes afin de diversifier les sources de signaux et les comportements selon le régime de marché.
- Garder une trace des signaux, ordres, positions, sorties et résultats afin de comprendre le comportement du bot.
- Utiliser Pandas pour le traitement des données et Matplotlib pour produire des graphiques de fonctionnement et de résultats, selon les besoins confirmés du projet.
- Réduire autant que possible les coûts de recherche de données auprès de l’API tout en respectant les critères du produit.

## Allocation et taille des positions

Le solde de référence initial du compte de paper trading est de **100 000 USD**. Cette valeur sert de référence de départ seulement : avant de décider d’un achat, le bot récupère auprès d’IBKR le solde de trésorerie USD disponible et utilise la valeur courante.

Chaque nouvel achat est plafonné à **2 % du cash balance USD disponible**. Il s’agit du montant maximal affecté au coût de la transaction, et non d’un budget de risque ou d’un calcul basé sur la perte maximale :

`budget d’achat = cash balance USD disponible × 0,02`

Avec le solde de référence de 100 000 USD, le budget d’achat initial est donc de **2 000 USD par achat**. Le nombre de contrats est le plus grand nombre entier dont le coût total respecte ce budget. Le coût d’un ordre multi-jambes est calculé pour la structure complète. Si le budget ne permet pas d’acheter un contrat ou une structure complète, le signal est ignoré, un message d’erreur explicite est journalisé et le programme termine le cycle pour la journée. Le cash balance USD ne doit jamais devenir négatif.

## Périmètre des instruments

Le bot distingue les instruments utilisés comme sources de données de ceux qu’il négocie. La recherche sur les actions est limitée aux actions américaines. Les options négociées doivent être cotées sur des échanges situés aux États-Unis; aucun échange hors des États-Unis n’est admissible.

| Instrument | Utilisation prévue |
| --- | --- |
| Actions | Données de marché pour l’analyse; certaines stratégies les utilisent comme sous-jacent d’options. Le bot ne doit pas acheter ou vendre directement des actions selon le périmètre décrit jusqu’ici. |
| ETF | Données de marché et sous-jacents d’options pour les stratégies concernées. Le bot ne doit pas acheter ou vendre directement des parts d’ETF selon le périmètre décrit jusqu’ici. |
| Options | Seul type d’instrument que le bot achète ou vend. |
| Mutual funds / fonds communs | Hors périmètre : ils ne sont ni analysés ni négociés. |
| Futures / contrats à terme | Strictement hors périmètre : ils ne sont ni analysés ni négociés. |

Les signaux doivent s’appuyer sur les données des sous-jacents, et non sur des données d’options. La recherche globale utilise uniquement des données de marché gratuites retardées (généralement de 15 à 20 minutes) ou historiques. Ces données servent notamment au calcul du RSI, des moyennes mobiles et du volume. Le périmètre visé comprend les données non consolidées en temps réel pour les actions et ETF américains fournies par Cboe One, Cboe One Summary/Plus et IEX, ainsi que les données historiques accessibles sans frais. Aucune confirmation de prix par snapshot individuel d’action ou d’ETF n’est effectuée, y compris après la sélection d’options candidates. Les cotations d’options nécessaires pour fixer le ask des nouveaux ordres sont demandées uniquement pour les contrats candidats; les données de P&L et d’état sont demandées pour les positions et ordres existants.

Tous les ordres d’options admissibles sur des marchés américains sont routés avec **IBKR SMART**. Le routage SMART est utilisé pour rechercher une bonne exécution selon les conditions du marché et peut permettre de profiter de rebates, sans garantie de prix ou de rebate. Le compte est un compte **IBKR Canada Pro**, de type **cash** (sans marge), avec le barème de commission **Tiered**. Aucun ordre d’option ne doit être routé vers un échange situé à l’extérieur des États-Unis.

## Ordre de priorité et fonds disponibles

À chaque cycle, le bot examine et exécute d’abord les sorties admissibles des positions existantes afin de libérer les fonds nécessaires. Il traite ensuite les achats limite GTC de la veille restés non exécutés, puis lance la recherche du marché, évalue les nouveaux signaux d’entrée et traite les achats admissibles.

Pour les achats d’options, le bot utilise toujours le routage **SMART**, un ordre **limit** dont le prix limite est le **ask** observé lors de l’envoi, le time in force **GTC** (Good Till Cancel), et l’algo **Adaptive** avec la priorité **Patient**. L’algo cherche un meilleur prix d’exécution en restant dans la limite fixée au ask; il ne doit pas relever cette limite. Le compte autorise les ordres hors des heures régulières (outside regular trading hours). Les ventes de sortie restent des ordres limit autour du midpoint avec SMART et GTC, sauf instruction future différente.

Une fois tous les achats du cycle transmis à IBKR et leur prise en charge confirmée, le programme termine le cycle sans attendre leur exécution. À 14 h 45 le jour suivant, après le traitement des sorties, le bot vérifie les ordres d’achat limit GTC de la veille. Si IBKR confirme qu’un ordre n’est pas entièrement exécuté, le bot annule ou remplace proprement la quantité restante et la soumet au marché (**market**), puis poursuit la routine en scannant le marché pour de nouveaux signaux. Cette reprise conserve la quantité restante validée la veille et ne réévalue pas les critères de stratégie ni ne redimensionne la position; elle doit toutefois vérifier le cash disponible et ne jamais conduire à un solde USD négatif. Si la quantité restante risque de faire passer le solde USD sous zéro, le remplacement est refusé et le cycle se termine en erreur. Si l’état ou les exécutions ne sont pas confirmés, il ne soumet pas de remplacement. Il ne soumet jamais une quantité déjà exécutée.

Le budget d’achat de 2 % constitue un maximum par achat. Le bot choisit le plus grand nombre entier de contrats dont le coût total est couvert par ce budget, en tenant compte des fonds déjà réservés ou engagés par les ordres ouverts. Pour un spread, il vérifie le coût de la structure complète. Si le budget ne couvre pas au moins une unité de la structure, l’ordre est refusé.

Si même un contrat ne peut pas être financé, le bot ignore le signal, n’effectue plus de recherche ni ne soumet d’autres achats ce jour-là, journalise la raison et termine le programme. Il reprendra au prochain cycle quotidien.

## Horaire et cycle quotidien

Le bot démarre chaque jour, y compris les jours de fermeture du marché, à **14 h 45 (2 h 45 de l’après-midi)**, heure de New York (**America/New_York**). Il examine d’abord les sorties, traite les achats de la veille restés non exécutés, puis scanne le marché et traite les nouvelles entrées. Il ferme ensuite le programme après confirmation de prise en charge des ordres transmis, sans attendre leur exécution. Le propriétaire mentionne aussi la clôture de séance à 16 h comme repère pour le cours de clôture précédent.

Les règles « aujourd’hui », « hier », « hausse du jour » et « clôture précédente » doivent être interprétées selon les séances de marché et les données réellement disponibles au moment du scan. Le programme effectue un seul cycle quotidien; il ne surveille pas le marché en continu.

## Stratégies

Les cinq stratégies annoncées sont **Index Income**, **The Afterburner**, **200 Reclaim**, **Oversold Bounce** et **Dip Collector**. Les règles ci-dessous reflètent les informations fournies jusqu’ici. Elles ne constituent pas des paramètres déjà validés par le code.

### 1. The Afterburner

- **Sous-jacents analysés :** ETF uniquement.
- **Structure :** diagonal call spread.
- **Entrée :** l’ETF a progressé d’au moins 0,75 % la séance précédente et progresse d’au moins 1 % aujourd’hui.
- **Jambe longue :** acheter un call de delta 0,50 avec 14 jours avant échéance.
- **Jambe courte :** vendre un call de delta 0,30 avec 7 jours avant échéance.
- **Sortie décrite :** laisser les options expirer; aucune sortie anticipée n’a été spécifiée.
- **Régime privilégié :** fortes journées haussières sur les ETF.

### 2. Index Income

- **Sous-jacents analysés :** ETF uniquement.
- **Structure :** put credit spread.
- **Indicateur :** RSI calculé sur 14 jours.
- **Entrée :** RSI supérieur ou égal à 60 et strictement inférieur à 75.
- **Jambe courte :** vendre un put de delta 0,40 avec 14 jours avant échéance.
- **Jambe longue :** acheter un put de delta 0,30 avec 14 jours avant échéance.
- **Sortie :** surveiller le P&L non réalisé en pourcentage fourni par l’API IBKR pour l’option achetée. Si ce pourcentage est supérieur ou égal à 70 %, exécuter la vente; sinon, laisser la position arriver à échéance.
- **Régime privilégié :** marché relativement calme, en progression graduelle et stable, évalué à partir d’indices comme le S&P 500 ou le QQQ.

### 3. Oversold Bounce

- **Sous-jacents analysés :** actions.
- **Structure :** diagonal call spread.
- **Indicateur :** RSI calculé sur 14 jours.
- **Entrée :** RSI inférieur ou égal à 30 et hausse de l’action supérieure à 0,25 % pendant la séance du jour.
- **Jambe longue :** acheter un call de delta 0,50 avec 60 jours avant échéance.
- **Jambe courte :** vendre un call de delta 0,20 avec 30 jours avant échéance.
- **Sortie :** fermer la position dès qu’au moins une des conditions suivantes est remplie : RSI supérieur à 45; P&L non réalisé en pourcentage fourni par l’API IBKR de 80 % ou plus pour l’option achetée; appel de résultats prévu dans les deux prochains jours; ou arrivée à échéance. Les conditions sont indépendantes. La fenêtre liée aux résultats est évaluée pendant toute la durée de la position, pas seulement à l’achat.
- **Régime privilégié :** fortes baisses et épisodes de vente massive (« sell-off »).

### 4. 200 Reclaim

Le nom « 208 claim » a également été prononcé, mais la liste initiale identifie la stratégie comme **200 Reclaim**; ce document emploie ce dernier nom.

- **Sous-jacents analysés :** actions.
- **Condition de mouvement :** action en hausse d’au moins 3 % aujourd’hui.
- **Condition de tendance :** la clôture précédente était sous la moyenne mobile simple (SMA) de 200 périodes; la SMA 200 est orientée à la hausse aujourd’hui (pente positive).
- **Condition liée aux résultats :** pas d’appel de résultats prévu dans les deux prochains jours au moment de l’entrée.
- **Jambe longue :** acheter un call de delta 0,50 avec environ deux mois avant échéance.
- **Jambe courte :** vendre un call de delta 0,20 avec environ un mois avant échéance.
- **Structure :** les durées différentes décrivent un spread diagonal, même si le nom de structure n’a pas été explicitement donné pour cette stratégie.
- **Sortie :** fermer lorsque l’appel de résultats est prévu dans les deux prochains jours, ou à l’échéance. La fenêtre est évaluée pendant toute la durée de la position. Aucune autre condition de prise de profit ou de stop n’a été fournie.
- **Régime privilégié :** tendances haussières relativement longues, avec peu de volume.

### 5. Dip Collector

- **Sous-jacents analysés :** actions, selon la description actuelle.
- **Idée générale :** négocier une action après un épisode de vente panique (« panic sell-off »), avec l’objectif de capter le rebond.
- **Règles d’entrée, structure d’options, échéances, deltas, sorties et gestion du risque :** à fournir ultérieurement par le propriétaire. Ne pas inventer ces règles.
- **Régime privilégié :** épisodes de vente encore plus marqués que ceux ciblés par Oversold Bounce, selon la description qualitative actuelle.

## Coexistence et régimes de marché

Les cinq stratégies doivent pouvoir fonctionner simultanément. L’intention est qu’elles puissent réagir différemment aux conditions de marché : certaines peuvent être plus adaptées aux progressions régulières, d’autres aux fortes journées haussières ou aux ventes massives. Le propriétaire souhaite favoriser des rendements élevés et plus stables dans le temps grâce à cette diversification.

Les associations de régime décrites sont des préférences qualitatives, pas encore des règles d’activation exclusives :

- **Index Income :** progression calme et régulière du marché.
- **The Afterburner :** fortes journées haussières sur les ETF.
- **200 Reclaim :** tendances haussières prolongées, avec peu de volume.
- **Oversold Bounce :** journées très baissières et ventes massives.
- **Dip Collector :** ventes paniques plus prononcées.

Les régimes sont de simples préférences. Ils ne désactivent pas les stratégies et ne dictent pas leur activation; les critères et indicateurs propres à chaque stratégie restent prioritaires.

## Résultats de backtest communiqués

Les valeurs suivantes sont des résultats rapportés par le propriétaire pour des backtests de trois ans. Ils sont fournis comme information de contexte seulement. Le bot et ses décisions ne doivent pas s’appuyer sur ces résultats; leur validation ou leur recalcul ne fait pas partie du périmètre du projet.

| Stratégie | Trades rapportés | Win rate rapporté | Croissance rapportée |
| --- | ---: | ---: | ---: |
| Index Income | 252 | 82 % | 544 % |
| The Afterburner | 158 | 64 % | 156 % |
| 200 Reclaim | 367 | 54 % | 125 % |
| Oversold Bounce | 373 | 67 % | 745,6 % |
| Dip Collector | 435 | 81 % | 1 700 % dans le résumé initial; 1 697 % dans la description ultérieure |
| Combinaison des cinq | Non précisé | 70 % en moyenne, selon le propriétaire | 1 788 % selon le propriétaire |

Les chiffres de Dip Collector diffèrent selon les mentions (1 700 % et 1 697 %). Ces valeurs restent un contexte déclaré et ne sont pas des entrées utilisées par le bot.

## Contraintes et principes de fonctionnement

- Compte de paper trading pour le périmètre actuel.
- API Interactive Brokers comme connexion prévue aux données et à l’exécution.
- Recherche limitée aux actions américaines; options achetées ou vendues uniquement sur des échanges américains, avec routage IBKR SMART.
- Recherche globale fondée sur les données gratuites retardées (généralement 15 à 20 minutes) ou historiques, notamment Cboe One, Cboe One Summary/Plus et IEX; aucun snapshot individuel d’action ou d’ETF.
- Achats d’options envoyés en limit au ask avec SMART et Adaptive Patient, GTC et outside regular trading hours activé; les achats limites de la veille restés non exécutés sont convertis en market le cycle suivant.
- Compte IBKR Canada Pro de type cash, sans marge, avec tarification Tiered.
- Données d’actions et d’ETF pour l’analyse; options comme seuls instruments négociés.
- Aucun contrat à terme et aucun fonds commun de placement.
- Les cinq stratégies gardent des règles distinctes; leurs signaux et résultats doivent rester attribuables à chacune.
- Ne pas compléter les paramètres manquants de Dip Collector par supposition silencieuse.
- Environnement cible de déploiement : Debian; suivre les consignes du dépôt, dont Python 3.12.

## Questions à résoudre pour rendre les règles exécutables

- Quelle est la règle complète de Dip Collector (entrée, structure, échéances, deltas, sorties et gestion du risque)? Le propriétaire ne dispose pas encore de cette information; à compléter ultérieurement.
