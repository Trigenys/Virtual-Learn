# Backlog V1

Proposition de travail. Les identifiants sont stables, distincts des numéros GitHub. P0 = critique pour la validation ou le socle ; P1 = requis à la phase indiquée ; P2 = amélioration à arbitrer. Une Epic n'est pas une tâche directement implémentable.

| ID | Epic | Priorité | Phase | Dépendances |
|---|---|---|---|---|
| VL-E01 | Application et navigation | P0 | MVP | — |
| VL-E02 | Identification et accès locaux | P1 | V1.0 | VL-E01 |
| VL-E03 | Configuration pédagogique et groupes | P1 | V1.0 | VL-E02 |
| VL-E04 | Catalogue pédagogique | P0 | MVP | VL-E06 (contrat de données) |
| VL-E05 | Laboratoire interactif | P0 | POC | VL-E06, VL-E07 |
| VL-E06 | Moteur scientifique | P0 | POC | — |
| VL-E07 | Bibliothèque d'instruments | P0 | POC | VL-E06 |
| VL-E08 | Catalogue des dix expériences PCT | P0 | V1 complète | VL-E05, VL-E06, VL-E07 |
| VL-E09 | Séances de travaux pratiques | P1 | MVP | VL-E01, VL-E04, VL-E11 |
| VL-E10 | Mode classe LAN | P1 | V1 complète | VL-E02, VL-E09, VL-E11 |
| VL-E11 | Comptes rendus et évaluation | P0 | MVP | VL-E04, VL-E06 |
| VL-E12 | Tableau de bord enseignant | P1 | V1 complète | VL-E09, VL-E10, VL-E11 |
| VL-E13 | Licences établissement | P1 | V1.0 | VL-E01, VL-E14 |
| VL-E14 | Installation et mises à jour | P1 | V1.0 | VL-E01, VL-E04, VL-E05 |
| VL-E15 | Sécurité, performance et qualité | P0 | POC | VL-E05, VL-E06 |
| VL-E16 | UX/UI & Design System | P0 | Cadrage | VL-E01, VL-E05, VL-E09 |
| VL-E17 | Architecture & Design Patterns | P0 | POC | VL-E06, VL-S03 |
| VL-E18 | Reusable Scientific Component Library | P0 | POC | VL-E06, VL-E07, VL-E17 |
| VL-E19 | Engineering Platform | P0 | Cadrage | VL-E17 |
| VL-E20 | Resource Management & Performance Engineering | P0 | POC | VL-E05, VL-E06, VL-E15 |

Les dépendances d'Epics sont des dépendances d'intégration, pas un ordre bloquant absolu. En particulier la navigation minimale et les contrats de catalogue peuvent être construits en parallèle ; le catalogue ne doit pas attendre les dix expériences.

## Premières stories (à valider)

- VL-S01 — Relire et valider la fiche E5 et ses tests scientifiques. P0, Cadrage. Prêt : fiche approuvée par référent pédagogique, hypothèses et résultats vérifiés.
- VL-S02 — Définir protocole de benchmark POC. P0, Cadrage. Prêt : machine cible confirmée, méthode FPS/chargement/stabilité/taille et grille d'évaluation documentées.
- VL-S03 — Définir contrat calcul/rendu et données d'expérience. P0, POC. Dépend de S01. Prêt : états, actions, mesures, erreurs, schéma de données et tests contractuels spécifiés.
- VL-S04 — Prototype E5 Babylon.js. P0, POC. Dépend de S01–S03. Prêt : périmètre E5 validé, tests et benchmark reproductibles.
- VL-S05 — Prototype E5 Unity. P0, POC. Dépend de S01–S03. Mêmes critères que S04.
- VL-S06 — ADR de choix moteur. P0, POC. Dépend de S04–S05. Prêt : comparaison sur mêmes machines, mêmes scénarios, résultats et décision approuvée.
- VL-S07 — Tranche verticale E5 complète. P0, MVP. Dépend de S06 et fiche E5 validée. Prêt : catalogue → manipulation → compte rendu → export local testés.

## Definition of Done
Critères d'acceptation couverts ; tests scientifiques et applicatifs pertinents ; performance cible vérifiée lorsque concernée ; revue humaine ; documentation et passation actualisées ; aucun secret ou donnée élève dans GitHub. Les choix importants requièrent accord des cofondateurs. Une issue bloquée ne passe pas en Ready avant résolution de ses dépendances.

## Extension POC proposée
Une tranche E5 complète et sondes E3/E8, UX immersive, rapport local et LAN minimal sont proposés ; comparaison moteurs sur le même E5 avant extension. Voir [budgets et benchmark](../architecture/RESOURCE_BUDGETS.md). D-015/D-024 restent en vigueur jusqu'à arbitrage conjoint. Proposition de découpage et de charge : [POC D-029](POC_D029_DECOUPAGE.md).

## Répartition opérationnelle des issues

GitHub Assignees est la source de vérité des affectations. L'architecture globale, les contrats, l'UX/UI, la persistance, l'application, le LAN et l'outillage relèvent du périmètre applicatif. La spécification et validation scientifiques, les solveurs, instruments, assets 3D et prototypes relèvent du périmètre simulation. L'intégration, les benchmarks et les décisions majeures sont partagés. Ce plan de travail n'amende pas D-023/D-027 ; les évolutions de périmètre nécessitent validation commune.

- VL-S08 / #31 — Spécifier instruments E5 (Cadrage, P0, simulation).
- VL-S09 / #32 — Préparer cas de référence et tolérances E5 (Cadrage, P0, simulation).
- VL-S10 / #33 — Préparer pipeline et assets 3D de référence (Cadrage, P0, simulation).
- VL-S11 / #34 — Préparer fiches E3/E8 (Cadrage, P0, simulation, extension proposée) : v0.1 brouillon proposées (`docs/experiences/E3-masse-volumique.md`, `E8-identification-ions.md`), validation par le référent en attente.
- VL-S12 / #35 — Architecture des données, MCD/MLD V3 (Cadrage, P0, application).
- VL-S13 / #36 — Contrats scientifiques et jeux de données partagés (Cadrage, P0, application avec revue scientifique).

Ordre immédiat : S01, S08 et S09 en parallèle avec S02, S12 et préparation S10 ; S03/S13 sur les références scientifiques disponibles, puis validation conjointe. S04/S05 restent bloquées tant que la fiche E5, le scénario comparable et les contrats minimaux ne sont pas validés. Les Epics parentes désignent des rattachements, pas des prérequis à terminer intégralement. S11 peut être préparée indépendamment, sans démarrer l'implémentation avant validation. Les issues de Cadrage ne constituent pas une autorisation de développement scientifique prématuré.

## Exigence transversale de fluidité (V3)
Appliquer [architecture données V3](../architecture/data/DATA_ARCHITECTURE_V3.md) et [standard end-to-end](../architecture/quality/END_TO_END_PERFORMANCE.md). Definition of Done complémentaire : scénario utilisateur, budget et preuve de performance adaptée à chaque fonctionnalité ; absence d'I/O bloquante sur chemin interactif, pas de SQL par frame, précision scientifique indépendante du rendu, résilience et ressources bornées. Les objectifs sont proposés ; ratification et mesures requises.
Rattachements sans nouveaux Epics : E05/E06/E07 (runtime et frame pacing), E10/E11/E12 (LAN, réception durable, rapports et dashboard), E15/E20 (benchmarks et budgets), E16 (latence UX), E17/S12/S13 (données, contrats, isolation, intégrité), E19 (gates AppFactory), S02/S04/S05 (comparatif E5), S07 (parcours complet), S10 (pipeline assets). Aucun changement d'affectation ni de planning ; tests avancés progressivement au MVP/V1 et extension POC sous A-04.

## Scientific Engine : architecture et réutilisation (proposition)
Références [architecture moteur](../architecture/science/SCIENTIFIC_ENGINE_ARCHITECTURE.md), [catalogue de patterns](../architecture/ENGINEERING_PATTERN_CATALOGUE.md). Rattachements existants : E06/E07/E18 (#8/#9/#27) noyau, composants et capacités ; E17/S03/S12/S13 (#26/#20/#35/#36) contrats, frontières, MCD V3.2 puis MLD ; E19 (#28) headless CLI, compiler et builds incrémentaux ; E15/E20/S02 (#17/#29/#19) conformance et performance ; S04/S05/S07 (#21/#22/#24) POC comparable et intégration. S08/S09/S10/S11 restent préparations scientifiques et assets. Aucun nouvel Epic ni nouvelle affectation. Avant figer le MLD, revoir le MCD avec définitions/version/prefab/capability/port/binding/world/run/révision/preuve/compatibilité ; concepts runtime et packs ne deviennent pas automatiquement des tables. Les comparaisons ECS et autres optimisations sont timeboxées après validation commune, sans bloquer les préparations indépendantes. POC minimal historique préservé ; A-04 reste proposé.

## MCD V3.2 — proposition déposée
[Modèle conceptuel](../architecture/data/CONCEPTUAL_DATA_MODEL.md) et [invariants/cycles de vie](../architecture/data/DOMAIN_INVARIANTS.md) : **PROPOSÉ, non ratifié**. #35 reste ouvert : revue cardinalités, agrégats, politiques de reprise/remise, rétention et limites, puis MLD/dictionnaire et contraintes ; #36 : contrats et preuves de compatibilité. Aucune affectation ni phase modifiée.

## Audit structurel V3.2 — PROPOSÉ
[Registre de revue](../architecture/data/MCD_V3_2_CONSISTENCY_REVIEW.md) : ExecutionEpoch/StateIdentity, ReadingToken, SystemAccessContract, agrégats ciblés, SubmissionBundle, idempotence, provenance transitive, rétention et IndividualResult. #35/#36 : cardinalités/contrats puis MLD et dictionnaire après revue commune ; #8/#27 : accès systèmes et capture lecture ; #12/#17/#29 : fiabilité, reprise et benchmarks ; #28 : tests ciblés et model checking candidat. Pas de nouvelle Epic ni réaffectation. Les vérifications exploratoires ne sont pas des migrations produit ni des benchmarks.

## MLD V3.2 et politiques de travail — proposés
[MLD](../architecture/data/LOGICAL_DATA_MODEL.md) et [politiques opérationnelles](../architecture/data/OPERATIONAL_DATA_POLICIES.md) déposés. #35/#36 : dictionnaire exhaustif, constraints et fixtures format/contrats, modèle physique/migrations après revue. P-01..P-06 couvrent remises, autorités, rétention/backup, licence, SchoolOS et identifiants/snapshots ; validations métier/commerciale/juridique et mesures toujours nécessaires. Aucun nouveau périmètre POC, Epic ni affectation.

## Dictionnaire V3.2.1 — proposé
[Dictionnaire](../architecture/data/DATA_DICTIONARY.md) et [contrats](../architecture/data/SCIENTIFIC_AND_EXCHANGE_CONTRACTS.md) déposés pour #35/#36. Couverture documentaire des relations MLD, types/nullable/mutabilité, classification/autorité/rétention et contrats RAM/packs/échanges. Prochaine étape : DDL par profils, fixtures de contraintes, schémas exécutables, plans de requêtes et tests de sécurité/récupération. Pas de validation commune ni de conformité acquise.
