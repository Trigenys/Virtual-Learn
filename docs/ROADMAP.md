# Roadmap V1 — jalons

Statut : proposition dérivée du cadrage, calendrier détaillé à confirmer. Aucun changement des décisions existantes.

| Phase AppFactory | Livrable | Condition de sortie |
|---|---|---|
| Cadrage | Périmètre, fiches pédagogiques, relevé matériel, critères POC | Fiche E5 approuvée; points ouverts arbitrés; machine cible connue |
| POC | Comparaison Babylon.js / Unity sur E5 minimal | Tests scientifiques et mesures de performance documentés; ADR accepté |
| MVP | Tranche verticale E5, catalogue, socle, compte rendu | Flux complet hors ligne; tests et export; expériences de démonstration validées |
| Pilote | Démonstration et essai en établissement | Retours enseignants, stabilité et conditions de déploiement documentés |
| V1.0 | 4–5 TP, licences, installateur, mises à jour | Installation sur matériel cible, contenu validé, documentation, support et tests |
| V1 complète | Mode classe LAN complet puis catalogue de 10 TP | Supervision, collecte, secours USB et toutes les fiches scientifiques validées |

Chemin critique : Cadrage → POC → choix moteur → tranche verticale → pilote → V1.0 → extension progressive. L'intégration LAN et les contrats de données peuvent être préparés en parallèle après arbitrage. Ne pas réduire la qualité scientifique en cas de retard.

## Gouvernance
Les rôles et la capacité de travail ne sont pas modifiés par cette roadmap. Toute répartition nouvelle doit être approuvée par les cofondateurs ; aucun responsable individuel n'est imposé dans le backlog public. Les détails internes et les engagements commerciaux ne sont pas reproduits ici.

## Extension proposée à arbitrer
POC expérientiel (A-04 ratifié, D-029) : E5 référence de bout en bout, sondes E3 et E8, immersion, rapport local et LAN minimal. Validation comparative sur le même E5 avant extension. Le planning existant n'est pas remplacé ; réévaluer le coût et les dépendances en commun. Voir [benchmark](architecture/RESOURCE_BUDGETS.md).

## Critères transversaux de performance
[Standard end-to-end](architecture/quality/END_TO_END_PERFORMANCE.md) et [données V3](architecture/data/DATA_ARCHITECTURE_V3.md). POC : mesures comparables E5, isolation et frame pacing ; parcours complet/2 PC après ratification A-04. MVP : parcours offline complet, contention, endurance et reprise ; V1/mode classe complet : charge nominale, rafales, historique, réseau dégradé, restauration et validation terrain. Mesures sur matériel réel aux jalons, contrôles légers CI entre jalons. Aucun élargissement de calendrier décidé ici.

## Socle scientifique réutilisable
[Architecture du Scientific Engine](architecture/science/SCIENTIFIC_ENGINE_ARCHITECTURE.md) et [catalogue des patterns](architecture/ENGINEERING_PATTERN_CATALOGUE.md). Cadrage : frontières et contrats, MCD/MLD V3.2 et dictionnaire V3.2.1 proposés, puis MPD et contrats exécutables ; POC : E5 comparable, tests headless, évaluation ciblée composition/ECS et coût des optimisations selon capacité ratifiée ; après choix moteur : parcours E5, extension E3/E8 si A-04 validé, preuve de réutilisation E6 ; MVP/V1 : compiler, registry, CLI, conformité et validation réelle. Ne pas construire tout le SDK ou un moteur multiphysique généraliste avant preuves. Calendrier et affectations inchangés.

## Baseline de cadrage V2.1
[Note de cadrage V2.1](note-de-cadrage.md) soumise à ratification commune. Distinguer fusion documentaire et sortie de phase Cadrage : les travaux terrain, scientifiques et de preuve restent requis aux jalons. Coordination commerciale SchoolOS proposée sans dépendance technique ou date nouvelle ; TSES et Entitlement partagé à intégrer après revues et tests. MPD et contrats exécutables dans des PR ciblées ultérieures ; aucune modification implicite de D-024.

## Feuille de route technique canonique
La [roadmap Database & Storage v1.0](architecture/data/DATABASE_STORAGE_ROADMAP.md) est le référentiel unique de suivi technique demandé par la cofondatrice : 34 critères de sortie, 12 sous-jalons Storage, identifiants stables, ordre des dix phases, preuves et règle de changement. Cette vue détaillée complète la roadmap produit sans modifier ses jalons ni D-024/D-027. Reprendre l'ID suivant ; toute modification de baseline suit une PR de changement approuvée. POC/science peuvent avancer en parallèle.
