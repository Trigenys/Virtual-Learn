# Scientific Engine Architecture — Expertise Labs (nom candidat)

Version de proposition 1.0 — 2026-12-01. Accord de la cofondatrice pour formalisation ; ratification commune, fiches scientifiques approuvées et preuves de POC nécessaires. D-001, D-012, D-015, D-024 et D-027 restent applicables. A-04 reste une extension proposée. Ce document décrit des responsabilités et des contrats cibles, pas un framework existant ni un choix de langage/ECS/moteur graphique. Voir [données V3](../data/DATA_ARCHITECTURE_V3.md), [fluidité](../quality/END_TO_END_PERFORMANCE.md) et [catalogue de patterns](../ENGINEERING_PATTERN_CATALOGUE.md).

## 1. Vision et frontières
Construire un moteur scientifique générique et embarqué (nom interne proposé : Expertise Scientific Engine), réutilisé par le produit pédagogique Expertise Labs. Un nouveau TP utilisant des lois et capacités déjà validées doit essentiellement assembler des composants, configurations, protocoles et assets. Une nouvelle loi exige du code scientifique revu, des références, des tests et une validation. Aucun objectif de commercialiser le moteur séparément n'est décidé.
Le noyau scientifique doit être testable headless, sans GPU, UI, SQLite, réseau ni API SchoolOS. L'application pilote le moteur via des contrats ; elle gère pédagogie, sessions, utilisateurs, persistance et présentation. Le moteur de rendu consomme des états sémantiques, ne constitue pas l'autorité scientifique. Préférer des modules internes à des processus/services supplémentaires. Ne pas imposer un monorepo, une ABI native, WASM ou un langage commun aux deux prototypes avant comparaison.

## 2. Architecture logique
```mermaid
flowchart TD
    APP[Application et pédagogie] --> API[Scientific Engine API]
    API --> CMD[Command processor]
    CMD --> WORLD[Simulation world]
    WORLD --> SCHED[Scheduler et graphe de tâches]
    SCHED --> SOLVER[Modèles et solveurs spécialisés]
    SOLVER --> METRO[Metrologie et invariants]
    METRO --> PUB[Publication état cohérent]
    PUB --> RENDER[Adaptateur de présentation]
    PUB --> APP
    PUB --> JOURNAL[Journal et snapshot via ports]
    JOURNAL --> PERSIST[Persistance applicative]
    AUTH[SDK authoring et tests headless] --> COMP[Content compiler]
    COMP --> PACK[Packs validés]
    PACK --> WORLD
```
Flux logique, non graphe de dépendances de code. Dépendances du noyau vers abstractions scientifiques seulement ; adaptateurs externes implémentent ses ports. L'API expose création/chargement de world, commande typée, pas de simulation, lecture d'une révision publiée, mesure explicite, capture/restauration, événements et erreurs. L'application ne modifie pas directement les composants actifs. Toute API a une politique de versionnement, limites, erreurs et compatibilité. Séparer contrat canonique et implémentations C#/TS ; éviter deux moteurs de production permanents si une seule stack satisfait le produit.

## 3. Composition ECS-compatible
- Entity : identité locale à un world ; pas de logique métier dans l'identifiant. IDs persistants stables pour preuve et snapshot ; handles compacts et génération pour références runtime recyclées, si utiles.
- Component : données/capacité typée (Electrical, Thermal, Mass, Container, Chemical, Measurement, Display, Interactable, etc.) ; chaque système déclare les composants nécessaires et leurs accès. Composition plutôt que hiérarchies de classes instrument -> sous-instrument.
- System : traitement spécialisé, lecture/écriture déclarées, cadence et dépendances explicites, résultats et erreurs. Le métier scolaire n'utilise pas ECS par défaut.
- Blueprint/Prefab : modèle versionné qui assemble composants, ports, paramètres, variantes, contraintes, ressources et bindings sémantiques ; instance = état mutable propre. Partager définitions immuables (Flyweight), éviter copies des textures et propriétés scientifiques. Prefabs aplatis/validés à l'authoring ; détecter cycles et conflits d'override.
- Capability registry : découverte explicite de capacités et versions, paramètres typés, contrat de compatibilité, fixtures, provenance et licence. Nul besoin de switch universel sur instrument.type. Recherche des composants existants avant nouveau code ; enregistrement explicite, pas de reflection arbitraire sur le chemin critique.
- Exemple : multimètre idéal et DT830B réutilisent mesure, bornes, affichage, calibre, mais paramètres et comportements validés peuvent différer. E6 peut réutiliser les capacités électriques E5 ; E3/E8 vérifient l'extension vers d'autres domaines.
- Candidat : composition simple à tables/collections typées ; comparer ECS complet existant (p. ex. Flecs ou bibliothèque adaptée au langage ; Unity DOTS seulement si pertinent) sur cas réel. Ne pas développer un framework ECS complet from scratch sans démontrer besoin et coût acceptable. Arbitrage par licence, maintenance, portabilité/headless, version, mémoire, accès aux composants, changements structurels, intégration et temps dev. ECS n'est pas une garantie de vitesse pour dix entités.

## 4. Ports physiques, modèles et solveurs
Ports et connecteurs scientifiques inspirés de Modelica/FMI, distincts des ports logiciels :
- ElectricalPort (potentiel, courant, conventions de signe), ThermalPort (température, flux), MechanicalPort (effort, mouvement), FluidPort (pression, débit, composition selon modèle), ChemicalPort (espèces, quantité/flux), OpticalPort et MeasurementPort (observation). Ces familles sont candidates, pas des interfaces universelles figées.
- Chaque port spécifie type, dimensions/unités, orientation, multiplicité, contraintes et modèle de couplage. Connexion compatible seulement ; validation de topologie et conditions aux limites. Ne pas traiter un port de mesure comme un flux conservatif sans modèle instrument.
- Solver Registry : modèles de calcul versionnés, préconditions, variables, tolérances, erreurs, dépendances, policy d'exécution et contrat de capture/reprise. Séparer définition du phénomène, binding dans expérience, configuration initiale, état du solveur et résultats.
- Solveurs spécialisés : électrique DC (E5/E6), thermique, mécanique, chimique, fluides, optique selon fiches approuvées. Privilégier solution analytique lorsqu'adéquate ; pas de solveur universel ni de CFD/molécules coûteuses par défaut. Approximations phénoménologiques documentées et validées. La fidélité scientifique ne varie pas avec la qualité graphique.
- E5 : graphe de bornes, analyse nodale modifiée, convergence et erreurs explicites selon fiche encore à valider. Distinguer changements de topologie et paramètres ; réutiliser matrice symbolique/factorisation seulement si conditions mathématiques le permettent. Prendre en compte évolution temporelle du modèle (p. ex. grillage de lampe), même si circuit statique.
- Dependency Graph : invalider dépendances réellement affectées, versionner caches, éviter recalcul global ; DAG de tâches seulement. Les boucles scientifiques sont légitimes, traiter systèmes couplés par solveur/itérations compatibles (SCC, convergence, limites), jamais casser la physique pour obtenir un DAG.
- Simulation Islands : partition candidate en sous-systèmes indépendants, inclure tous couplages/conditions partagées et revalider après changement structurel. Une partition incorrecte est une erreur scientifique. Paralléliser seulement si bénéfice mesuré, résultat compatible et pas de surabonnement.

## 5. Execution model et temps réel souple
Séparer temps monotone (durées), UTC (audit), temps scientifique (évolution), révision d'état et séquence de commande. Aucun ordre causal fondé exclusivement sur horloge Windows.
Cadences indépendantes : rendu 30 FPS cible historique, 60 FPS recommandé à mesurer ; interaction événementielle ; électrique statique sur invalidation ; dynamique pas fixe/adaptatif validé ; métrologie selon modèle instrument ; persistance sur événements et échéance ; réseau asynchrone/plafonné.
Phases proposées :
1. Collecte d'entrées et commandes bornées, feedback immédiat distingué d'un résultat calculé.
2. Validation des commandes, références, permissions et préconditions.
3. Mise à jour cohérente des composants/topologie à une frontière sûre ; rollback/rejet si invalide.
4. Détection des dépendances, planification des tâches et îlots.
5. Calcul des modèles/solveurs, synchronisation aux points de couplage, tolérances et limites de convergence.
6. Métrologie, validation des invariants, publication atomique d'une révision cohérente.
7. Événements scientifiques confirmés, présentation et progression.
8. Capture des preuves et demande de persistance via ports asynchrones, sans attente bloquante du rendu.
Déclarer SystemVersion, ComponentAccess, SystemDependency et CouplingPolicy ; ensembles lecture/écriture, ordre stable pour conflits et dépendances ; opérations structurelles aux barrières. Déterminisme logique avant parallélisme. Limiter workers/jobs, travail en vol et rattrapage pour éviter spiral of death. Si temps scientifique retarde, rendre état dégradé explicite ; jamais sauter un pas nécessaire sans politique scientifique validée. Pas de hard real-time promis sur Windows.
Un bus interne de commandes/événements typés est fondamental ; ne pas diffuser chaque frame ni laisser abonnés arbitraires modifier état pendant le calcul. Séparer événements internes d'invalidation et événements publics confirmés. Synchronisme ordonné lorsque nécessaire, asynchronisme borné pour consommateurs indépendants ; erreurs d'abonné isolées, ordre causal documenté. Une commande rejetée ne produit pas un événement de réussite.

## 6. Mémoire, publication et fluidité
- Data-Oriented Design local aux chemins critiques : AoS simple initialement ; SoA/tableaux typés/stockage contigu lorsque profilage justifie. Identifiants compacts, séparation hot/cold et statique/dynamique. Ne pas forcer DOD aux données scolaires.
- Buffers réutilisables et préallocation de workspace selon capacité réelle ; pooling borné, reset vérifié, handles générationnels, arènes par world si bénéfice. Libération déterministe des ressources natives/3D et ownership explicite. Mesurer allocations, GC, peak RAM et coûts de copies.
- Etat de travail distinct de l'état publié. Snapshot/projection immuable compacte ou double buffering candidat ; un buffer n'est jamais recyclé tant qu'un lecteur le possède. Si consommateur lent, politique bornée (coalescing des projections remplaçables, pas de perte de preuve durable), ne pas multiplier buffers illimités. Pas de duplication complète de scène 3D. Publication de révision atomique, pas de lecture partielle de variables liées.
- Dirty flags/change detection et mémoïsation uniquement avec clés complètes et invalidation exacte ; vérifier contre calcul de référence complet. Réserver lazy initialization aux capacités rares, préchauffer ce qui évite hitch initial.
- Chemin critique : zéro SQL/frame, pas d'I/O bloquante, pas de compilation lourde/GC évitable ni attente synchrone. Respecter [standard end-to-end](../quality/END_TO_END_PERFORMANCE.md) : 4 Go, double cœur, GPU intégré/HDD cible à confirmer ; mesurer frame pacing, input-to-present, contention, peak RAM, et latences bout en bout. Les budgets sont des hypothèses, non des résultats.

## 7. State engine, journal et replay
Séparer Attempt pédagogique, SimulationRun scientifique (nouveau run sur reset substantiel), ExecutionEpoch (nouvelle génération lors de reprise susceptible de remonter l'état), StateIdentity = (run_id, execution_epoch_id, revision_number), Checkpoint et MeasurementEvidence. Ne jamais réutiliser une identité d'état divergent. ReadingToken identifie l'indication instrumentale présentée et son contexte immuable borné ; capture valide ce token, jamais substitution par une valeur plus récente. Une preuve de mesure reste interprétable après nettoyage d'un checkpoint, sans persister chaque état intermédiaire. Enregistrer provenance exacte, version modèle/pack/solveur, état instrumental, unité et indication observée.
- Scientific Event Journal : commandes acceptées, événements significatifs, séquences, temps scientifique, IDs, paramètres et entrées non déterministes utiles. Journal sélectif : seules données pédagogiques ou nécessaires à reprise/replay. Si le journal ne couvre pas toutes les entrées, ne pas promettre replay exact.
- Event Sourcing uniquement sur agrégats pour lesquels un flux exhaustif d'événements constitue la source de vérité ; snapshots accélèrent reconstruction, mais ne remplacent pas l'historique nécessaire. Choisir le périmètre par ADR. Ne pas appeler tout audit log Event Sourcing.
- Pour solveurs complexes, checkpoint cohérent + événements/entrées nécessaires après checkpoint ; capture de l'état PRNG, temps et valeurs numériques intermédiaires. Distinguer replay d'entrée, reprise fidèle et comparaison scientifique dans tolérances ; pas de déterminisme bit à bit inter-langages annoncé.
- Persistance et réception LAN atomiques via architecture V3 ; absence d'ACK avant commit. Journal et files bornés par politique de rétention compatible avec preuve et replay ; export reproductible anonymisé. CRDT réservé à collaboration admissible (p. ex. notes), pas de fusion automatique de graphes scientifiques officiels ; autorité contrôlée. Pas de Kafka ni microservices obligatoires sur postes. Actor model éventuellement pour concurrence isolée, à comparer.

## 8. SDK, authoring et pipeline de contenu
Source éditable JSON/YAML validée -> résolution de références/versions -> validation scientifique et dimensionnelle -> validation d'assets/licences et budgets -> préparation/baking -> pack signé immuable -> installation vérifiée -> chargement ciblé en runtime. DSL déclaratif initial, pas de langage généraliste ni exécution de code arbitraire dans un pack.
- Contrats canoniques : composants, ports, modèles, commandes, événements, mesures, packs, snapshots et erreurs ; générer types/validateurs/docs lorsque bénéfique (JSON Schema, Protobuf selon usage à évaluer). Unités et tolérances explicites ; tests compatibilité et migrations. Pas de génération automatique de lois scientifiques validées à partir d'un schéma.
- Registry versionné et recherche par capacité ; chaque entrée comporte source, schéma de paramètres, conditions de validité, fixtures, compatibilité, droits d'actifs et bindings. Une correction produit une version, pas de modification silencieuse d'anciens packs.
- Content compiler : vérification des cycles de dépendances, versions, contraintes de taille et complexité après décompression, compatibilité cible, signatures/manifeste ; dernière version fonctionnelle conservée lors d'un échec. Compiler en production, non sur chaque PC au lancement. ResolvedDependencyManifest fige la clôture transitive ; RunExecutionManifest fige runtime, versions et paramètres effectifs. Reproduction selon couverture et conditions déclarées.
- Pipeline incrémental : empreintes transitives des sources, paramètres, dépendances, versions outils/plateforme ; cache borné, revalidation après changement de composant commun, build reproductible dans limites documentées. Ne pas reconstruire moteur complet pour un asset seul ; tests impact-aware + régression aux jalons. Outils/format build à choisir, pas de Bazel imposé.
- Headless CLI cible (interfaces indicatives) : validate E5, simulate E5 --seed 42, test E5, replay <recording>, benchmark E5. Exécuter noyau/fixtures sans moteur graphique, DB ou réseau. CLI légère avant workbench visuel complet ; inspecteur instrument (paramètres, mesure, affichage, erreurs, cas limites) sur demande. Pas de dépendance du produit scolaire envers SDK d'authoring.
- Semantic Rendering Bindings : résultats scientifiques -> représentation (p. ex. puissance/état de lampe -> émission, matériau/animation). Adaptateurs Unity/Babylon spécifiques ; aucune équation métier dans shader/UI. Une interaction graphique produit une commande, pas une mutation directe d'état scientifique. Les détails visuels s'adaptent sans altérer science, lisibilité ou états.

## 9. Validation scientifique et efficacité
Fiche et critères pédagogiques validés avant implémentation (D-001). Référence analytique et, si approprié, outil indépendant (p. ex. ngspice DC, version/options consignée) ; ne pas supposer qu'un outil externe constitue preuve absolue. Cas golden approuvés, property-based dans domaines valides, differential, metamorphic, transitions d'état, tests de non-convergence, replay/reprise, invariants dimensionnels et conservation, qualité graphique indépendante. Tester contrat et erreurs des capacités, instances multiples, réutilisation entre packs. Les tests rapides doivent s'exécuter headless ; validation du rendu et des délais sur PC physique.
Mesurer temps dev (authoring, code, validation, builds), part de capacités préexistantes réellement réutilisées, nouvelles lois nécessaires, duplication, temps de tests, taille des packs, coût de chargement, allocations et performances. Définir dénominateurs (capacités requises vs déjà validées, effort tracé et périmètre comparable). E5 référence ; E6 réutilisation électrique ; E3/E8 sondes d'extension sous A-04. Ne pas promettre de ratio de réutilisation avant observation, ni optimiser pour métrique de lignes de code.

## 10. Roadmap et gates
Fondations proposées dès conception : composition ECS-compatible, prefabs, ports typés, registre capacités/solveurs, modèles/états/rendu séparés, événements ordonnés, contrats versionnés, DSL déclaratif, headless tests. Préparer contrats avec référent scientifique.
POC historique : E5 minimal identique Unity/Babylon, fiche validée, critères D-015/D-024. Comparer ECS léger/existant si timebox et charge ratifiées, instrumenter SoA/AoS, invalidation, publication, journal/replay et parallélisation uniquement sur scénarios pertinents. Pas de POC multiphysique complet doublé. A-04 après ratification : E5 complet, sondes E3/E8, LAN minimal ; vérifier réutilisation E6 au développement correspondant.
MVP/V1 : industrialiser compiler/CLI/registry, sécuriser cycle de vie, conformance et résilience ; workbench graphique, modules externes, couplage multiphysique avancé et collaboration selon besoins et preuves. Pas de nouvelle date imposée.
ADR à produire : représentation ECS et choix bibliothèque, exécution/ordonnancement, modèle de ports et solveurs, journal/replay, format de pack/contrats. Critères : preuves scientifiques, fluidité réelle, complexité et effort, licences, maintenance, compatibilité et coût ressources. MCD V3.2 puis MLD/dictionnaire (#35/#36) doivent représenter les frontières engine, pas mapper chaque composant à une table. Aucun développement non validé.
Responsabilités opérationnelles existantes : #8/#9/#27 noyau scientifique et composants ; #26/#35/#36 architecture, données et contrats ; #28 outillage ; #17/#19/#24/#29 validation et performance partagées. Revue conjointe des interfaces et choix moteur, aucune réaffectation.

## Références de conception
- Gazebo ECS et phases : https://gazebosim.org/api/sim/ ; https://gazebosim.org/api/sim/8/createsystemplugins.html
- MuJoCo modèle/état/mémoire : https://mujoco.readthedocs.io/en/stable/programming/simulation.html
- Unity Entities et baking : https://docs.unity3d.com/Packages/com.unity.entities@1.0/manual/baking.html ; https://docs.unity3d.com/Manual/JobSystem.html
- Flecs : https://www.flecs.dev/flecs/md_docs_2PrefabsManual.html
- Modelica et FMI : https://modelica.org/ ; https://fmi-standard.org/docs/3.0.2/
- Bevy : https://docs.rs/bevy_ecs/ ; PhysX : https://nvidia-omniverse.github.io/PhysX/
- ngspice : https://ngspice.sourceforge.io/docs.html ; SUNDIALS : https://sundials.readthedocs.io/
- PhET : https://github.com/phetsims/phet-info ; Bazel : https://bazel.build/
- Event sourcing : https://learn.microsoft.com/azure/architecture/patterns/event-sourcing
Ces références inspirent des mécanismes ; elles ne démontrent ni la compatibilité du matériel cible ni les performances d'Expertise Labs.

## Complément V3.2 — cohérence d'exécution
Voir [MCD V3.2](../data/CONCEPTUAL_DATA_MODEL.md) et [revue de cohérence](../data/MCD_V3_2_CONSISTENCY_REVIEW.md). Génération d'exécution durable avant preuve, token de lecture opaque avec expiration, accès aux composants et couplages explicites, provenance résolue, reprise sans collision de révision. Pas de nouvelle table SQL par frame. Différencier preuve durable, historique et capacité de rejeu. Tests de machine à états, property-based, differential et fault injection ; model checking ciblé candidat, non exécuté. Les choix restent proposés.
