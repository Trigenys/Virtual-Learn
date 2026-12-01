# Engineering Pattern Catalogue — Expertise Labs

Proposition 1.0, 2026-12-01. Accord de la cofondatrice pour formalisation documentaire ; ratification conjointe et preuves requises. Référence : [Scientific Engine Architecture](science/SCIENTIFIC_ENGINE_ARCHITECTURE.md), [V3 données](data/DATA_ARCHITECTURE_V3.md), [fluidité end-to-end](quality/END_TO_END_PERFORMANCE.md). Catalogue de choix motivés, pas une liste de patterns à implémenter partout.

Statuts : F = fondation de conception proposée ; E = expérimentation à timeboxer et mesurer ; P = progressif, déclenché par besoin ; X = à éviter par défaut. F ne signifie pas choix de framework ratifié. Toute nouveauté de périmètre POC dépend d'A-04 et du calendrier commun.

## 1. Composition, réutilisation et frontières
| Pattern | Statut | Usage / preuve attendue | Risque à éviter |
|---|---|---|---|
| ECS-compatible composition | F | Entités et composants typés, systèmes par capacité ; réutiliser instrument dans deux TP | Hiérarchie d'héritage profonde, ECS pour CRUD |
| ECS complet / archetype / sparse set | E | Comparer composition légère et bibliothèque existante, mutation structurelle et requêtes sur charge représentative | Coût framework, migration, surabstraction pour dix objets |
| Prefab / Blueprint | F | Définition versionnée, instanciation et overrides validés, variations multimètre | Cycles, propagation rétroactive de modifications |
| Capability / Interface Segregation | F | Capacités physiques typées et paramètres explicites, extension sans switch central | Interface universelle, réflexion coûteuse |
| Registry / Factory | F | Composants et solveurs versionnés, découverte explicite, instanciation validée | Service locator global, code arbitraire par pack |
| Abstract Factory / Composite | P | Familles réellement cohérentes, composants composés | Classes d'usine redondantes |
| Strategy / Module | F | Algorithmes spécialisés et variantes interchangeables sous contrat | Plugins non vérifiés, généralisation prématurée |
| Ports & Adapters | F | Headless core sans dépendance rendu/DB/réseau | Abstraction autour de chaque fonction triviale |
| Anti-Corruption Layer | P | Contrats externes SchoolOS si intégration ratifiée | Base partagée, IDs externes comme PK internes |

## 2. Calcul et exécution scientifique
| Pattern | Statut | Usage / preuve attendue | Risque à éviter |
|---|---|---|---|
| Typed Physical Ports & Connectors | F | Grandeurs, signes, unités, règles de connexion et conservation | Couplage faux, assimilation de mesure à flux |
| Solver Registry / analytical fast path | F | Solveur adapté, version, tolérances et erreurs ; cas analytiques indépendants | Solveur universel, simplification non validée |
| Dependency Graph | F | Dépendances explicites ; cycles physiques traités par solveurs | DAG imposé aux équations cycliques |
| Incremental Computation / Dirty Flags | E | Invalidation exacte et comparaison au calcul complet | Résultats périmés, coût graphe supérieur au calcul |
| Memoization / numerical structure reuse | E | Clés/version et réutilisation valide des matrices selon topologie/paramètres | Cache invalide, réutilisation de factorisation erronée |
| Simulation Islands | E | Indépendance démontrée, repartition après connexions | Couplages cachés ignorés |
| System Scheduler / Job Graph | F | Ordre, lecture/écriture, barrières et erreurs définis ; d'abord simple | Parallélisme non déterministe, scheduler monolithique |
| Bounded parallelism / Actor Model | E | Gain mesuré sur double cœur, acteurs spécialisés si bénéfice | Thread/processus par instrument, boîte aux lettres infinie |
| Multi-Rate / event-driven simulation | F | Temps scientifique distinct de FPS ; cadences par modèle | Calcul par frame ou saut de temps non validé |
| Adaptive integration / co-simulation | P | Nécessité physique, stabilité, convergence, tolérance | Changement de fidélité selon charge CPU |
| Command / State Machine | F | Intentions validées, transitions documentées, état publié cohérent | Mutations directes depuis UI, statut fourre-tout |
| Typed Event Bus / Observer | F | Ordre explicite, événements internes vs confirmés, débit plafonné | Bus totalement asynchrone, fanout infini, reentrance |

## 3. Runtime, mémoire et ressources
| Pattern | Statut | Usage / preuve attendue | Risque à éviter |
|---|---|---|---|
| Data-Oriented Design / hot-cold split | F | Etat dynamique compact, définitions immuables partagées | Optimiser à l'aveugle l'ensemble des entités métier |
| AoS vs SoA / typed arrays | E | Mesurer accès, cache, allocations sur solveur représentatif | Transformation coûteuse pour petit N |
| Flyweight | F | Définitions/ressources immuables communes ; instances propres | Etat mutable partagé accidentellement |
| Pool / workspace preallocation | E | Bornes, reset et ownership ; mesurer GC/temps | Pool illimité, rétention mémoire |
| Memory Arena / generational handles | E | Durée de vie world, références invalidées | Pointeurs périmés, fragmentation, complexité native |
| Lazy load / bounded cache | F | TP actif seulement, preload opportuniste, libération | Hitch au premier usage, cache sans quotas |
| Atomic publication / immutable view | F | Lecture d'une révision cohérente, pas de lecture partielle | Verrou global sur rendu |
| Double buffering / ring buffer | E | Publication bornée, ownership et tests lecteur lent | Réutilisation prématurée, copie monde entier |
| Backpressure / bounded queue / fairness | F | Limites éléments+octets, priorités et deadlines, saturation explicite | Perte silencieuse, starvation, retry storm |
| Adaptive visual fidelity / hysteresis | F | Qualité visuelle réglable sans science altérée | Oscillations, graduations illisibles |
| Semantic rendering adapter | F | Rendu consomme puissance/mesure/état, ne calcule pas la science | Equations dans shader, duplication moteur |

## 4. Etat, résilience et interopérabilité
| Pattern | Statut | Usage / preuve attendue | Risque à éviter |
|---|---|---|---|
| Snapshot / checkpoint | F | Reprise cohérente, version modèle/pack/PRNG, révision durable | Capture mutable, coût copie intégrale |
| Scientific Event Journal / replay | F/E | Contrat journal dès conception, preuve replay limitée aux entrées effectivement enregistrées | Confondre audit et replay exact |
| Selective Event Sourcing | E | Agrégat identifié, événements source de vérité, reconstruction/compaction sûres | Event sourcing intégral de tous les objets |
| CQRS logique / read model | F/P | Requêtes DTO ; projection dashboard seulement si nécessaire | Deux DB/services par défaut, projection périmée |
| Transactional Inbox/Outbox | F | Commit soumission+outbox, réception idempotente+inbox, ACK durable | Dual write, exactly-once transport promis |
| Single Writer Authority / fencing | F | Epoch, neutralisation ancien propriétaire, reprise explicite | Split-brain, promotion sur heartbeat seul |
| Retry backoff + jitter | F | Quotas, fenêtres de replay, expiration et déduplication | Retransmissions synchronisées illimitées |
| CRDT | P | Notes/édition collaborative avec règles de fusion validées | Fusion automatique d'état scientifique officiel |
| Kafka / microservices | X/P | Seulement futur besoin central démontré, jamais prérequis poste élève | Infrastructure lourde, dépendance Internet |
| Content-addressed storage / signed manifest | F | Intégrité, activation contrôlée, quotas, rétention référencée | Hash assimilé à signature, GC destructeur |

## 5. Productivité de développement et authoring
| Pattern | Statut | Usage / preuve attendue | Risque à éviter |
|---|---|---|---|
| Declarative DSL | F | JSON/YAML initial validé, composition de TP, unités typées | Langage généraliste ou scripts arbitraires |
| Content Compiler / baking | F | Validation et préparation amont, pack prêt à charger | Recompiler sur PC d'école |
| Schema-driven development / code generation | F/E | Contrats canoniques, génération types/validateurs si utile, tests C#/TS | Génération d'algorithmes scientifiques sans revue |
| Incremental build / content cache | F | Empreinte transitive, builds ciblés, invalidation complète | Cache périmé, full rebuild systématique |
| Headless engine / CLI | F | Fixtures et simulation indépendantes de GPU/DB/LAN | Tests nécessitant toujours moteur 3D |
| Component Workbench | P | CLI/inspecteur minimal d'abord, UI dédiée si ROI | Construire un éditeur complet avant E5 |
| Reference implementation / conformance | F | Oracle analytique ou outil indépendant, golden/property/differential/metamorphic/replay tests | Attendus calculés par même implémentation, comparaison hors domaine |
| Versioned compatibility contract | F | Version modèle, contenu, API, protocole, snapshot ; migrations | Rupture silencieuse, cache global de latest |

## 6. Antipatterns et contrôles
Interdire par défaut : N+1 et chatty I/O, SQL par frame, God Object, global lock long, requêtes DB dans solveur, full-state serialization sans mesure, polling/ retry storms, unbounded queue/cache, dual write, last-write-wins aveugle, false async, EAV universel, accès SQL partagé entre produits, dependency cycles de code, copies de lois scientifiques, simulation couplée au FPS, replay non reproductible présenté comme exact, tests sur PC dev seuls. Un pack valide peut rester trop complexe : quotas et budgets avant activation.
Pour chaque exception, ADR ou justification de PR avec scénario, mesure, alternative et plan de contrôle. Ne pas imposer une couche ou un pattern sans problème identifié.

## 7. Critères de sélection et preuves
- Scientific V&V : fixtures approuvées, unités, domaine valide, conservation et convergence, comparaison référence indépendante, cas limites, égalité dans tolérances après reprise.
- Runtime : frame-time p95/p99, hitches, latence interaction, CPU/GPU/RAM/allocations/GC, charge, temps de compilation et chargement ; mêmes conditions E5 pour comparatif. Mesurer effets positifs ET surcoûts du pattern.
- Dev : temps d'authoring/code/tests/build, composants et capacités existantes utilisés / requis, dépendances touchées, régressions transversales. E5 baseline, E6 preuve réutilisation, E3/E8 extension (A-04). Ne pas confondre lignes de code et productivité.
- Résilience : transitions, fault injection, récupération, replay compatible, queues saturées, lecteur lent, disque plein, LAN perdu ; aucune perte silencieuse.
- Bibliothèques : licence/transitive dependencies, maintenance, compatibilité legacy, headless, portabilité, taille, risque de lock-in, coût d'intégration. Décisions par ADR après POC, pas de promesse de benchmark réussi.
Gates AppFactory : contrôles ciblés headless/contrats par PR, tests complets aux jalons, banc matériel physique distinct du CI cloud. Chaque PR touchant moteur/contrat justifie réutilisation avant duplication. Une fonctionnalité terminée doit respecter les invariants scientifiques et de fluidité.

## 8. Phasage proposé
Conception : F, contrats, fiches validées, testability et budgets. POC historique : E5 minimal comparable, expériences E timeboxées selon capacité et ratification, pas de framework complet anticipé. Extension A-04 : parcours E5, sondes E3/E8, LAN minimal. MVP/V1 : industrialisation compiler/registry/CLI, preuve E6, rétention/recovery et charge. P : uniquement sur besoin démontré. Ce catalogue ne modifie ni affectations ni calendrier.
Références et bibliothèques candidates : voir [architecture moteur](science/SCIENTIFIC_ENGINE_ARCHITECTURE.md). 
