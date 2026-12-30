# Consignes de développement — TradingBot

Ces consignes s’appliquent à toute contribution humaine ou assistée par IA dans ce dépôt.

## Sources de vérité

- Utiliser Python 3.12 et respecter les conventions et dépendances déjà présentes dans le dépôt.
- `PRODUCT.md` définit le comportement voulu et les règles métier. `ARCHITECTURE.md` définit les responsabilités des composants et leur collaboration.
- Avant de modifier le code, lire les sections pertinentes de ces deux documents et inspecter les composants existants, les tests et la configuration concernés.
- Si une demande contredit ces documents ou si une règle de trading nécessaire n’est pas définie, ne pas inventer de comportement. Signaler le conflit ou l’information manquante, et avancer sur les parties indépendantes.
- Ne pas modifier les documents produit ou architecture lors d’une tâche d’implémentation, sauf si la demande inclut explicitement leur mise à jour.

## Méthode de travail

- Décrire brièvement le résultat visé, les fichiers concernés et les vérifications prévues avant une modification non triviale.
- Faire des changements petits, cohérents et limités à la demande. Réutiliser les composants existants; éviter les abstractions, dépendances et refactorisations sans besoin concret.
- Préserver les interfaces et conventions du projet. Si une interface doit changer, mettre à jour ses appelants et tests dans la même tâche.
- Utiliser les outils disponibles pour inspecter et modifier le dépôt; ne pas supposer le contenu d’un fichier à partir de son nom.
- Ne pas signaler une vérification comme réussie si elle n’a pas été exécutée. Dans le compte rendu final, indiquer les fichiers changés, les décisions importantes et les commandes de vérification lancées ou les limites rencontrées.

## Architecture et intégration IBKR

- Garder la logique des stratégies indépendante de l’API IBKR. Les stratégies consomment des données normalisées et produisent des signaux explicables; les composants de courtage traduisent ces signaux en requêtes IBKR.
- `TradeApp` hérite de `EClient` et `EWrapper` et traite la boucle réseau dans son thread dédié. Les callbacks collectent et transmettent les réponses; ils n’exécutent pas de logique métier longue.
- Corréler les requêtes et réponses asynchrones, traiter explicitement les fins de réponse, les délais, les erreurs et les déconnexions. Une réponse absente ou incomplète ne signifie jamais « portefeuille vide ».
- IBKR est la source de vérité des positions, ordres, exécutions et du cash USD disponible. Ne pas ajouter de copie persistante locale du portefeuille, sauf décision ultérieure documentée.
- En cas d’échec de connexion ou de réponse requise, ne pas envoyer d’ordre dépendant de cette donnée. Après une perte de connexion en cours de cycle, arrêter les nouvelles actions et journaliser l’échec.
- Garder les secrets hors du dépôt et des journaux. Utiliser la configuration d’environnement prévue par le projet.

## Règles de trading à préserver

- L’exécution actuelle vise le paper trading. Vérifier le compte et le mode attendus avant toute action qui pourrait envoyer un ordre.
- Le cycle est ponctuel, chaque jour à 14 h 45 dans `America/New_York`, y compris lorsque le marché est fermé. Le programme termine après la prise en charge des ordres transmis; il ne tourne pas en continu.
- À chaque cycle : traiter les sorties admissibles, traiter les quantités restantes des achats GTC de la veille confirmées non exécutées, puis analyser le marché et soumettre les nouveaux achats.
- Un achat frais est plafonné à 2 % du cash USD disponible, en tenant compte des fonds réservés. Dimensionner en contrats entiers selon le coût total de l’ordre ou de la structure. Ne pas introduire de calcul de risque ou de perte maximale.
- Les achats d’options utilisent SMART, limit au ask observé, Adaptive avec priorité Patient, GTC et autorisation hors heures régulières. Le prix Adaptive ne dépasse pas la limite ask. Les achats de la veille confirmés non exécutés sont remplacés par un ordre market pour leur quantité restante, sans réévaluer le signal; confirmer les exécutions et préserver un cash USD non négatif.
- Rechercher les sous-jacents avec les données gratuites retardées ou historiques prévues. Ne pas demander de snapshot individuel d’action ou d’ETF. Demander les données d’options seulement pour les contrats candidats ou détenus selon le besoin établi.
- Négocier uniquement des options admissibles sur des marchés américains avec le routage SMART. Respecter le compte IBKR Canada Pro cash et le barème Tiered configurés.
- Ne pas activer Dip Collector tant que ses règles ne sont pas documentées. Ne jamais compléter silencieusement une règle de stratégie manquante.

## Qualité et vérifications

- Écrire ou mettre à jour des tests pour chaque nouveau comportement, correction de bug ou changement d’interface. Couvrir en priorité les erreurs, réponses IBKR incomplètes, déconnexions, limites de fonds et ordres partiellement exécutés.
- Utiliser des tests isolés et des doubles de test pour IBKR. Les tests ne doivent pas envoyer d’ordres réels ni dépendre d’une connexion IBKR active.
- Avant de déclarer une tâche terminée, exécuter les tests pertinents et les vérifications statiques déjà configurées dans le dépôt. Si aucune suite n’existe ou si une commande échoue pour une raison environnementale, le dire clairement et ne pas prétendre que le code est vérifié.
- Ne pas ajouter de tests ou de fichiers sans rapport avec la tâche. Ne pas supprimer, réinitialiser ou écraser le travail préexistant de l’utilisateur.
- Utiliser des types et validations explicites pour les données financières et les messages IBKR; éviter les conversions implicites qui peuvent altérer les montants, quantités ou états d’ordre.

## Compte rendu de tâche

- Résumer le comportement modifié et pourquoi.
- Nommer les fichiers touchés et les vérifications effectivement exécutées.
- Signaler les décisions métier encore ouvertes, les hypothèses nécessaires et tout risque de comportement non couvert.
