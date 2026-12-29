# Product — TradingBot

## Résumé

TradingBot est un robot d’options destiné à fonctionner en continu sur un serveur. Il utilise l’API d’Interactive Brokers (IBKR) pour lire des données de marché et, en mode autorisé, envoyer des ordres sur un compte de paper trading. Le produit vise d’abord la recherche, l’exécution, le suivi et la vente de cinq stratégies d’options distinctes, exécutées simultanément.

Le déploiement préféré est sur Debian, principalement parce que cet environnement est familier au propriétaire du projet. La compatibilité avec d’autres systèmes pourra être envisagée, mais Debian est la cible de référence. Le projet ne doit pas supposer que la vitesse brute d’un système d’exploitation est le critère principal tant que les besoins de latence ne sont pas mesurés.

## Objectifs du produit

- Analyser quotidiennement les données de marché disponibles auprès d’IBKR.
- Analyser uniquement les données du marché qui concernent les actions ou les ETF
- Repérer des occasions selon les règles propres à chaque stratégie.
- Négocier des options, avec un compte de paper trading comme périmètre actuel.
- Faire fonctionner les cinq stratégies ensemble afin de diversifier les sources de signaux et les comportements selon le régime de marché.
- Garder une trace des signaux, ordres, positions, sorties et résultats afin de comprendre le comportement du bot.
- Utiliser Pandas pour le traitement des données et Matplotlib pour produire des graphiques de fonctionnement et de résultats, selon les besoins confirmés du projet.
-Accomplir le tout de manière à réduire les coûts de recherche avec l'API le plus bas possible tout en respectant les critères

## Périmètre des instruments

Le bot distingue les instruments utilisés comme sources de données de ceux qu’il négocie :

| Instrument | Utilisation prévue |
| --- | --- |
| Actions | Données de marché pour l’analyse; certaines stratégies les utilisent comme sous-jacent d’options. Le bot ne doit pas acheter ou vendre directement des actions selon le périmètre décrit jusqu’ici. |
| ETF | Données de marché et sous-jacents d’options pour les stratégies concernées. Le bot ne doit pas acheter ou vendre directement des parts d’ETF selon le périmètre décrit jusqu’ici. |
| Options | Seul type d’instrument que le bot achète ou vend. |
| Mutual funds / fonds communs | Hors périmètre : ils ne sont ni analysés ni négociés. |
| Futures / contrats à terme | Strictement hors périmètre : ils ne sont ni analysés ni négociés. |

Les signaux doivent s’appuyer sur les données d’actions et d’ETF, et non sur des données d’options. Le propriétaire indique que les données d’actions sont disponibles sans frais tandis que les données d’options sont payantes; le bot doit donc éviter de dépendre des cotations d’options pour le scan et les critères d’entrée. Les conditions exactes de marché et de tarification du compte IBKR restent à confirmer avant toute dépendance opérationnelle.

## Horaire et cycle quotidien

Le bot doit scanner le marché chaque jour à une heure régulière, idéalement à **2 h 45**. Le fuseau horaire, le sens de « 2 h 45 » (matin ou après-midi), les jours de fonctionnement et le rapport de cette heure aux heures d’ouverture/fermeture des marchés ne sont pas encore définis. Le propriétaire mentionne aussi la clôture de séance à 16 h comme repère pour le cours de clôture précédent.

Les règles « aujourd’hui », « hier », « hausse du jour » et « clôture précédente » doivent être interprétées selon les séances de marché et les données réellement disponibles au moment du scan. La définition technique du cycle (une seule analyse quotidienne ou surveillance continue avec évaluation à l’heure prévue) reste à décider.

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
- **Sortie :** prendre le gain à 70 % ou laisser la position arriver à échéance. La base de calcul du gain (crédit reçu, valeur de la position, rendement du capital ou autre) n’est pas précisée.
- **Régime privilégié :** marché relativement calme, en progression graduelle et stable, évalué à partir d’indices comme le S&P 500 ou le QQQ.

### 3. Oversold Bounce

- **Sous-jacents analysés :** actions.
- **Structure :** diagonal call spread.
- **Indicateur :** RSI calculé sur 14 jours.
- **Entrée :** RSI inférieur ou égal à 30, et hausse de l’action aujourd’hui. Le seuil de hausse a été énoncé comme « 0,75 %, 0,25 % »; il est donc conservé comme ambigu (plage de 0,25 % à 0,75 % possible, à confirmer).
- **Jambe longue :** acheter un call de delta 0,50 avec 60 jours avant échéance.
- **Jambe courte :** vendre un call de delta 0,20 avec 30 jours avant échéance.
- **Sortie mentionnée :** RSI au-dessus de 45, gain de 80 %, deux jours avant un appel de résultats (earnings) ou à l’échéance. Il reste à confirmer si chaque condition déclenche indépendamment une sortie et comment calculer le gain de 80 %.
- **Régime privilégié :** fortes baisses et épisodes de vente massive (« sell-off »).

### 4. 200 Reclaim

Le nom « 208 claim » a également été prononcé, mais la liste initiale identifie la stratégie comme **200 Reclaim**; ce document emploie ce dernier nom.

- **Sous-jacents analysés :** actions.
- **Condition de mouvement :** action en hausse d’au moins 3 % aujourd’hui.
- **Condition de tendance :** la clôture précédente était sous la moyenne mobile simple (SMA) de 200 périodes; la SMA 200 est orientée à la hausse aujourd’hui (pente positive).
- **Condition liée aux résultats :** pas d’appel de résultats dans les deux jours suivants. L’expression « un earnings call qui approche » laisse ouverte la durée exacte de la fenêtre à exclure.
- **Jambe longue :** acheter un call de delta 0,50 avec environ deux mois avant échéance.
- **Jambe courte :** vendre un call de delta 0,20 avec environ un mois avant échéance.
- **Structure :** les durées différentes décrivent un spread diagonal, même si le nom de structure n’a pas été explicitement donné pour cette stratégie.
- **Sortie :** fermer à l’approche des résultats, lorsque ceux-ci sont à deux jours, ou à l’échéance. Aucune autre condition de prise de profit ou de stop n’a été fournie.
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

Il n’est pas encore défini si le bot doit désactiver une stratégie hors de son régime préféré ou simplement tenir compte du régime dans la priorité et l’analyse des signaux.

## Résultats de backtest communiqués

Les valeurs suivantes sont des résultats rapportés par le propriétaire pour des backtests de trois ans. Les données, la période exacte, les frais, le slippage, le capital initial, la méthode de calcul du rendement et le protocole de validation ne sont pas fournis; ces chiffres ne sont donc pas vérifiés dans ce document.

| Stratégie | Trades rapportés | Win rate rapporté | Croissance rapportée |
| --- | ---: | ---: | ---: |
| Index Income | 252 | 82 % | 544 % |
| The Afterburner | 158 | 64 % | 156 % |
| 200 Reclaim | 367 | 54 % | 125 % |
| Oversold Bounce | 373 | 67 % | 745,6 % |
| Dip Collector | 435 | 81 % | 1 700 % dans le résumé initial; 1 697 % dans la description ultérieure |
| Combinaison des cinq | Non précisé | 70 % en moyenne, selon le propriétaire | 1 788 % selon le propriétaire |

Les chiffres de Dip Collector diffèrent selon les mentions (1 700 % et 1 697 %). Le sens de « moyenne » pour le taux de réussite combiné et la méthode donnant 1 788 % de croissance combinée ne sont pas définis. Conserver ces valeurs comme références déclarées, sans les présenter comme des performances futures garanties.

## Contraintes et principes de fonctionnement

- Compte de paper trading pour le périmètre actuel.
- API Interactive Brokers comme connexion prévue aux données et à l’exécution.
- Données d’actions et d’ETF pour l’analyse; options comme seuls instruments négociés.
- Aucun contrat à terme et aucun fonds commun de placement.
- Les cinq stratégies gardent des règles distinctes; leurs signaux et résultats doivent rester attribuables à chacune.
- Ne pas compléter les paramètres manquants de Dip Collector ni les ambiguïtés des autres stratégies par supposition silencieuse.
- Environnement cible de déploiement : Debian; suivre les consignes du dépôt, dont Python 3.12.

## Questions à résoudre pour rendre les règles exécutables

1. À quelle heure exacte faut-il scanner : 2 h 45 du matin ou 14 h 45, et dans quel fuseau horaire?
2. Pour Oversold Bounce, le mouvement quotidien requis est-il entre 0,25 % et 0,75 %, ou un seuil différent?
3. Pour Index Income et les autres stratégies, comment calculer les gains de 70 % et 80 %?
4. Les conditions de sortie d’Oversold Bounce sont-elles chacune un déclencheur indépendant?
5. Quelle période définit « earnings qui approche » dans 200 Reclaim, et faut-il fermer exactement deux jours avant ou dès que l’échéance de deux jours est atteinte?
6. Quelle est la règle complète de Dip Collector?
7. Les régimes de marché sont-ils de simples préférences ou commandent-ils l’activation des stratégies? Quels indicateurs et seuils les définissent?
8. Comment mesurer les backtests et les résultats combinés (capital, frais, slippage, positions simultanées et calcul du rendement)?
