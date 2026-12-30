# TradingBot

TradingBot est un projet Python qui analyse des actions et des ETF américains, cherche des signaux définis par plusieurs stratégies, puis vise à négocier uniquement des options via Interactive Brokers (IBKR). Le périmètre courant est le **paper trading** : le bot doit vérifier le compte paper avant toute action susceptible d’envoyer un ordre.

Le cycle visé est quotidien et ponctuel, à **14 h 45, heure de New York**. Le programme traite d’abord les sorties admissibles, vérifie les achats GTC de la veille, analyse ensuite le marché et termine après la prise en charge des ordres. Il n’est pas conçu pour tourner en continu.

> **État de l’implémentation :** le moteur de règles, le dimensionnement et une couche IBKR en lecture seule sont présents. Le cycle complet et l’envoi d’ordres ne sont pas encore implémentés. Plusieurs décisions métier restent ouvertes; voir [Limites et décisions en attente](#limites-et-décisions-en-attente).

## Installation

### Prérequis

- Debian est la cible de référence; le code utilise Python 3.12.
- Un environnement IBKR paper avec l’API TWS ou IB Gateway activée est nécessaire pour les appels IBKR réels.
- Les dépendances du dépôt sont listées dans `requirements.txt` : `ibapi`, Pandas et Matplotlib.

### Créer l’environnement

Depuis la racine du dépôt :

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

### Configurer la connexion IBKR

Copie le modèle Python puis ajoute les paramètres de **ton** environnement :

```bash
cp credentials.example.py credentials.py
```

Renseigne dans `credentials.py` les constantes `HOST`, `PORT`, `CLIENT_ID`, `PAPER_ACCOUNT` et, facultativement, `REQUEST_TIMEOUT_SECONDS`. `PAPER_ACCOUNT` doit désigner le compte paper attendu, avec le préfixe IBKR `DU`.

`credentials.py` est ignoré par Git. Le fichier `credentials.example.py` contient seulement des exemples fictifs et peut être partagé. Ne remplace jamais ses valeurs par tes propres informations et ne force jamais l’ajout de `credentials.py` à Git.

Dans TWS ou IB Gateway, active l’accès API et configure le port correspondant à ton installation. L’adresse et le port du serveur IBKR restent dans le fichier local; aucun identifiant n’est requis dans le dépôt.

### Charger la configuration

Le code Python existant se trouve sous `src/`. Depuis la racine du dépôt, ajoute `src` à `PYTHONPATH` :

```bash
export PYTHONPATH=src
```

Exemple de lecture du portefeuille courant, sans ordre envoyé :

```python
from tradingbot.ibkr import IBKRConfig, IBKRSession

config = IBKRConfig.from_credentials_file()
with IBKRSession(config) as broker:
    snapshot = broker.portfolio_snapshot()
```

Exemple d’évaluation indépendante de l’API IBKR :

```python
from decimal import Decimal

from tradingbot.domain import AssetKind, MarketObservation
from tradingbot.strategies import evaluate_entries

observation = MarketObservation(
    symbol="EXAMPLE",
    asset_kind=AssetKind.ETF,
    rsi_14=Decimal("63"),
)
for evaluation in evaluate_entries(observation):
    print(evaluation.strategy, evaluation.status, evaluation.reasons)
```

`EXAMPLE` n’est pas un symbole recommandé. L’univers réel à analyser n’a pas encore été fourni.

### Vérifier les changements

Les tests utilisent `unittest` et des doubles IBKR; ils ne se connectent pas à un compte :

```bash
PYTHONPATH=src python3.12 -m unittest discover -s tests -v
PYTHONPATH=src python3.12 -m compileall -q src tests
```

## Fonctionnement général

### Architecture prévue

Les règles de stratégie consomment des données normalisées et produisent des signaux explicables. La couche IBKR est responsable des messages asynchrones, des identifiants de requête, des délais et des réponses. L’orchestrateur doit coordonner les composants sans contenir les règles détaillées de stratégie.

```mermaid
flowchart LR
    S[Ordonnanceur système<br/>14 h 45 New York] --> A[Orchestrateur du cycle]
    A --> B[TradeApp / IBKR<br/>thread réseau dédié]
    B --> P[Portefeuille IBKR<br/>cash, positions, ordres]
    B --> M[Données normalisées<br/>actions et ETF]
    M --> R[Moteur de stratégies]
    P --> R
    R --> G[Signaux expliqués]
    G --> O[Gestionnaire d’ordres<br/>à implémenter]
    O --> B
```

Le diagramme montre la cible d’architecture. Le moteur de règles, le dimensionnement et des fonctions de lecture IBKR existent; l’orchestrateur complet et le gestionnaire d’ordres ne sont pas encore raccordés.

### Ordre du cycle souhaité

```mermaid
flowchart TD
    A[Connexion IBKR et vérification du compte paper] --> B[Lire cash, positions, ordres ouverts et exécutions]
    B --> C{Réponses complètes et connexion active?}
    C -- Non --> X[Journaliser l’erreur et arrêter sans nouvel ordre]
    C -- Oui --> D[Évaluer puis soumettre les sorties admissibles]
    D --> E[Confirmer les achats GTC de la veille]
    E --> F{Quantité restante confirmée?}
    F -- Oui --> G[Remplacer uniquement la quantité restante au marché]
    F -- Non --> H[Ne pas remplacer une quantité incertaine]
    G --> I[Lire les liquidités et ordres actualisés]
    H --> I
    I --> J[Analyser les sous-jacents et évaluer les stratégies]
    J --> K[Dimensionner les entrées finançables]
    K --> L[Soumettre les ordres autorisés et confirmer leur prise en charge]
    L --> M[Déconnecter et terminer le processus]
```

Cette séquence est la règle produit. Le code actuel n’exécute pas encore les étapes qui envoient ou remplacent des ordres.

## Stratégies

Les régimes de marché décrits dans le produit sont des préférences qualitatives. Ils n’activent ni ne désactivent une stratégie. Les règles d’entrée et de sortie propres à chacune déterminent les signaux.

| Stratégie | Sous-jacent | Signal d’entrée | Structure visée |
| --- | --- | --- | --- |
| Index Income | ETF | RSI 14 entre 60 inclus et 75 exclu | Put credit spread : put court delta 0,40, put long delta 0,30, environ 14 jours |
| The Afterburner | ETF | Hausse d’au moins 0,75 % la séance précédente et 1 % aujourd’hui | Diagonal call spread : long delta 0,50 à 14 jours, short delta 0,30 à 7 jours |
| Oversold Bounce | Action | RSI 14 ≤ 30 et hausse du jour strictement supérieure à 0,25 % | Diagonal call spread : long delta 0,50 à 60 jours, short delta 0,20 à 30 jours |
| 200 Reclaim | Action | Hausse du jour ≥ 3 %, clôture précédente sous SMA 200, SMA 200 en pente positive, aucun résultat dans les deux prochains jours | Diagonal call spread : long delta 0,50 autour de deux mois, short delta 0,20 autour d’un mois |
| Dip Collector | Action | Non défini | Désactivée; aucune structure ne doit être inventée |

Les deltas et échéances décrivent les contrats candidats; ils ne suffisent pas à choisir un contrat sans règles de sélection complémentaires. Pour 200 Reclaim, les maturités restent exprimées en mois dans le code afin de ne pas convertir silencieusement « environ un/deux mois » en un nombre exact de jours.

### Index Income

1. Le moteur reçoit un RSI 14 déjà calculé pour un ETF.
2. Il émet un signal si `60 ≤ RSI < 75`.
3. La structure visée vend un put delta 0,40 et achète un put delta 0,30, avec environ 14 jours avant échéance.
4. La sortie est déclenchée si le P&L non réalisé en pourcentage, fourni par IBKR pour la jambe achetée, atteint 70 %. Sinon, la position est laissée jusqu’à l’échéance.

### The Afterburner

1. L’ETF doit avoir progressé d’au moins 0,75 % pendant la séance précédente.
2. Il doit aussi progresser d’au moins 1 % pendant la séance courante.
3. Le signal vise un call long delta 0,50 à 14 jours et un call court delta 0,30 à 7 jours.
4. Aucune sortie anticipée n’est définie : les options sont laissées jusqu’à l’échéance.

### Oversold Bounce

1. Le sous-jacent doit être une action.
2. Le RSI 14 doit être inférieur ou égal à 30.
3. La variation du jour doit être strictement supérieure à 0,25 %.
4. La structure visée est un call long delta 0,50 à 60 jours et un call court delta 0,20 à 30 jours.
5. Une sortie est demandée dès qu’au moins une condition est vraie : RSI supérieur à 45; P&L IBKR de la jambe achetée supérieur ou égal à 80 %; résultats prévus dans les deux prochains jours; échéance.

### 200 Reclaim

1. Le sous-jacent doit être une action en hausse d’au moins 3 % aujourd’hui.
2. La clôture précédente doit être sous sa SMA 200 et la SMA 200 doit monter.
3. Aucun appel de résultats ne doit être prévu dans les deux prochains jours.
4. La structure visée est un call long delta 0,50 autour de deux mois et un call court delta 0,20 autour d’un mois.
5. La sortie est demandée lorsque les résultats sont prévus dans les deux prochains jours ou à l’échéance.

### Dip Collector

Le produit décrit uniquement l’idée d’acheter après une vente panique. Les règles d’entrée, la structure, les échéances, les deltas et les sorties manquent. La stratégie est donc marquée `DISABLED` par le moteur et ne peut pas produire un ordre.

## Dimensionnement et exemples chiffrés

Le plafond s’applique au coût d’achat et non à un budget de risque ni à une perte maximale :

```text
cash disponible non réservé = cash USD confirmé − fonds réservés aux ordres ouverts
budget maximal par nouvel achat = cash disponible non réservé × 2 %
quantité = partie entière(budget maximal ÷ coût complet confirmé d’une structure)
```

Le coût doit couvrir toute la structure et les frais que le calculateur de coût fournit. Le moteur de dimensionnement ne calcule ni perte maximale, ni coût de financement d’un spread crédit; si ce coût positif n’est pas confirmé, il refuse de dimensionner.

| Cash USD confirmé | Fonds réservés | Base non réservée | Plafond de 2 % |
| ---: | ---: | ---: | ---: |
| 100 000 $ | 0 $ | 100 000 $ | 2 000 $ |
| 100 000 $ | 20 000 $ | 80 000 $ | 1 600 $ |
| 25 000 $ | 5 000 $ | 20 000 $ | 400 $ |

Exemple illustratif : si la base non réservée est de 80 000 $ et qu’une structure complète coûte 400 $, le budget est de 1 600 $ et la quantité maximale est de quatre structures. À 401 $ chacune, la quantité maximale tombe à trois, car quatre coûteraient 1 604 $.

```mermaid
pie showData
    title Exemple : cash non réservé de 100 000 USD
    "Plafond maximal d’un nouvel achat : 2 000 USD" : 2000
    "Cash hors de ce budget : 98 000 USD" : 98000
```

Le diagramme illustre uniquement le plafond d’un achat; il ne signifie pas que le bot investit automatiquement les 98 000 $ restants ni qu’il répartit le cash entre les stratégies.

## Ordres prévus et conséquences sur le compte

Les règles produit prévues pour les achats d’options sont :

- routage SMART;
- limite au ask observé pour les contrats candidats;
- algo Adaptive, priorité Patient;
- GTC et autorisation hors heures régulières;
- la limite reste au ask ou en dessous; l’algo ne doit pas la relever.

Les sorties sont prévues en limit autour du midpoint, avec SMART et GTC. La méthode exacte pour fixer le prix autour du midpoint n’est pas définie.

Au cycle suivant, un achat GTC de la veille ne peut être remplacé au marché que si IBKR confirme l’état de l’ordre et sa quantité restante. Le remplacement ne réévalue pas le signal et ne renvoie jamais une quantité déjà exécutée. Si la quantité, le cash ou l’état est incertain, aucun remplacement ne doit partir.

### Ce que cela peut changer dans le compte

- Un achat exécuté réduit le cash disponible du montant payé et des frais applicables.
- Un ordre ouvert peut réserver une partie des fonds et réduire le budget calculé pour les nouveaux achats.
- Un ordre limite peut rester non exécuté; un ordre GTC peut rester actif après la fin du processus.
- Un spread comporte plusieurs jambes. L’exécution d’une jambe peut laisser une position partielle; l’attribution stratégie et le traitement fiable de ces cas restent à définir.
- Les options peuvent perdre une grande partie ou la totalité de leur valeur; une jambe courte peut aussi créer des obligations et risques d’assignation. Le plafond de 2 % limite le coût affecté par nouvel achat selon la base retenue; ce n’est pas une garantie de perte maximale ni de rendement.
- Le compte visé est un compte IBKR Canada Pro cash avec tarification Tiered. Les frais réels et le financement exigé par IBKR doivent être inclus dans un coût confirmé avant tout ordre.

### Chiffres de backtest rapportés

Les valeurs ci-dessous sont celles rapportées par le propriétaire du projet pour des backtests de trois ans. Elles ne sont ni validées par le dépôt ni utilisées par l’algorithme. Elles ne constituent pas une prévision ni une promesse de rendement.

| Stratégie | Trades rapportés | Taux gagnant rapporté | Croissance rapportée |
| --- | ---: | ---: | ---: |
| Index Income | 252 | 82 % | 544 % |
| The Afterburner | 158 | 64 % | 156 % |
| 200 Reclaim | 367 | 54 % | 125 % |
| Oversold Bounce | 373 | 67 % | 745,6 % |
| Dip Collector | 435 | 81 % | 1 697 % à 1 700 % selon le résumé |
| Combinaison des cinq | Non précisé | 70 % moyen rapporté | 1 788 % rapporté |

Les données, les frais, le slippage, les hypothèses de capital et les méthodes de calcul ne sont pas présents dans le dépôt; ces résultats ne permettent donc pas d’estimer ce que le bot fera sur un compte réel.

## Données, portefeuille et sécurité

- Le portefeuille courant doit venir d’IBKR; le bot ne doit pas garder une copie locale persistante des positions.
- Les stratégies reçoivent des données normalisées, pas des objets `EClient` ou `EWrapper`.
- Les réponses IBKR sont corrélées par identifiant lorsque l’API le permet. Une fin de réponse explicite est attendue; une réponse absente ou incomplète n’est jamais interprétée comme un portefeuille vide.
- La recherche porte sur les actions et ETF américains. Les options sont les seuls instruments négociés; les ordres d’options visés sont routés SMART sur des marchés américains.
- Aucun snapshot individuel d’action ou d’ETF ne doit être demandé.
- Le client actuel lit les barres historiques sans appeler `reqMktData`. Selon IBKR, l’accès aux barres historiques via l’API exige un abonnement de données niveau 1 pour l’API; vérifie les droits du compte avant d’en dépendre. Voir la [FAQ officielle IBKR](https://ibkrcampus.com/docs/third-party-integrations/general-third-party-frequently-asked-questions).
- `reqExecutions` ne renvoie que les exécutions depuis minuit. Le modèle expose donc `executions_today`; il ne prétend pas fournir un historique complet. Voir la [documentation IBKR sur les exécutions](https://interactivebrokers.github.io/tws-api/executions_commissions.html).
- Le fichier `credentials.py` contenant l’adresse/nom d’hôte, le port, le client ID et le compte doit rester local et ignoré par Git. Les fichiers d’exemple ne contiennent aucune valeur personnelle.

## Limites et décisions en attente

Le code ne doit pas inventer les choix suivants :

1. **Univers des symboles :** le propriétaire fournira la liste ou la méthode de scan.
2. **Attribution des positions :** les positions et exécutions IBKR doivent être associées à une stratégie sans supposition, notamment après redémarrage et pour les spreads à jambes séparées.
3. **Financement d’Index Income :** la base de coût admissible du put credit spread sous le plafond de 2 % reste à confirmer. Le calcul de perte maximale est explicitement exclu.
4. **Calendrier des résultats :** la source/API pour 200 Reclaim et Oversold Bounce reste à fournir.
5. **Exécution complète :** sélection des contrats candidats, cotations d’options, calcul de coût complet, construction et envoi des ordres, suivi des accusés de réception et orchestration du cycle restent à raccorder.
6. **Dip Collector :** cette stratégie restera désactivée jusqu’à la documentation de toutes ses règles.

Le lanceur final devra être planifié par le système d’exploitation à 14 h 45 `America/New_York`, chaque jour, y compris les jours où le marché est fermé. Le processus lui-même effectuera un seul cycle puis se terminera.
