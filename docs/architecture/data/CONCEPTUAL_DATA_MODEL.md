# Modèle conceptuel de données V3.2 — Expertise Labs

**Statut : PROPOSÉ — non ratifié.** Version de travail du 2026-12-01, révisée après audit structurel V3.1. Accord de la cofondatrice pour déposer la proposition et poursuivre sa revue ; accord commun, validation scientifique, arbitrages métier et preuves expérimentales restent nécessaires. Ce document ne constitue ni un MLD définitif, ni une migration SQL, ni une autorisation de développement scientifique (D-001). D-001 à D-028 et le périmètre POC historique restent applicables ; A-04 reste proposé.

Références : [architecture moteur](../science/SCIENTIFIC_ENGINE_ARCHITECTURE.md), [catalogue des patterns](../ENGINEERING_PATTERN_CATALOGUE.md), [architecture données V3](DATA_ARCHITECTURE_V3.md), [fluidité](../quality/END_TO_END_PERFORMANCE.md), [invariants et cycles de vie](DOMAIN_INVARIANTS.md). [Registre de revue V3.2](MCD_V3_2_CONSISTENCY_REVIEW.md). Issue #35, contrats #36.

## 1. Principe et périmètre
Une expérience compose des capacités scientifiques versionnées ; elle n'est pas l'unité fondamentale de construction du moteur. Le MCD est indépendant du langage, du framework ECS et du SGBD. Neuf contextes conceptuels : Scientific Knowledge, Component Library, Model & Solver Registry, Experiment Authoring (dont Curriculum), Content Distribution, Simulation & Execution, Classroom Management, Learning & Assessment, Synchronization & Operations (dont installation, licences et interopérabilité). Aucun contexte n'impose une base ou un service distinct. Le noyau headless fonctionne sans DB, UI, GPU, réseau ou SchoolOS.
Les diagrammes utilisent Mermaid ER (cardinalités 0..1, 1, 0..N, 1..N). Relations décrites au niveau conceptuel ; les minimums de publication ne s'appliquent pas nécessairement à un brouillon. Les associations et value objects ne deviennent pas automatiquement des tables. Les règles textuelles complètent les cardinalités ; les contraintes conditionnelles et transversales ne sont pas toutes exprimables graphiquement.

## 2. Scientific Knowledge et métrologie
```mermaid
erDiagram
    DIMENSION ||--o{ PHYSICAL_QUANTITY : qualifie
    DIMENSION ||--o{ UNIT : qualifie
    PHYSICAL_QUANTITY ||--o{ QUANTITY_UNIT : autorise
    UNIT ||--o{ QUANTITY_UNIT : exprime
    PHYSICAL_QUANTITY ||--o{ QUANTITY_SPECIFICATION : contraint
    MATERIAL ||--o{ MATERIAL_VERSION : versionne
    SUBSTANCE ||--o{ SUBSTANCE_VERSION : versionne
    MATERIAL_VERSION ||--o{ MATERIAL_PROPERTY : possede
    SUBSTANCE_VERSION ||--o{ SUBSTANCE_PROPERTY : possede
    QUANTITY_SPECIFICATION ||--o{ MATERIAL_PROPERTY : type
    QUANTITY_SPECIFICATION ||--o{ SUBSTANCE_PROPERTY : type
    REACTION_DEFINITION ||--o{ REACTION_VERSION : versionne
    REACTION_VERSION ||--|{ REACTION_PARTICIPANT : implique
    SUBSTANCE_VERSION ||--o{ REACTION_PARTICIPANT : participe
```
- Dimension : vecteur dimensionnel ; Quantity : sémantique scientifique, même si dimensions identiques (énergie et couple ne sont pas interchangeables). Unit : code stable, transformation vers référence, précision et type (affine lorsque nécessaire). QuantityUnit : compatibilité explicite N:M, ne pas confondre unité et grandeur. UCUM candidat pour codage, SI pour référence ; température absolue et différence traitées distinctement.
- QuantitySpecification : type, domaine, limites, unité de référence et statuts. ScientificConstant : valeur versionnée et provenance. ScientificReference : source et version/page/section si connue. ApplicabilityCondition : hypothèses, domaine de validité, température/pression/phase si pertinent.
- MaterialVersion/SubstanceVersion : propriétés versionnées et conditionnelles ; valeur constante, table, fonction enregistrée ou référence exacte à ModelVersion ; unité et source obligatoires selon modèle. Ne pas autoriser code arbitraire. Une propriété peut avoir plusieurs conditions, politique de sélection déterministe et non ambiguë. Réaction : participants et rôles, coefficients/conditions, modèle et validation conservation selon domaine. Aucune formule de réaction générique imposée.
- MeasurementSpecification : grandeur, fonction instrument, plages/calibres, résolution, arrondi, précision, incertitude (distinctes), limites, indication spéciale, conditions et modèle instrumental versionnés. Les unités d'affichage et de stockage peuvent différer si conversion explicite. Ne pas inventer un zéro pour erreur ou dépassement ; une indication réelle de zéro demeure possible selon fiche validée.
- Définition publiée immuable ; référence à version exacte, jamais latest. Pas de copie de propriétés communes dans chaque instance. Chargement limité au graphe de connaissances effectivement nécessaire.

## 3. Component Library — composition ECS-compatible
```mermaid
erDiagram
    COMPONENT_DEFINITION ||--o{ COMPONENT_VERSION : versionne
    COMPONENT_VERSION ||--o{ COMPONENT_FIELD : declare
    SYSTEM_DEFINITION ||--o{ SYSTEM_VERSION : versionne
    SYSTEM_VERSION ||--o{ COMPONENT_ACCESS : declare
    COMPONENT_VERSION ||--o{ COMPONENT_ACCESS : cible
    SYSTEM_VERSION ||--o{ SYSTEM_DEPENDENCY : source
    SYSTEM_VERSION ||--o{ SYSTEM_DEPENDENCY : cible
    CAPABILITY_PROVIDER ||--o{ PROVIDER_SYSTEM : exige
    SYSTEM_VERSION ||--o{ PROVIDER_SYSTEM : fournit
    CAPABILITY_DEFINITION ||--o{ CAPABILITY_VERSION : versionne
    CAPABILITY_VERSION ||--o{ CAPABILITY_PROVIDER : specifie
    COMPONENT_VERSION ||--o{ CAPABILITY_PROVIDER_MEMBER : contribue
    CAPABILITY_PROVIDER ||--|{ CAPABILITY_PROVIDER_MEMBER : exige
    COMPONENT_VERSION ||--o{ PORT_DEFINITION : expose
    PORT_TYPE_VERSION ||--o{ PORT_DEFINITION : type
    ENTITY_BLUEPRINT ||--o{ BLUEPRINT_VERSION : versionne
    BLUEPRINT_VERSION ||--|{ BLUEPRINT_COMPONENT : assemble
    COMPONENT_VERSION ||--o{ BLUEPRINT_COMPONENT : configure
    BLUEPRINT_VERSION ||--o{ BLUEPRINT_VARIANT : specialise
```
ComponentDefinition = identité d'une famille typée ; ComponentVersion = schéma de données, champs statiques/dynamiques/dérivés, contraintes, dépendances, provenance. ComponentField : type, unité, valeurs, politique de mutabilité, rôle de sauvegarde. CapabilityVersion = aptitude/contrat ; CapabilityProvider = recette d'un ou plusieurs composants/systèmes compatibles, pas nécessairement un seul composant. BlueprintVersion = prefab versionné ; BlueprintComponent = slot identifiable (plusieurs instances du même type possibles si modèle autorise), configuration de version exacte, paramètres et ports. BlueprintVariant = overrides déclaratifs limités. Le compiler aplatit et valide, détecte cycles de composition et conflits. Un blueprint publié possède au moins un composant ; les drafts peuvent être incomplets.
Les familles Electrical, Thermal, Mass, Container, Measurement, Chemical, Display, Interactable sont des illustrations, non des capacités toutes obligatoires. Un même composant peut être partagé comme définition immuable mais jamais comme état mutable d'instances indépendantes. Les systèmes déclarent les accès et comportements, ne déduisent pas les lois d'un nom de type instrument. SystemVersion, ComponentAccess et SystemDependency déclarent phases, accès et ordre ; CouplingPolicy définit les échanges physiques. Le compiler valide providers et conflits d'écriture identifiables ; le scheduler gère dépendances dynamiques, accès disjoints et réductions explicites. Une variable a un traitement autorisé par phase par défaut. Rendu et animation ont des SemanticBinding versionnés distincts du noyau scientifique ; aucun calcul métier dans shader/UI.
Exemple : résistance R1/R2/R3 avec paramètres 47/100/220 ohms, même prefab, états indépendants ; modèle DT830B et instrument idéal partagent des capacités avec variantes validées. E6 réutilise les capacités électriques d'E5, E3/E8 testent l'extensibilité selon A-04.

## 4. Ports et connectivité
```mermaid
erDiagram
    PORT_TYPE ||--o{ PORT_TYPE_VERSION : versionne
    PORT_TYPE_VERSION ||--|{ PORT_VARIABLE : declare
    CONNECTION_RULE ||--|{ CONNECTION_RULE_ROLE : contraint
    PORT_TYPE_VERSION ||--o{ CONNECTION_RULE_ROLE : accepte
    COMPONENT_INSTANCE ||--o{ PORT_INSTANCE : expose
    PORT_DEFINITION ||--o{ PORT_INSTANCE : instancie
    SIMULATION_WORLD ||--o{ CONNECTION : contient
    CONNECTION ||--|{ CONNECTION_ENDPOINT : relie
    PORT_INSTANCE ||--o{ CONNECTION_ENDPOINT : participe
    CONNECTION_RULE ||--o{ CONNECTION : gouverne
```
PortTypeVersion : contrat de grandeurs, orientations, multiplicités, conventions, échanges ; PortVariable : dimension et rôle potentiel/flux/observation selon modèle. ConnectionRule : règles d'association entre plusieurs types et rôles, arité, conventions de signe, contraintes et conservation. Les endpoints d'une connexion scientifique effective sont au minimum deux, sauf type explicitement défini comme condition aux limites ; un brouillon de câble non connecté est un état d'interaction, pas une connexion physique effective. Le nombre de connexions par port dépend de la règle. Les endpoints doivent appartenir au même world actif, à des composants existants et à des ports compatibles, avec identités uniques et sans référence recyclée.
Distinguer connexion manipulée (câble, liaison), topologie scientifique dérivée (nœuds, contraintes, graphe), et graphe des tâches. Les nœuds électriques sont calculés en RAM, non reconstitués par SQL. Les cycles physiques sont légitimes. Un changement de topologie invalide les structures pertinentes ; changement de paramètre peut réutiliser la structure selon mathématiques. Les partitions/îlots dérivés respectent tous couplages. Les ports de mesure ne sont pas assimilés automatiquement à des ports conservatifs.

## 5. Model & Solver Registry
```mermaid
erDiagram
    SCIENTIFIC_MODEL ||--o{ MODEL_VERSION : versionne
    MODEL_VERSION ||--|{ VARIABLE_DEFINITION : declare
    MODEL_VERSION ||--|| EXECUTION_POLICY : regit
    MODEL_VERSION ||--o{ VALIDATION_FIXTURE : verifie
    SOLVER_DEFINITION ||--o{ SOLVER_VERSION : versionne
    MODEL_VERSION ||--o{ SOLVER_COMPATIBILITY : accepte
    SOLVER_VERSION ||--o{ SOLVER_COMPATIBILITY : implemente
    EXPERIMENT_VARIANT ||--o{ MODEL_BINDING : configure
    MODEL_VERSION ||--o{ MODEL_BINDING : utilise
    MODEL_BINDING ||--o{ PARAMETER_BINDING : parametre
    MODEL_BINDING ||--o{ BINDING_TARGET : cible
```
ModelVersion = phénomène, équations/contrat, entrées/sorties/état, domaine de validité, hypothèses, tolérances et références. SolverVersion = algorithme exécutable enregistré, version précise et environnement compatible. SolverCompatibility = compatibilité démontrée modèle/solveur avec conditions, fixtures et limitations. ModelBinding = utilisation d'un modèle versionné dans variante, paramètres et cibles (slots/ports/sous-système), choix de solveur exact ou politique de sélection versionnée ; résolution doit produire une combinaison autorisée avant run. ParameterBinding = valeurs typées/ unités et sources. VariableDefinition : type, dimension, initialisation, mode d'accès. ExecutionPolicy : calcul événementiel/statique/dynamique, pas et événements discrets, lectures/écritures, couplages, convergence et limites. Une policy peut être un value object immuable du modèle ; les politiques effectives et solveurs sélectionnés sont figés dans la provenance du run.
ValidationFixture : conditions d'entrée, oracle indépendant, tolérances, références et résultats attendus ; publication requiert validations adéquates, non juste présence d'une fixture. E5 : DC/MNA, erreurs explicites et évolution temporelle de lampe selon fiche à valider ; E3/E8 ne sont pas contraintes à l'électricité. Compatibilité n'implique pas égalité bit à bit entre plateformes.

## 6. Curriculum et Experiment Authoring
```mermaid
erDiagram
    EDUCATION_SYSTEM ||--o{ CURRICULUM : organise
    CURRICULUM ||--o{ CURRICULUM_VERSION : versionne
    CURRICULUM_VERSION ||--o{ CURRICULUM_UNIT : contient
    GRADE_LEVEL ||--o{ CURRICULUM_UNIT : niveau
    SUBJECT ||--o{ CURRICULUM_UNIT : discipline
    CURRICULUM_UNIT ||--o{ LEARNING_OBJECTIVE : cible
    EXPERIMENT ||--o{ EXPERIMENT_VERSION : versionne
    EXPERIMENT_VERSION ||--|{ EXPERIMENT_VARIANT : propose
    EXPERIMENT_VARIANT ||--|| WORLD_BLUEPRINT : initialise
    WORLD_BLUEPRINT ||--o{ ENTITY_PLACEMENT : contient
    BLUEPRINT_VERSION ||--o{ ENTITY_PLACEMENT : instancie
    WORLD_BLUEPRINT ||--o{ INITIAL_CONNECTION : initialise
    EXPERIMENT_VERSION ||--o{ PROTOCOL_STEP : organise
    EXPERIMENT_VERSION ||--o{ OBJECTIVE_MAPPING : couvre
    LEARNING_OBJECTIVE ||--o{ OBJECTIVE_MAPPING : cible
    EXPERIMENT_VERSION ||--o{ RUBRIC_VERSION : evalue
```
CurriculumUnit peut avoir parent au sein de même programme/version (chapitre/unité), pas de cycle ; objectifs et correspondances versionnés. Un TP peut couvrir plusieurs objectifs, niveaux et programmes sans dupliquer le modèle. GradeLevel qualifié par système éducatif, pas un entier global. Les variantes définissent un monde initial (un world blueprint par variante dans la proposition ; sous-scènes multiples si besoin démontré). EntityPlacement : slot stable, prefab exact, paramètres/position scientifique et bindings. InitialConnection référence les slots/ports existants du même monde. ProtocolStep : ordre, consignes traduisibles, critères de progression, exigences de mesure ; transitions non linéaires à spécifier si nécessaire. RubricVersion : critères versionnés, tolérances, règles et provenance, éventuellement variante ciblée. ResourceBudget : limites de complexité, taille, nombre d'objets/connexions et ressources, profil matériel ; bornes à calibrer, pas de chiffres inventés.
Nouveau TP = assemblage déclaratif si capacités présentes ; nouvelle loi = implémentation + validation. E5/E6 partagent instruments, solveur DC, ports et métrologie ; protocoles et critères distincts. Pas de script arbitraire dans pack.

## 7. Content Distribution et compatibilité
```mermaid
erDiagram
    CONTENT_PACK ||--o{ PACK_RELEASE : publie
    PACK_RELEASE ||--|| PACK_MANIFEST : decrit
    PACK_RELEASE ||--|| RESOLVED_DEPENDENCY_MANIFEST : fige
    PACK_RELEASE ||--o{ PACK_EXPERIMENT : contient
    EXPERIMENT_VERSION ||--o{ PACK_EXPERIMENT : reference
    PACK_RELEASE ||--o{ PACK_DEPENDENCY : source
    PACK_RELEASE ||--o{ PACK_DEPENDENCY : cible
    PACK_RELEASE ||--o{ PACK_RESOURCE : reference
    ASSET_OBJECT ||--o{ PACK_RESOURCE : mutualise
    PACK_RELEASE ||--o{ BUILD_ARTIFACT : distribue
    PACK_RELEASE ||--o{ PACK_INSTALLATION : installe
    WORKSTATION ||--o{ PACK_INSTALLATION : heberge
```
Chaque PackDependency relie exactement une version source et cible ; DAG de dépendances de distribution, pas latest. Manifest signé et empreinte de contenu distinctes ; ResolvedDependencyManifest : clôture transitive exacte des composants, systèmes, modèles, solveurs, politiques, contrats et ressources. BuildArtifact : variante de plateforme, provenance outils/sources/paramètres et hash ; une release peut produire plusieurs artefacts ; AssetObject : SHA-256 et octets immuables. PackRelease publié contient au moins une expérience ou une bibliothèque explicitement identifiée ; PackExperiment référence versions et variantes exactes. CompatibilityContract : versions moteur/API, schéma de contenu, solveurs, snapshot, plateforme et fonctionnalités, validées avant activation. PackInstallation : état local staging/vérification/activation/échec/retrait ; dernière version fonctionnelle conservée, activation atomique au niveau logique avec récupération après coupure. Tentative existante épingle versions ; aucune mise à jour ne remplace sa provenance. Rétention et GC vérifient références vivantes, sauvegardes, rapports et transferts. Installation par poste, pas réseau SQL. Compiler en amont ; runtime charge uniquement TP actif, dépendances et assets nécessaires.

## 8. Simulation & Execution
```mermaid
erDiagram
    EXPERIMENT_ASSIGNMENT ||--o{ EXPERIMENT_ATTEMPT : autorise
    EXPERIMENT_ATTEMPT ||--o{ SIMULATION_RUN : execute
    SIMULATION_RUN ||--o| SIMULATION_WORLD : active
    SIMULATION_WORLD ||--o{ ENTITY_INSTANCE : contient
    ENTITY_INSTANCE ||--|{ COMPONENT_INSTANCE : compose
    COMPONENT_VERSION ||--o{ COMPONENT_INSTANCE : type
    SIMULATION_WORLD ||--o{ CONNECTION : contient
    SIMULATION_RUN ||--|{ EXECUTION_EPOCH : historise
    SIMULATION_RUN ||--|| RUN_EXECUTION_MANIFEST : fige
    EXECUTION_EPOCH ||--o{ STATE_REVISION : publie
    EXECUTION_EPOCH ||--o{ SCIENTIFIC_COMMAND : traite
    EXECUTION_EPOCH ||--o{ SCIENTIFIC_EVENT : produit
    EXECUTION_EPOCH ||--o{ STATE_CHECKPOINT : sauvegarde
    EXECUTION_EPOCH ||--o{ MEASUREMENT_EVIDENCE : genere
    STATE_CHECKPOINT o|--o{ EXECUTION_EPOCH : origine
```
Attempt = unité de travail pédagogique, rattachée à une seule affectation ; Run = identité historique d'une exécution scientifique. Une tentative peut être créée avant tout run. Un run actif possède un world, un run terminé/évincé n'a pas nécessairement de world résident. Headless test autonome sans Attempt scolaire via API moteur ; le produit pédagogique crée ses affectations locales. Au plus un run actif modifiable par tentative dans la proposition ; politique de reset/reprise à ratifier. Reset substantiel ouvre nouveau run, pause/reprise du même état conserve run. Changement de poste uniquement transfert autorisé ; fork explicite si récupération indépendante, pas fusion silencieuse.
RunExecutionManifest épingle variante, world blueprint, pack/hash, manifeste résolu, versions effectives du runtime, des systèmes et des solveurs, bindings, paramètres/options numériques, mode fidélité scientifique, état initial, graines/PRNG, conditions. Identité stable (run_id, entity_id), slots de composants/ports et références non réutilisées dans preuve ; handles runtime compacts (index,génération) candidats, jamais échangés comme identités durables. Les IDs persistants ne deviennent pas tous des UUID dans le hot path.
World : état courant, entités, connexions, ressources et solveurs ; structures dérivées (DependencyGraph, SolverWorkspace, SimulationIsland, caches) reconstruisibles, non tables. WorkingState isolé ; PublishedState = révision cohérente atomique StateIdentity (run_id, execution_epoch_id, revision_number). Toute reprise susceptible de remonter l'état, ou recréation du world persistant, ouvre une nouvelle génération UUID unique, durable avant publication d'une preuve ou d'un état reprenable. L'epoch référence éventuellement le checkpoint d'origine exact ; les révisions sont monotones dans une génération, jamais comparées comme ordre global entre branches. L'epoch d'exécution n'est pas l'epoch d'autorité. Reprise incertaine depuis ancienne sauvegarde = fork distinct non officiel jusqu'à réconciliation. Aucun I/O par frame. StateCheckpoint = capture durable compatible, révision, snapshot schema, état PRNG, temps scientifique, valeurs intermédiaires requises ; pas de dépendance à l'horloge UTC pour ordre causal. StateRevision n'est pas une ligne SQL par frame. Preuves et checkpoints référencent une révision identifiable par valeur sans FK obligatoire vers une révision éphémère.
Position visuelle non scientifique éphémère ; position influençant force/distance/mesure fait partie de l'état scientifique. Eviter copies intégrales du world ; buffers/immutable views avec ownership et lecteurs lents bornés.

## 9. Commandes, événements, replay et preuves
CommandDefinition versionnée : paramètres, types, préconditions. ScientificCommand : intention et identifiant, run, séquence, révision attendue si pertinente ; CommandOutcome : admis, appliqué, rejeté/erreur et révision résultante. Un événement confirmé représente un fait après calcul cohérent ; les invalidations internes sont distinctes. Plusieurs événements possibles par commande, événements autonomes (p. ex. évolution thermique) possibles sans commande ; corrélation/causation explicites. Aucune confirmation avant publication. Erreur numérique : état antérieur cohérent ou état invalidé explicitement selon politique ; jamais résultat fictif.
EventJournal : flux ordonné des événements/entrées retenus. ReplayRecording référence versions, état initial/checkpoint, entrées et état non déterministe nécessaires ; ReplayCoverage indique historique pédagogique partiel, reprise depuis checkpoint ou rejeu couvert dans conditions/tolérances définies. Un journal partiel ne constitue pas Event Sourcing ; si un agrégat utilise celui-ci, flux exhaustif source de vérité et politique de compaction prouvée. Aucun journal par image. Rétention doit préserver ce qui est nécessaire à la preuve.
```mermaid
erDiagram
    EXECUTION_EPOCH ||--o{ MEASUREMENT_EVIDENCE : genere
    EXECUTION_EPOCH ||--o{ READING_TOKEN : publie
    MEASUREMENT_EVIDENCE ||--|| MEASUREMENT_CONTEXT : contextualise
    MEASUREMENT_EVIDENCE ||--|| INSTRUMENT_READING : constate
    MEASUREMENT_EVIDENCE o|--o{ STUDENT_OBSERVATION : interprete
    EXPERIMENT_ATTEMPT ||--o{ STUDENT_OBSERVATION : recueille
    REPORT_REVISION ||--o{ REPORT_EVIDENCE : reference
    MEASUREMENT_EVIDENCE ||--o{ REPORT_EVIDENCE : justifie
```
ReadingToken : référence opaque bornée à une indication instrumentale soumise à la présentation, avec StateIdentity, instrument/canal et séquence. CaptureMeasurement résout ce token côté moteur ; si expiré, demander une nouvelle lecture, jamais substituer la dernière valeur. Le token n'est pas une FK vers une donnée éphémère ni une preuve de perception humaine. MeasurementEvidence : run, epoch, révision, temps scientifique, identité instrument stable, modèle et version, état/configuration au moment de mesure, grandeur/unité, résultat du modèle si valide, indication affichée exacte, statut et métrologie ; données minimales suffisantes pour interprétation, distinctes d'un snapshot. Une observation libre peut ne pas référencer de mesure ; une réponse à une mesure doit référencer la preuve correspondante et appartenir à même tentative. Rapport ne peut référencer preuves d'une autre tentative sauf politique explicite non retenue ici. Une lecture invalide peut n'avoir aucune valeur numérique ; conserver texte affiché et motif.
Exemple T2, fiche E5 v0.1 non validée : 4,5 V, résistance interne 1 ohm, R=100 ohms, shunt 1 ohm, courant attendu 44,118 mA, affichage 44.1 sur calibre 200 mA, résolution 0,1 mA en mode idéal. Ce n'est pas une mesure exécutée. Ne pas corriger fiche ni entériner valeurs non validées. Le futur MLD doit conserver la preuve même après purge des checkpoints.

## 10. Classroom, rapports et évaluations
```mermaid
erDiagram
    SCHOOL ||--o{ ACADEMIC_YEAR : organise
    ACADEMIC_YEAR ||--o{ CLASSROOM : contient
    CLASSROOM ||--o{ ENROLLMENT : accueille
    STUDENT ||--o{ ENROLLMENT : inscrit
    TEACHER ||--o{ CLASSROOM_TEACHER : affecte
    CLASSROOM ||--o{ CLASSROOM_TEACHER : affecte
    CLASSROOM o|--o{ LAB_SESSION : accueille
    TEACHER o|--o{ LAB_SESSION : supervise
    LAB_SESSION ||--o{ SESSION_GROUP : organise
    SESSION_GROUP ||--o{ GROUP_MEMBER : compose
    STUDENT o|--o{ GROUP_MEMBER : identifie
    SESSION_GROUP ||--o{ EXPERIMENT_ASSIGNMENT : recoit
    EXPERIMENT_ASSIGNMENT ||--o{ EXPERIMENT_ATTEMPT : autorise
    EXPERIMENT_ATTEMPT ||--o| REPORT : documente
    REPORT ||--o{ REPORT_REVISION : historise
    REPORT_REVISION ||--o{ SUBMISSION : fige
    SUBMISSION ||--|| SUBMISSION_BUNDLE : transporte
    SUBMISSION ||--o{ DELIVERY_ATTEMPT : tente
    SUBMISSION ||--o{ SUBMISSION_RECEIPT : confirme
    SUBMISSION ||--o{ EVALUATION : recoit
    RUBRIC_VERSION ||--o{ EVALUATION : gouverne
    EVALUATION ||--o{ EVALUATION_ITEM : detaille
    EVALUATION ||--o{ INDIVIDUAL_RESULT : attribue
    GROUP_MEMBER ||--o{ INDIVIDUAL_RESULT : concerne
    INDIVIDUAL_RESULT ||--o{ GRADE_PUBLICATION : publie
```
Les classes et listes nominatives permanentes sont facultatives côté produit ; un mode autonome crée une séance/groupe/affectation locale même sans enseignant ni classe. School/AcademicYear/Classroom/Enrollment et affectations enseignants sont cohérents par établissement, année et dates. Membres de groupe historiques, identités minimales ou alias ; pas de reconstitution à partir du registre actuel. D-013 groupe de 2–3 élèves par PC ; solo autonome et démo doivent être traités explicitement, pas une contrainte uniforme. Affectation épingle expérience/variante/pack et règles autorisées ; attempts cohérents avec affectation. Nombre d'essais, reprises, remises tardives et corrections à arbitrer. Identité globale stable de soumission et clé métier de déduplication ; une retransmission ne crée pas une nouvelle remise.
Les agrégats Attempt, Run/World, Evidence, Report, Submission et Evaluation ont des frontières ciblées ; pas de chargement en cascade des collections historiques. Clés composites assurent appartenance au même attempt/run/epoch ; contrôle optimiste et index unique partiel candidats pour unicité locale de run actif, non garantie réseau. Report : au plus un rapport logique par tentative (proposition), révisions ; brouillon mutable, révision remise figée, correction = nouvelle révision et nouvelle remise autorisée. Evaluation versionnée liée à soumission et barème exact, items et commentaires ; correction/officialisation distinctes. Evaluation peut être créée avant détail complet, finalisation exige items selon barème. SubmissionBundle : représentation portable versionnée, identité métier, affectation, participants historiques minimaux, révision figée, preuves, provenance, références et manifeste d'intégrité ; import local de provenance suffisante, pas de FK vers world distant. DeliveryAttempt distingue retransmissions LAN/USB de l'acceptation métier canonique scoped au destinataire logique. Même ID et même digest canonique = reçu existant ; digest divergent = conflit. Receipts : acceptation durable authentifiée, pas de confusion avec évaluation. IndividualResult lie version d'évaluation, membre historique et politique d'attribution ; une évaluation formative peut ne produire aucune note. Pas de note individuelle automatique. Le professeur ne reçoit que rapport et preuves suffisantes, pas tout l'historique de simulation. Distinguer statut scientifique, persistance, livraison, évaluation ; voir invariants.

## 11. Synchronization, licences et interopérabilité
Workstation (installation stable, pas adresse IP), SessionAuthority (séance, propriétaire, epoch, état), AttemptAuthority (tentative, propriétaire, epoch ou mécanisme équivalent) ; transfert contrôlé. SessionCommand -> CommandExecution par destinataire ; ACK de réception != exécution. OutboxMessage, InboxMessage, SubmissionReceipt, SynchronizationCursor si besoin ; message distinct du fait métier, séquence par flux, payload complet ou transfert vérifié avant commit, idempotence message et métier, limites, retries/backoff/jitter et rétention compatible. Autorité unique par agrégat ; pas d'élection automatique sur timeout, epoch ne résout pas partition à lui seul. Offline continue selon politique, déconnexion signalée ; impossibilité verrouillage immédiat hors ligne. GroupProgressView = projection reconstruisible par groupe/révision, état de fraîcheur, non autorité officielle ; heartbeats éphémères.
LicenseGrant émis pour établissement/installation selon politique D-016 à définir, Activation et InstallationManifest ; validation locale/expiration/renouvellement séparés du chemin scientifique, aucun effacement du travail. Aucun contrôle distant obligatoire durant le TP sans arbitrage.
SchoolOS : interopérabilité proposée, non contrat ratifié. ExternalSystem -> IdentityMapping (système, établissement/tenant, type, external ID -> identité locale), GradePublication -> résultat individuel autorisé et destination, versions et état de livraison. Identifiants externes ne sont pas PK locales. SchoolOS peut être autorité administrative et notes officielles si accord ; Expertise Labs autorité de ses TP/évaluations. Contrats inspirés de OneRoster, sans conformité revendiquée. Pas de DB partagée, ni dépendance Internet ou auth distante pour exécution. Périmètre et calendrier d'intégration à arbitrer séparément.

## 12. Classification et stockage
- Packs immuables : connaissances, grandeurs/unités, modèles/solveurs déclarés, prefabs, ports, bindings, curriculum, protocoles, barèmes, compatibilité. Index catalogue local léger éventuellement dérivé.
- RAM hot : worlds, instances, connexions, graphe, solveurs, mémoire de travail, révisions publiées, état scientifique actif ; copies bornées, structures compactes, partage immuable. Pas de SQL par frame.
- SQLite durable (candidat) : données scolaires nécessaires, séances, affectations, attempts, run et provenance, checkpoints compacts, preuves et observations enregistrées, rapports/remises/évaluations, réception/livraison, inventaire, autorité. Pas de table par propriété/instance ECS ; les snapshots peuvent être blobs typés versionnés selon MLD/benchmark. Écritures courtes, worker borné, WAL supervisé.
- Asset store : octets identifiés par empreinte, manifests, sauvegardes et exports selon politique ; quotas et intégrité. Données éphémères : caméra, animation, présence, progression remplaçable. Hot/warm/cold, immutabilité et durabilité sont des axes distincts, pas des bases distinctes. RetentionPolicy et ReproductionCapability distinguent interprétabilité historique, reprise opérationnelle et reproduction scientifique, avec couverture et limitations explicites. Les références et preuves restent suffisantes après purge contrôlée.
- Temps : UTC audit, monotone pour durées, simulation time par run, state revision et séquences pour ordre causal. Rendu, calcul, interaction, persistance et LAN indépendants ; politique scientifique gouverne cadence, pas FPS. Soft real-time seulement. Respecter cibles du standard end-to-end ; mesurer attente, traitement, publication, commit et ACK.

## 13. Revue avant MLD — V3.2
Invariants et cycles : [DOMAIN_INVARIANTS.md](DOMAIN_INVARIANTS.md). Corrections issues de l'audit : [MCD_V3_2_CONSISTENCY_REVIEW.md](MCD_V3_2_CONSISTENCY_REVIEW.md), qui précise les frontières atomiques, les règles d'idempotence et les tests. Les cardinalités ici constituent une proposition détaillée, non validation finale. Points encore à verrouiller : portée de la compatibilité dimensionnelle et des règles n-aires ; politique reset/fork/transfert et nombre d'essais/remises ; persistance minimale des preuves par TP et fenêtre de replay ; identité scolaire et correction/officialisation ; complexité des graphes, tailles et rétention sur PC cible ; choix ECS, bibliothèque/solveur, format pack/snapshot, agrégats éventuels Event Sourcing ; intégration SchoolOS et licence. Tester cohérence des associations, ownership, versionnement et contraintes, puis MLD + dictionnaire et migrations exécutables dans #35/#36. Ne pas bloquer préparation scientifique indépendante ; aucun élargissement du POC sans ratification.

## 14. Baseline logique et politiques proposées
Les [politiques P-01 à P-06](OPERATIONAL_DATA_POLICIES.md) explicitent les arbitrages auparavant ouverts pour avancer vers le [MLD V3.2](LOGICAL_DATA_MODEL.md). Tentative autorisée et slot de remise, une sélection officielle courante par affectation, correction/retard sous décision enseignant, transfert contrôlé, rétention par finalité, licence offline signée, scopes organisation/établissement/campus et contrat initial SchoolOS, UUID réseau et snapshots versionnés. Les grants, sélection officielle et version de politique enrichissent les concepts existants ; aucune ratification implicite ni modification D-001/D-013/D-016/D-024/D-027. Voir limites et paramètres candidats dans P-07.
