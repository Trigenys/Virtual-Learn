# Domain Invariants, Lifecycle & Data Classification — MCD V3.2

**Statut : PROPOSÉ, non ratifié — 2026-12-01.** Complément au [MCD](CONCEPTUAL_DATA_MODEL.md), à la [V3 données](DATA_ARCHITECTURE_V3.md) et au [standard de fluidité](../quality/END_TO_END_PERFORMANCE.md). Voir aussi [registre de revue V3.2](MCD_V3_2_CONSISTENCY_REVIEW.md). Les règles ci-dessous sont des exigences candidates à vérifier ; aucune suite de tests ni migration n'est déclarée exécutée. Les décisions historiques et D-001 prévalent.

## 1. Frontières d'agrégats et autorités proposées
| Agrégat / valeur | Autorité | Frontière transactionnelle ou cohérente |
|---|---|---|
| PackRelease et définitions versionnées | éditeur de contenu | publication immuable après validation, dépendances exactes |
| PackInstallation | installation locale | activation contrôlée avec récupération et dernière version valide |
| LabSession et groupes | coordinateur enseignant ou autonome local | cycle de séance, composition historique, commandes |
| ExperimentAssignment | enseignant ou mode autonome | cible scientifique, politique d'essais |
| ExperimentAttempt | poste propriétaire autorisé | cycle pédagogique, runs autorisés, provenance et révisions de rapport |
| SimulationRun / World | moteur sur poste propriétaire | commande, calcul, validation, publication atomique cohérente en RAM |
| MeasurementEvidence | moteur, puis copie immuable acceptée | capture de la révision et de la lecture, persistance explicite |
| Report / ReportRevision | poste auteur jusqu'à remise | brouillon, version figée et soumission+outbox atomiques |
| SubmissionReceipt | destinataire autorisé | inbox, contenu intégral vérifié, acceptation métier dans même transaction |
| Evaluation | enseignant autorisé | barème épinglé, détails et officialisation |
| GradePublication | connecteur produit (si ratifié) | publication idempotente asynchrone, état distinct de l'évaluation |
| LicenseGrant | émetteur | activation locale vérifiable, indépendance des travaux |

Une frontière conceptuelle n'est pas obligatoirement une seule transaction SQL ; les états scientifiques en RAM, la persistance et le réseau ont des garanties distinctes. Les projections de lecture ne sont pas autorités. L'autorité par agrégat n'est pas le verrou unique d'écriture SQLite. Aucun changement automatique d'autorité en cas de timeout ; fencing epoch vérifié par le récepteur informé, partition non résolue par un numéro seul.

## 2. Registre des invariants et moyens de preuve
| ID | Invariant proposé | Contrôle principal |
|---|---|---|
| INV-01 | Une définition publiée est immuable, toutes ses dépendances sont épinglées | compiler, manifestes, tests version |
| INV-02 | Un prefab publié possède une composition valide, sans cycle, et des providers satisfaits | compiler, graph validation |
| INV-03 | Une instance ne modifie pas les définitions immuables partagées | ownership, tests instances multiples |
| INV-04 | Grandeur, unité, dimension et conditions sont compatibles ; même dimension ne signifie pas même sémantique | validation typée, métrologie |
| INV-05 | Ports/liaisons respectent types, rôles, arité, multiplicité et monde commun | compiler et command processor |
| INV-06 | Un solveur exact est compatible avec modèle, binding et conditions | registry, fixtures et conformance |
| INV-07 | Les cycles de dépendance physiques restent résolus scientifiquement ; tâches ordonnées sans cycles non gérés | tests de solveur, scheduler |
| INV-08 | Révision publiée atomique et monotone par execution epoch ; lecteur ne voit pas état partiellement calculé | tests concurrence, ownership |
| INV-09 | Identité stable d'entité dans run distincte du handle recyclé ; port/composant identifiable | tests handles et restauration |
| INV-10 | Résultat invalide ou non convergent explicitement signalé, jamais présenté comme exact | fixtures cas limites |
| INV-11 | Temps scientifique indépendant du FPS et de l'UTC, ordonnancement par séquence | tests cadence et replay |
| INV-12 | Attempt appartient à une affectation, variant/pack compatible et groupe historique | FK/composites, domaine |
| INV-13 | Au plus un run actif modifiable par tentative dans la politique proposée ; reset substantiel crée nouveau run | domaine, state-machine |
| INV-14 | Autorité d'écriture contrôlée par agrégat ; transfert explicite, pas de fusion silencieuse | concurrence, partition/reprise |
| INV-15 | Preuve contient contexte suffisant indépendamment de la purge de checkpoints | test purge/restauration/rapport |
| INV-16 | Observation libre possible ; si liée à une mesure, même attempt ; preuve de rapport cohérente | domaine et contraintes relationnelles |
| INV-17 | Soumission référence révision figée ; nouvelle remise autorisée distincte ; retransmission conserve ID | contraintes, tests idempotence |
| INV-18 | ACK uniquement après commit intégral et contrôle de provenance ; reçu != évalué | fault injection, transaction |
| INV-19 | Réévaluation versionnée, barème exact ; aucune modification rétroactive silencieuse | domaine, tests historique |
| INV-20 | Pack/asset référencé préservé ou archivé selon politique de restauration et preuve | GC et tests référence |
| INV-21 | Journal partiel ne revendique pas replay exhaustif ; couverture explicitée | contrat et replay tests |
| INV-22 | Pas de SQL par frame, I/O bloquant ni attente synchrone sur chemin interactif | revue, tests et profilage |
| INV-23 | Files/caches bornés en éléments et octets ; pas de perte silencieuse de travaux | stress, contention, disque plein |
| INV-24 | Qualité graphique ne modifie pas science ou lisibilité instrumentale | conformance et tests visuels |
| INV-25 | SchoolOS/Internet indisponible ne bloque pas exécution locale | tests offline |
| INV-26 | Nouvelle expérience réutilise les capacités existantes plutôt que dupliquer les lois | revue de code, preuve E5/E6 |
| INV-27 | Données nominatives minimisées et absentes des logs techniques | tests confidentialité, exports |
| INV-28 | Compatibilité versions, corruption et installation invalide détectées avant activation | compiler, staging, migration tests |
| INV-29 | Deux états divergents ne partagent pas la même StateIdentity après récupération | epoch unique, crash/recovery tests |
| INV-30 | Capture de mesure résout l'indication instrumentale présentée par ReadingToken valide, sans substitution silencieuse | tests décalage rendu/calcul et expiration |
| INV-31 | Conflits de lecture/écriture des systèmes résolus par accès, phases, couplage ou réduction explicites | compiler, scheduler, tests concurrence |
| INV-32 | Soumission autonome versionnée, même ID/digest retourne réception existante, digest divergent rejeté | fixtures inter-langages et fault injection LAN/USB |
| INV-33 | Dépendances transitives et configuration effective du run épinglées | resolved manifest, tests builds et replay |
| INV-34 | Interprétation, reprise et reproduction garanties seulement selon politique et couverture | rétention et tests archives |
| INV-35 | Note individuelle liée au membre historique et à une évaluation versionnée ; publication autorisée séparément | tests domaine/contrat SchoolOS |
| INV-36 | Reprise incertaine ou restauration ancienne ne réattribue pas silencieusement l'autorité officielle | modèle d'états, tests restauration/reconciliation |
| INV-37 | Un agrégat ne charge pas son historique complet par défaut, transactions bornées et scopes vérifiés | tests de requêtes et profilage |
| INV-38 | Réception et activation de fichiers durables avant publication des références, récupération après coupure | staging et tests de crash |

Les contraintes SQL ne remplacent ni les lois scientifiques ni les mesures de fluidité. Associer chaque invariant au futur cas de test, au composant responsable et à la preuve avant passage en MLD. Aucun résultat de test acquis.

## 3. Machines à états (propositions à arbitrer)
- LabSession : draft -> ready -> active -> closed ; cancelled depuis états autorisés. Clôture ne signifie pas que tous les postes sont informés ; politique de soumission tardive explicite.
- ExperimentAttempt : created -> in_progress <-> paused -> completed ; abandoned depuis états actifs autorisés. completed signifie travail scientifique/pédagogique terminé, pas rapport livré. Réouverture/correction à arbitrer, aucun écrasement historique.
- SimulationRun : initialized -> running <-> paused -> completed/stopped/failed ; reset substantiel termine le run courant puis crée un nouveau run. Reprise checkpoint du même run vérifie provenance, révision et propriétaire. La politique de restauration/fork et le traitement des erreurs numériques restent à préciser.
- ScientificCommand : requested -> admitted -> applied ou failed ; requested/admitted peuvent être rejetées selon préconditions et politique, outcome explicite. Evénement de réussite seulement après publication cohérente ; événements autonomes autorisés.
- Persistence : dirty -> queued -> committed ou failed/unsaved. Un commit est associé à une StateIdentity (run, execution epoch, revision) ; comparer les révisions seulement dans la même génération. Après reprise susceptible de remonter l'état, nouveau epoch durable avant preuve ou état reprenable. RPO nominal <=30s à mesurer sur âge durable réel. Snapshot périmé ne remplace pas le plus récent.
- ReportRevision : draft -> frozen (remise) ; une nouvelle correction crée autre révision. Submission : created durable -> pending_delivery -> accepted/rejected/expired selon politique ; retry conserve identité. Distinction entre livraison et correction. Réception durable et authentifiée, refus explicite.
- Evaluation : draft -> finalized ; correction = nouvelle version liée, pas écrasement. GradePublication (option SchoolOS) : pending -> transmitted -> confirmed/rejected, retries bornés, aucune modification automatique de l'évaluation.
- PackInstallation : staged -> verified -> activated ; failed/quarantined ou superseded selon transitions ; échec conserve précédente version valide. Retrait contrôlé par dépendances et rétention.
- SessionAuthority / AttemptAuthority : active -> transferring -> retired ; nouvelle génération active uniquement selon procédure de reprise autorisée. Pas de promotion automatique sur perte heartbeat. Postes isolés ne peuvent être supposés informés.
Les dimensions scientifique, pédagogique, durabilité, livraison, évaluation et présence sont orthogonales. Les statuts UI sont des projections de ces faits, non un champ universel. Les transitions finales et règles d'accès doivent être validées dans les use cases.

## 4. Classification et cycle de vie
| Classe | Exemples | Politique candidate |
|---|---|---|
| Immuable | ComponentVersion, BlueprintVersion, ModelVersion, PackRelease, rubric | packs signés, références exactes, rétention versionnée |
| Hot | working state, ports, topology, solver workspace | RAM, durée de vie world, budget et libération |
| Warm | tentative active, dernier checkpoint, brouillon, outbox | DB locale, accès ciblé, autosave coalescible par run |
| Cold | rapports remis, évaluations, preuves historiques | durable, pagination, archivage et conservation à définir |
| Ephémère | présence, caméra non scientifique, progression remplaçable | RAM, expiration, aucune écriture par frame |
Les axes immutabilité, fréquence, sensibilité, autorité et durabilité sont indépendants. Classification par propriété scientifique : transformation de position peut être hot scientifique ou simple présentation selon modèle. Les définitions immuables actives peuvent être chargées en RAM.
Rétention : checkpoints intermédiaires supprimables si dernière reprise valide et preuves indépendantes ; journal selon couverture/replay et obligations ; inbox selon fenêtre de retransmission et clés métier durables ; rapports et données nominatives selon politique à ratifier ; logs tournants sans PII ; assets/anciennes versions selon références, restauration et archive. Ne pas fixer une durée légale sans étude ni promettre conservation illimitée. Suppression contrôlée, anonymisation et export avec règles d'autorisation. Définir quotas en octets, nombre de composants, profondeur/complexité de graphes et charge nominale avant publication, par mesures représentatives.

## 5. Revue de fluidité et résilience avant MLD
Vérifier cardinalités et contraintes par scénarios : E5 en autonome, groupe LAN 2–3 élèves, reset avec mesures anciennes, capture de preuve puis purge, rejet commande, erreur solveur, déconnexion/reconnexion, doublon LAN/USB, changement poste, ancien coordinateur, pack incompatible, disque presque plein, rollback après coupure, évaluation révisée, panne SchoolOS. E6 test de réutilisation ; E3/E8 sondes sous A-04. Tester erreurs d'unités, nœuds flottants et cas limites uniquement selon fiche validée.
Performance : chemin critique en RAM, tâches bornées, état cohérent, pas de requêtes N+1/SQL par image ; contrôler temps de réponse p95/p99, frame pacing, hitches, mémoire, latence capture/queue/commit et ACK sur PC cible. Les versions complètes du MLD/dictionnaire, contraintes composées, index, politique de rétention, volume et bench restent à produire. Contrôles headless et tests de domaine rapides dans AppFactory ; banc réel distinct. Aucune implémentation scientifique avant D-001, aucune extension de planning par ce document.

## 6. Arbitrages ouverts et trace de revue
- Réinitialisation partielle vs substantielle, reprise/fork/transfert de poste et autorité.
- Cardinalités conditionnelles de groupes, affectations, reprises, remises, corrections et évaluations ; politique des remises tardives.
- Champs exacts de preuve et couverture de replay par modèle ; agrégats éventuels en Event Sourcing.
- Contrats de connectivité multidomaine et métrologie, choix de solveur, représentation ECS, format snapshot/pack.
- Limites volumétriques et rétention mesurées ; procédures de backup/restore.
- SchoolOS : contrat, autorité, identité et périmètre de publication ; licences.
- Ratification commune avant MLD final, migrations exécutables et décision de stack. L'état PROPOSÉ n'est ni clôture de #35 ni approbation d'Ibrahim.

## 7. Revue V3.2 et vérification formelle
Le [registre V3.2](MCD_V3_2_CONSISTENCY_REVIEW.md) précise les hypothèses, les frontières transactionnelles, l'identité des états, les tokens de lecture, les bundles et l'officialisation individuelle. Formaliser des propriétés de safety et de liveness conditionnelle sur un modèle d'états borné (TLA+/PlusCal ou alternative légère, à évaluer), avec trace des hypothèses et limites. Les 12 vérifications SQLite exploratoires ne prouvent ni concurrence distribuée ni performances. Aucun changement du périmètre historique ou décision de stack.

## 8. Compléments de baseline opérationnelle (proposés)
[Politiques P-01..P-06](OPERATIONAL_DATA_POLICIES.md) et [MLD](LOGICAL_DATA_MODEL.md) concrétisent INV-12/14/17/18/19/20/25/27/29/32/34/35/36/38. Slot officiel émis par autorité et consommé idempotemment ; une sélection officielle active par affectation, admission distincte de réception, corrections versionnées ; aucun purge pending ; aucune nouvelle décision officielle après restauration incertaine avant réconciliation ; licence expirée ne détruit ni ne bloque lecture/export des travaux ; scopes source/tenant explicites ; UUID BLOB16 réseau et codec versionné. Tester ces règles dans le dictionnaire/DDL et contrats ; paramètres et politiques à ratifier, pas de nouveau résultat de test distribué.
