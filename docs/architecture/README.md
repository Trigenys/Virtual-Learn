# Architecture logique — proposition

Aucune stack finale n'est choisie. Ce document décrit les frontières logiques, non une structure de code imposée.

- **Science Engine** : calcul pur, unités, mesures, erreurs, états déterministes ; indépendant de la fréquence d'images.
- **Simulation Runtime** : interactions, scène et rendu ; appelle le moteur via un contrat explicite, ne calcule pas les résultats scientifiques.
- **Experiment Packs** : schémas versionnés de paramètres, instruments, étapes et objectifs ; ressources traduisibles ; validation avant chargement.
- **Application Shell** : catalogue, navigation et modes enseignant/élève.
- **Classroom** : orchestration LAN ; chaque poste calcule localement ; messages versionnés ; secours autonome et export USB.
- **Reports & Local Storage** : comptes rendus, sessions, résultats, données conservées localement.
- **Licensing & Distribution** : activation établissement, packs et mises à jour ; aucune identité élève nécessaire à la vérification.

## Contrats à spécifier
Actions de simulation → état scientifique → mesures → rendu ; manifeste des packs ; protocole LAN ; format de compte rendu ; format de licence et politique d'expiration. Aucun contrat réseau ne présuppose une stack.

## Contraintes
Machine de référence à confirmer sur le terrain ; Windows 10 64 bits, 4 Go, GPU intégré cible, 30 i/s en expérience, installation < 2 Go. Hors ligne ; résultats scientifiques identiques aux deux niveaux de qualité ; droits d'actifs vérifiés. L'architecture doit tenir compte de la sécurité des OS et du réseau local.

## ADR
Voir [ADR-0001](adr/0001-rendering-engine.md). Les décisions acceptées doivent être enregistrées selon le processus existant. Ne pas déduire une autorisation de coder de ce document.

## Référentiels transversaux
- [Principes d'ingénierie](ENGINEERING_PRINCIPLES.md)
- [Budgets et benchmark](RESOURCE_BUDGETS.md)
- [Recherche rendu](RENDERING_RESEARCH.md)
