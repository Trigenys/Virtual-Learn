# Database & Storage Engineering — feuille de route canonique v1.0

**Baseline de travail demandée par la cofondatrice le 1er décembre 2026.** Cette feuille de route fixe le suivi technique, pas le périmètre commercial ni la ratification des propositions techniques. Elle complète [ROADMAP.md](../../ROADMAP.md), sans remplacer les jalons AppFactory, le calendrier D-024, le POC comparatif ni D-027. Le POC moteur et la validation scientifique/terrain peuvent avancer en parallèle ; ne pas présumer de la stack définitive.

## 1. Règle de gouvernance — une source de vérité

- Les 34 critères de sortie ci-dessous sont ceux de la checklist convenue initialement. Identifiants, intitulés, groupes et ordre sont stables. Les 12 sous-jalons ST détaillent Storage Engineering, ils ne s'ajoutent pas au dénominateur des 34. Les listes intermédiaires et résumés précédents sont des vues de ce document, jamais des roadmaps concurrentes.
- Avant toute tâche, ChatGPT, Claude et tout autre contributeur lisent ce document, les décisions applicables et la dernière PR. Un « next », « ok continuons » signifie : reprendre le prochain sous-jalon ouvert indiqué au §4, non redéfinir la roadmap. Si une dépendance impose un autre ordre, consigner la raison et le blocage, sans renuméroter ni masquer le jalon.
- Recherche obligatoire avant chaque incrément technique : inventaire des solutions déjà présentes chez Trigenys/TEOS/AppFactory et des bibliothèques/standards maintenus ; comparer adéquation, coût, sécurité/CVE, licence, compatibilité hors ligne et matériel, preuves et limites. Reuse-first, pas de dépendance ou infrastructure nouvelle sans justification. Rattacher chaque découverte à un ID existant. Une sous-tâche nouvelle ne modifie pas les 34 critères ni les 12 sous-jalons ; documenter la sous-tâche sous son parent.
- Un changement de périmètre, de critère de sortie, d'ordre de phase, d'intitulé ou de nombre de jalons requiert une demande de changement en PR, motivation, impact/dépendances, ancien/nouveau texte, approbation explicite suivant D-027 et version de baseline incrémentée. Interdit de supprimer, renuméroter ou marquer terminé un élément pour améliorer artificiellement la progression. Une correction factuelle ou mise à jour de statut/preuve ne change pas la baseline.
- Chaque incrément : recherche → conception → implémentation → tests réellement exécutés → revue/audit → corrections → mise à jour de ce document et issue/PR → revue/fusion. Indiquer ID(s) traités, commit/PR, commande/environnement et résultat, limites, blockers et ID suivant. Réutiliser la CI existante et les tests impactés. Ne pas confondre tests locaux, CI et qualification de production. Le nombre de tests ou de tables n'est pas un pourcentage d'achèvement.
- Gate : ne pas commencer l'implémentation du backend métier avant stabilisation de Database & Storage et validation explicite des critères applicables. Les prototypes indépendants du moteur et le POC comparatif restent possibles. Les preuves qui dépendent du choix moteur ou du matériel réel restent BLOQUÉES avec condition de déblocage, et ne sont ni PASS ni N/A par convenance. Une dérogation de séquencement exige décision explicite, risques et conditions de clôture, pas un passage silencieux.

## 2. Statuts et preuve

- DOC : livrable de conception disponible ; revue/ratification et implémentation éventuellement requises.
- PROTO : premier prototype exécuté avec preuve locale ; reste à qualifier.
- PARTIEL : travaux engagés mais critère incomplet, même si une sous-partie est testée.
- À FAIRE : pas de preuve suffisante d'implémentation du critère.
- BLOQUÉ : dépendance explicite à résoudre ; conserver le statut précédent dans la note de preuve.
- VALIDÉ : critères de sortie applicables entièrement démontrés, version/stack cibles, sécurité et revue requises, preuve liée, PR intégrée selon processus. N/A seulement après justification approuvée.
Référence de preuve actuelle : [PR #37](https://github.com/Trigenys/Virtual-Learn/pull/37), branche `feat/mpd-v3-2-persistence-core`, head observé `b8b5cc527145c0908346698f093aaa961dbd9106`. Le MPD expérimental (§1–14) documente 178/178 tests locaux annoncés et les blobs vérifiés, 64 tables physiques distinctes, 17 vues, 21 index explicites. Ces résultats sont repris du dossier de preuve existant ; aucun retest n'est effectué pour cette mise à jour documentaire. PR #37 encore draft, CI et qualification cible non établies. Ne pas utiliser ces chiffres comme validation du MPD complet.

## 3. Checklist de sortie — 34 critères stables

### Data Modeling (4)

| ID | Critère | État au 2026-12-01 | Condition de sortie / preuve |
|---|---|---|---|
| DM-01 | MCD | DOC | MCD V3.2, invariants, cardinalités et frontières RAM/DB/packs revus et ratifiés. |
| DM-02 | MLD | DOC | MLD V3.2 et deltas physiques réconciliés, clés, scopes et relations interdomaines revus. |
| DM-03 | Dictionnaire des données | DOC | Dictionnaire V3.2.1 et deltas synchronisés, types, limites, enums, autorités, classification et rétention approuvés. |
| DM-04 | MPD complet | PARTIEL | #37 ; couvrir les relations applicables par profil, écarts ci-dessous, migration, intégrité et revue ; pas de comptage 64/68 comme preuve de complétude. |

### Database Engineering (7)

| ID | Critère | État au 2026-12-01 | Condition de sortie / preuve |
|---|---|---|---|
| DB-01 | Triggers et contraintes initiales | PROTO | 001–014, tests négatifs ; vérifier invariants définitifs, UPDATE/DELETE/REPLACE, scopes et rétention autorisée. |
| DB-02 | CTE et fonctions fenêtres initiales | PROTO | 002/read_queries.py ; requêtes bornées, ordre/scopes, tests et mesures. |
| DB-03 | Vues et catalogue SQL initial | PROTO | 17 vues annoncées ; catalogue DTO/params/autorisation/index/SLO, tests, plans réels. |
| DB-04 | Inbox / Outbox expérimental | PROTO | 003–005/012 et bundle v2 ; reçu durable, idempotence, transport authentifié, retry, reconciliation après restore. |
| DB-05 | Stratégie complète d'indexation | PARTIEL | 21 index annoncés, plans ciblés ; audit index redondants, requêtes représentatives, charge et coût des écritures. |
| DB-06 | Migrations exécutables et versionnées | À FAIRE | Runner exclusif, checksums immuables, composition A/S/T, upgrade, backup/restore et reprise après échec. |
| DB-07 | Transactions et concurrence | PARTIEL | Rollbacks locaux éprouvés ; writer borné, concurrence multi-connexion/processus, crash/fault injection, réconciliation. |

### Storage Engineering (6)

| ID | Critère | État au 2026-12-01 | Condition de sortie / preuve |
|---|---|---|---|
| SE-01 | Stockage des assets 3D | PROTO | ST-01/02/03/04/07 : CAS fichiers synthétiques ; formats, validation, ressources réelles, loaders et matériel à qualifier. |
| SE-02 | Content-Addressable Storage (CAS) | PROTO | ST-01/02/03/04/10 : SHA256, taille, staging, durabilité OS, concurrence, corruption et GC. |
| SE-03 | Stockage des packs scientifiques | PROTO | ST-05/06/07 : manifests exacts, trust réel, dépendances, installation/activation, catalogue et compatibilité. |
| SE-04 | Gestion des caches | À FAIRE | ST-09 : cache dérivé borné, éviction et reconstruction, séparation données faisant autorité. |
| SE-05 | Compression et quotas | PARTIEL | ST-08 : plafonds candidats objet/manifest seulement ; quotas globaux/réserve, archive hostile, compression profilée. |
| SE-06 | Rétention et Garbage Collection | À FAIRE | ST-10/12 : pins et dry-run, réconciliation, purge autorisée, données non remises préservées, politiques adoptées. |

### Database Connectivity (5)

| ID | Critère | État au 2026-12-01 | Condition de sortie / preuve |
|---|---|---|---|
| DC-01 | Driver natif et version SQLite sécurisée | À FAIRE | Choix stack/driver après POC, version native maintenue et corrigée (WAL-reset), source ID/options/CVE vérifiés. |
| DC-02 | Connection Factory | À FAIRE | Connexions configurées/contrôlées par profil, FK, journal, sync, busy, droits et tests. |
| DC-03 | Gestion des connexions | À FAIRE | Writer borné, lecteurs, contention, cycle de vie, WAL/checkpoint et fermeture. |
| DC-04 | Transaction Manager | PARTIEL | Helpers expérimentaux ; contrat native driver, rollback, lock_version, retry borné et tests de concurrence. |
| DC-05 | Persistence Adapter | À FAIRE | Ports/adaptateurs réutilisables, DTO et scopes, erreurs, intégration driver réelle, aucune logique du domaine dépendante de SQLite. |

### Security & Resilience (6)

| ID | Critère | État au 2026-12-01 | Condition de sortie / preuve |
|---|---|---|---|
| SR-01 | Chiffrement selon le threat model | À FAIRE | Threat model, clés/ACL, stockage/transport/backup, tests et impact performance ; aucune clé serveur embarquée. |
| SR-02 | Isolation des données | PARTIEL | FK composites et profils testés ; identité/autorisation réelle par objet/tenant, projections minimales, lecture et écriture, tests négatifs. |
| SR-03 | Surveillance CVE opérationnelle | À FAIRE | Inventaire/SBOM versions natives et dépendances, advisories, triage, patch et preuve ; TSES/TDES réutilisés. |
| SR-04 | Sauvegarde et restauration complète | PARTIEL | ST-11 : backup SQLite en mémoire testé ; DB + manifests/assets cohérents, support distinct, intégrité et réconciliation restaurées. |
| SR-05 | Disaster Recovery | À FAIRE | RPO/RTO mesurés, panne/disque plein/backup antérieur, procédures et reprise sans perte silencieuse. |
| SR-06 | Validation des contrôles OWASP applicables | À FAIRE | Matrice TSES/OWASP version/ID, preuves réelles, résultats bloquants, revue ; pas de certification déduite. |

### Database Testing (6)

| ID | Critère | État au 2026-12-01 | Condition de sortie / preuve |
|---|---|---|---|
| DT-01 | Premiers tests SQL automatisés | PROTO | 178 tests locaux rapportés dans #37 ; reproductibilité checkout, CI ciblée et non-régression. |
| DT-02 | Tests de migration | À FAIRE | Clean install et upgrades A/S/T, anciens jeux de données, interruption, mismatch de checksum, rollback/recovery. |
| DT-03 | Tests de concurrence | À FAIRE | Contention réelle, writers, idempotence/race, transfert autorité, crash et restaurations. |
| DT-04 | Tests d'intégration avec le driver réel | À FAIRE | Driver natif retenu, fichiers réels et paramètres contrôlés, intégration ports/stockage, comportements par OS. |
| DT-05 | Tests de charge et stress | À FAIRE | Jeux 1/5 ans, 10/20/40/55/60/100 clients, plans, p95/p99, CPU/RAM/I/O, limites et backpressure. |
| DT-06 | Benchmarks sur matériel cible | À FAIRE | PC écoles modestes et réseau réel, budgets install/ressources/latence, science équivalente, résultats reproductibles. |

### Couverture des dernières relations métier — sous-tâches de DM-04/DB-04/DB-07/SR-02

Ne pas les oublier ni les compter comme nouveaux critères.
- R-01 Autorités de session et commandes distantes : PROTO 009/010 ; appairage, authentification, handoff distribué et réconciliation grant/receipt, effets réels idempotents ouverts.
- R-02 Journal scientifique et preuves reçues : PROTO 010/012 ; bundle v2, métrologie, schémas TP, preuve d'origine authentifiée, reconstruction/rétention ouvertes.
- R-03 Mapping des identités externes : PROTO 011 ; scopes et historique, contrat réel et autorisations à valider.
- R-04 Importation des registres scolaires : PARTIEL 011 ; ledger seulement, parseur et application atomique non implémentés.
- R-05 File de publication des notes vers SchoolOS : PROTO bloqué volontairement 011 ; aucun branchement externe, contrat réel et autorisation requis.
- R-06 Licences et activations : PARTIEL contrat partagé Entitlement Ed25519 v1 ; persistance et vérification client/offline, droits/rotation/expiry à qualifier (DM-04, SR-01/02). Ne pas créer un deuxième issuer.
- R-07 Écarts opérationnels MPD §12–14 : delivery_attempts, projection A d'évaluation locale, catalogue, pins, registre backup/rétention/migrations, composition finale, multi-plateforme et cohérence MLD/MPD. Chaque écart doit être implémenté ou faire l'objet d'une décision de report explicite avec impact avant DM-04 VALIDÉ.

## 4. Storage Engineering — sous-jalons stables (12)

Les 11 intitulés de la première présentation Storage sont tous couverts ; « stockage des assets 3D » relève de ST-01/02/04/07, et « gestion des packs scientifiques » de ST-05/06/07. Le regroupement initial CAS/cache/compression et rétention/GC ne supprime aucun critère. Les 12 intitulés sont ceux de la dernière liste explicitement rétablie, pas une nouvelle phase.

| ID | Sous-jalon | État au 2026-12-01 | Critère de sortie et travaux restants |
|---|---|---|---|
| ST-01 | Architecture du stockage local | PROTO | Séparation SQLite/CAS, root privé, 4A ; ACL, Windows/NTFS, writer et réservation à qualifier. |
| ST-02 | Content-Addressable Storage | PROTO | LocalCAS, 013 ; SHA256, taille, atomic rename, durabilité répertoire, récupération orphelins, corruption. |
| ST-03 | Déduplication des fichiers | PROTO | Fichier par digest, refs partagées ; mesure espace/CPU/I/O, absence fuite cross-scope. |
| ST-04 | Registre SQL des ressources | PROTO | 013/014, index inverse ; intégrité, projection catalogue, versions et migrations. |
| ST-05 | Gestion du cycle de vie des packs | PROTO | 014, exact manifests, états verified/active/superseded, compatibilité multiplateforme, health check et journal des échecs. |
| ST-06 | Manifestes signés et dépendances | PARTIEL | Dependency pinning, POC TUF réel 14/14 et intégration TrustedPacks/TUF/CAS/SQL 14/14 réalisés ; chaque manifeste vérifié dans un seul snapshot, high-water clock et verrou de cache testés. CI Linux/Windows verte sur TUF 6.0.3 (206/206 par OS, audit npm 0). Lockfile identique des deux artefacts versionné ; SBOM CycloneDX et durcissement receipt/locks : CI 46852194900 verte, 209/209 par OS, audit npm 0. Receipt v2/restore ancré et test d'orphelin : CI 46854420782 verte, 214/214 par OS ; politique et runbook proposés. Restent ancre/temps fiable réellement intégrés, ratification clés, ACL, qualification matérielle, stack cible et médiation de tous writers. AppFactory trusted-release ne suffit pas. |
| ST-07 | Installation et activation des packs | PARTIEL | Activation SQL locale testée ; importer archive bornée et hostile, staging durable, catalogue et compatibilité moteur/ABI/3D, validation sémantique, reprise et bascule contrôlée. Pas de régression silencieuse. |
| ST-08 | Compression et quotas globaux | PARTIEL | Plafonds locaux candidats ; réserve disque DB/WAL/CAS/staging/cache/backups, limites décompression réelles, compression glTF/KTX2/meshopt/Draco à comparer sans dégrader science. |
| ST-09 | Cache Management | À FAIRE | Séparer cache dérivé/reconstruisible, budgets, éviction, invalidation version/digest, absence de blocage interactif. |
| ST-10 | Pins et Garbage Collection | À FAIRE | Pins actifs/précédents/travaux/backup/replay, calcul d'accessibilité, dry-run, réconciliation, reprise, purge explicitement autorisée. Pas de GC destructif avant preuve. |
| ST-11 | Sauvegarde et restauration | PARTIEL | SQLite backup prototype ; cohérence DB+CAS+manifestes, chiffrement/ACL selon risque, intégrité et restauration testée sur support distinct. |
| ST-12 | Rétention des données | À FAIRE | Politiques P-03 versionnées et approuvées, données officielles/non remises conservées, purge/export/audit/restore et réapplication des suppressions ; aucune durée candidate traitée comme obligation légale. |

**Prochain travail : ST-06 — Manifestes signés et dépendances (PARTIEL, blocage npm levé).** Ne pas recommencer les POC. CI 46850960312 verte sur checkout complet, TUF 6.0.3 ; durcissement et SBOM CI confirmés sur les deux OS ; stack, politique trust/temps/restore, ACL et matériel restent ouverts. Pas de sélection définitive du langage moteur, pas de clé de production. ST-06 ne devient pas VALIDÉ sur ces preuves. ST-07 → ST-08 → ST-09 → ST-10 → ST-11 → ST-12 restent dans l'ordre canonique. Une progression de ST-07 indépendant avant levée du blocage nécessite une dérogation de séquencement documentée et explicitement autorisée selon §1 ; ST-06 reste ouvert. ST-01 à ST-05 disposent de prototypes, pas de validation finale. Les preuves restantes seront reprises aux gates d'intégration/qualification sans changer leurs ID.

## 5. Ordre des phases et gates

1. **Cadrage et conception** — baseline documentaire intégrée PR #30, ratifications spécifiques et validation terrain/science restantes.
2. **Database & Storage Engineering** — critères DM/DB/SE/DC/SR/DT ci-dessus ; terminer stockage, connexions et tests, audit/gate et fusion. Les prototypes existants ne sont pas la livraison.
3. **Backend Architecture** — domaine modulaire, agrégats, services, ports et frontières ; ADR, dépendances orientées vers domaine.
4. **Contract-First Engineering** — API/IPC/DTO/événements et contrats intermodules, versions et tests de contrat ; pas d'API HTTP obligatoire pour un desktop offline.
5. **Backend Implementation** — cas d'usage, logique, sécurité et adaptateurs éprouvés ; tests unitaires/intégration.
6. **Frontend Architecture** — Design System, composants, navigation, state management, fluidité.
7. **Frontend Implementation** — interfaces élève/enseignant et intégration par tranches verticales.
8. **System Integration** — moteur scientifique, rendu, réseau, frontend et backend ; POC E5 comparatif en parallèle selon ADR/D-001/D-015.
9. **Qualification** — E2E, science, OWASP, charge, résilience, matériel cible, pilote selon roadmap produit.
10. **Release Engineering** — packaging, installation, licences, mises à jour, distribution, maintenance et support.

Clean Architecture/DDD/hexagonal sont des orientations à adapter aux contraintes, pas une stack ratifiée. Presentation/API/IPC → Application → Domain ; Infrastructure implémente les ports du domaine/application, pas l'inverse. Aucune modification des dates/affectations/engagements commerciaux. Le gate Database & Storage ne signifie pas que la science/POC ne peut avancer en parallèle ; il empêche d'abandonner les preuves de données et de stockage pour commencer arbitrairement une autre couche.

## 6. Journal de suivi

- 2026-12-01 — v1.0 : consolidation des listes demandée par la cofondatrice ; 34 critères et 12 sous-jalons stables. Prochaine action ST-06. Source : roadmap produit, checklist initiale 34 critères, listes Storage, écarts et preuves de #37. Les anciennes listes de conversation ne sont plus des sources concurrentes. Aucun code, déploiement, CI ou nouveau test effectué dans cette PR documentaire.

## Suivi ST-06 — 2026-12-02
- Preuve [PR #37 / commit 067774a3bf083decfb45dd7a23604762c7806fcd](https://github.com/Trigenys/Virtual-Learn/commit/067774a3bf083decfb45dd7a23604762c7806fcd), [rapport reproductible](https://github.com/Trigenys/Virtual-Learn/blob/feat/mpd-v3-2-persistence-core/spikes/tuf-offline/README.md). 14/14 tests TUF isolés réellement exécutés (Node 22.16.0, tuf-js 3.0.1 ; blob 9023756b4fef02ba1ee817e65675f93e7add56c0), 178 tests SQL précédents non rejoués. Installation Python-TUF indisponible, version tuf-js ancienne réutilisée uniquement pour preuve ; aucune dépendance runtime ajoutée. Aucune validation ST-06 finale, aucun nouveau jalon. Baseline #39 toujours en revue ; ne pas fusionner les prototypes par implication.

## Suivi ST-06 — intégration 2026-12-02
- [PR #37](https://github.com/Trigenys/Virtual-Learn/pull/37), [commit du test](https://github.com/Trigenys/Virtual-Learn/commit/99e30a4ab227b00ca313788ad32b2f6138273235), [preuves](https://github.com/Trigenys/Virtual-Learn/blob/feat/mpd-v3-2-persistence-core/spikes/tuf-offline/README.md) : 14/14 nouveaux tests locaux, 13 tests de trust et 1 parcours d'intégration du vrai Pack Manager avec deux dépendances transitives, CAS et SQLite. 4 nouveaux blobs vérifiés, pas de DDL ni de nouvelle dépendance de production. Test ciblé reconstitué, suite SQL complète non rejouée. Le POC précédent (14/14) est indépendant. La version maintenue reste inaccessible (DNS registre), stack et qualification non établies. ST-06 BLOQUÉ (PARTIEL) ; ne pas dupliquer la recherche ni le POC. Prochain déblocage explicite ci-dessus, aucun changement des 34 critères et 12 sous-jalons.


## Suivi ST-06 — CI et durcissement du 2026-12-02
- [CI 46850960312](https://github.com/Trigenys/Virtual-Learn/actions/runs/46850960312), commit 0ef18ec : Linux et Windows 178 SQL + 28 TUF = 206/206 chacun ; npm audit 0 vulnérabilité signalée (périmètre npm, à cette date), 48 s écoulées. Installation et compatibilité TUF 6.0.3 résolues. DT-01 dispose désormais de preuve CI pour le spike, pas de validation globale.
- [PR #37](https://github.com/Trigenys/Virtual-Learn/pull/37), commits f196af2 et e307100 : manifeste et lockfile de la CI verte versionnés (SHA256 attendu 299189730ec7187591c760745a8b2e2b5f49886c535486dbaf9c1c670137f3de), npm ci et SBOM CycloneDX, reçu indépendant du cache (partiel, non ancre anti-rollback matérielle), fsync des fichiers/POSIX, verrou coopératif de stage/activate par DB/CAS/cache et test multiprocessus. Nouvelle preuve CI attendue ; aucune qualification déduite. La restauration conjointe de l'état/receipt/horloge, la protection ACL, l'horloge fiable, les orphelins, la durabilité Windows et les writers directs restent à traiter/ratifier. Aucun changement des 34 critères, des 12 sous-jalons ou de la stack. ST-06 PARTIEL ; ne pas avancer à ST-07 sans gate ou dérogation explicite.

- **Résultat du durcissement** : [CI 46852194900](https://github.com/Trigenys/Virtual-Learn/actions/runs/46852194900), commit e3071004d53afac0404f5c5e81ad5b97ea240ee5, SUCCESS Linux/Windows ; 178/178 SQL et 31/31 TUF/bridge sur chaque OS (209/209, aucune erreur), 72 s du début à la fin. Les trois nouveaux tests de reçu absent, restauration partielle/exacte et métadonnées supprimées sont passés sur les deux OS ; le parcours d'intégration inclut la contention multiprocessus du writer. npm audit 0 par OS ; CycloneDX généré sur les deux et artefacts publiés. Artefact Linux 15588078437 relu : 10 composants, CycloneDX 1.5, lock SHA256 identique à la baseline qualifiée. La restauration simultanée de tous les fichiers et l'horloge non fiable ne sont pas couvertes par un ancrage externe ; les limites ci-dessus restent ouvertes. ST-06 PARTIEL ; PR #37 draft, aucune fusion ni validation de production.


## Suivi ST-06 — récupération et frontière de qualification (2026-12-02)
- [Commit 699c22c](https://github.com/Trigenys/Virtual-Learn/commit/699c22c7a5d7ac422b06d3ee3f97a5f33d355993), [politique et runbook proposés](https://github.com/Trigenys/Virtual-Learn/blob/feat/mpd-v3-2-persistence-core/spikes/tuf-offline/TRUST_AND_RECOVERY_POLICY.md) : reçu v2 atomique associant plancher temporel et hashes, restauration exacte avec empreinte externe actuelle, refus de remplacement de root, ancienne sauvegarde, rollback coordonné lors de récupération ancrée, verrou actif ; test d'orphelin après kill réel. CI [46854420782](https://github.com/Trigenys/Virtual-Learn/actions/runs/46854420782) SUCCESS Linux/Windows. Pas de clé réelle ni service d'ancrage ; le contrôle de récupération ne protège pas une exécution normale dont tous les états locaux ont été restaurés. Le runbook exige quiescence vérifiée et autorisation, jamais de suppression automatique de verrou. Les tests CI ne prouvent ni ACL NTFS ni durabilité après coupure physique. La politique root/temps/ancrage et la stack restent à ratifier, les preuves matérielles et médiation runtime de tous writers à produire. ST-06 PARTIEL, gate inchangé. Les 34 critères et 12 sous-jalons restent intacts.

- **Résultat final de cet incrément** : run 46854420782, commit 699c22c7a5d7ac422b06d3ee3f97a5f33d355993, 178 SQL + 36 TUF/bridge = 214/214 sur chacun des deux OS ; 5 tests de récupération ajoutés et kill d'un processus dans le parcours d'intégration existant ; npm audit 0 sur chacun, SBOM CycloneDX généré et publié, durée écoulée 67 s. Audit statique : Packs.stage/activate et LocalCAS.put/register restent des API de mutation directes des prototypes ; TrustedPacks ne peut garantir leur médiation en production sans le futur adaptateur/runtime. Travail prototype de cet incrément terminé, qualification ST-06 PARTIEL avec dépendances externes explicites, non VALIDÉ. PR #37 draft, #39 présente une fusionnabilité négative au dernier contrôle ; revue/fusion non faites. Proposition à ratifier : dérogation de séquencement bornée aux tâches ST-07 indépendantes si souhaitée, sans changer critères ni fermer ST-06 ; aucun lancement de ST-07 sans accord explicite.


## ST-06 — checklist de suivi à intitulés stables (13 sous-critères)
Cette checklist de preuve détaille ST-06 ; elle ne modifie ni les 34 critères globaux ni les 12 sous-jalons Storage. Conserver les intitulés entre mises à jour ; ne pas confondre réussite du prototype et validation de production.

| Sous-critère | État | Preuve / reste |
|---|---|---|
| Version maintenue de TUF | PROTO | 6.0.3 épinglé, CI verte |
| Dépendances verrouillées | PROTO | npm ci et SHA-256 du lock |
| SBOM et audit npm | PROTO | CycloneDX et audit 0 à la date du run |
| Vérification cryptographique | PROTO | TUF réel, échec fermé |
| Dépendances transitives | PROTO | fermeture complète vérifiée |
| Non-régression SQL | PROTO | tests sur Linux et Windows |
| Détection des restaurations partielles | PROTO | receipt v2, restauration exacte |
| Verrouillage coopératif et contention | PROTO | garde SQLite et tests multiprocessus |
| Protection contre la restauration simultanée de tous les états | PARTIEL | registre d'autorité SQLite séparé, compare-and-swap pendant la vérification normale, rollback cache+receipt rejeté ; autorité réellement indépendante du poste et récupération d'un commit inter-domaines interrompu à qualifier |
| Politique de confiance, des clés et de l'horloge | PARTIEL | politique proposée, plancher temporel ancré ; accord cofondatrice sur principe hybride, proposition de politique détaillée ; ratification commune et source de temps fiable en exploitation restent ouvertes |
| Récupération autorisée des verrous orphelins | PARTIEL | récupération journalisée du marqueur parent après garde SQLite et quiescence ; live writer rejeté ; garde et récupération Node testées avec succès, CI 46864261740 ; scénario parent/enfant et wrapper de maintenance validés par 46865337153 ; autorisation/exclusivité d'exploitation restent ouvertes |
| ACL et résistance aux coupures électriques sous Windows | PARTIEL | DACL isolée, jonction NTFS et hardlink testés avec succès CI 46858324776 ; droits effectifs du compte élève et coupure électrique physique non prouvés |
| Qualification sur le matériel cible et contrôle de tous les writers | PARTIEL | garde des mutations du CAS géré, authorizer SQLite de connexion gérée, tests directs négatifs ; autres connexions/processus, stack et postes réels non qualifiés |

[9e0fe86](https://github.com/Trigenys/Virtual-Learn/commit/9e0fe86ca2e7b176be607f8b863d6f22991ac078) : [CI 46858107147](https://github.com/Trigenys/Virtual-Learn/actions/runs/46858107147) SUCCESS Linux/Windows, ancrage normal et récupération parent. [5fadd6f](https://github.com/Trigenys/Virtual-Learn/commit/5fadd6f4fa0783d92f29dac68af6986b37cb45b0) : protections hardlink/reparse et qualification ACL/NTFS, [CI 46858324776](https://github.com/Trigenys/Virtual-Learn/actions/runs/46858324776) SUCCESS sur Linux/Windows. L'autorité de référence ne protège pas contre la restauration de sa propre base ni l'écriture malveillante sous la même identité OS ; aucun TPM ni service de production n'est fourni. Aucune dérogation, aucun lancement ST-07, aucune fusion.

**Preuve finale de cet incrément :** commit 5fadd6f4fa0783d92f29dac68af6986b37cb45b0, CI 46858324776, 58 secondes écoulées ; Linux 179 SQL/CAS + 39 TUF/intégration = 218/218 ; Windows 218/218 + 2 contrôles spécifiques NTFS/DACL réussis ; audit npm 0 et SBOM sur les deux. Logs Windows : jonction refusée sans modification du répertoire externe, DACL privée et héritage confirmés, ajout du principal Everyone détecté. L'arrêt de processus n'est pas une coupure électrique physique ; la DACL isolée n'est pas le test d'accès effectif du compte élève. Statuts des cinq critères PARTIEL inchangés pour la qualification intégrale ; aucune clôture fictive. Les preuves hors CI nécessitent choix/ratification, autorité indépendante, accès matériel et comptes cibles.


**Suite ST-06 — accord de principe et récupération Node (2026-12-02)** : la cofondatrice valide l'architecture hybride TPM 2.0 si qualifié + autorité Trigenys ; D-027 exige ratification commune. D-012 contient déjà la cible Windows 10 x64, 4 Go RAM, i3/Pentium 4e gén., HD 4000+, 1366x768, 30 FPS, installation <2 Go, offline ; fiche de relevé et terrain 3–5 écoles inchangés. [Politique de confiance](https://github.com/Trigenys/Virtual-Learn/blob/feat/mpd-v3-2-persistence-core/spikes/tuf-offline/TRUST_AND_RECOVERY_POLICY.md) : seuils, rotations, durées proposées, heure et réconciliation, séparation des clés et références services internes ; non ratifiée. [Protocole de lab](https://github.com/Trigenys/Virtual-Learn/blob/feat/mpd-v3-2-persistence-core/spikes/tuf-offline/QUALIFICATION_LAB.md) : QEMU/swtpm/blkdebug, Azure vTPM sous licence, pas de virtualisation imbriquée garantie par GitHub, aucun lab payant lancé. [Commit c1cfbe9](https://github.com/Trigenys/Virtual-Learn/commit/c1cfbe9c3ff8297b83cde13d59045f208b815dcc) : garde SQLite Node commune aux opérations/maintenance, recovery auditée sous garde parent et contrôle état/ancre, tests kill réel et refus sur état incohérent/échec audit. [CI 46864261740](https://github.com/Trigenys/Virtual-Learn/actions/runs/46864261740) SUCCESS Linux/Windows ; aucune qualification matérielle, ancre TPM/service distante ni clé réelle. 13 intitulés stables, 34 critères et 12 sous-jalons inchangés. ST-06 PARTIEL.

Résultat vérifié : run 46864261740 SUCCESS, 179 SQL/CAS + 41 TUF/bridge = 220/220 par OS, deux contrôles Windows supplémentaires réussis, audit npm 0 chacun, 72 s écoulées. Les tests tuent un vérificateur Node tenant la vraie garde, refusent sa récupération vivant, conservent le marqueur après échec audit/état incohérent et vérifient la reprise. La récupération Node via wrapper parent et le scénario de mort simultanée parent/enfant restent à qualifier en intégration, sans les assimiler à une preuve physique. Politique proposée et accord hybride consignés, ratification commune et ancre/heure de production toujours ouvertes. Aucun changement de périmètre ni fusion.

**ST-06 — qualification lab et interruption parent/enfant (2026-12-02).** [bac50f2](https://github.com/Trigenys/Virtual-Learn/commit/bac50f2814c2a55c8a3b44a0e06bfd3d5e4cabcc) ajoute le test d'intégration parent Python puis enfant Node tués, récupération par wrapper, reprise TUF et préflight QEMU dans la CI existante. [Run 46865223331](https://github.com/Trigenys/Virtual-Learn/actions/runs/46865223331) : préflight Ubuntu effectivement exécuté avec qemu-io 10.2.1, 2 CPU, /dev/kvm présent, qemu-system-x86_64 et swtpm absents ; injection EIO read/write, intégrité des 4096 octets du disque synthétique, écriture/flush normal : 4/4 contrôles réussis. Aucun OS invité démarré, aucune preuve d'ancre TPM ou de coupure physique. Test intégré initial en échec sur validation d'incident Python : échappement incorrect CR/LF et journal JSONL. [Correctif e47c34b](https://github.com/Trigenys/Virtual-Learn/commit/e47c34b286f52f4a60ca578a702a5a53dea702a8) corrige ces défauts et vérifie les quatre entrées JSONL ; [CI 46865337153](https://github.com/Trigenys/Virtual-Learn/actions/runs/46865337153) SUCCESS sur les deux OS : 179 SQL/CAS + 42 TUF/intégration = 221/221 chacun ; 2 contrôles Windows et 4 contrôles QEMU Ubuntu supplémentaires réussis, audit npm 0 chacun. Le test réel parent Python tué puis enfant Node tué, refus tant que le vérificateur est vivant, reprise par wrapper, 4 entrées JSONL et revalidation TUF est passé. La récupération parent/enfant est qualifiée pour le prototype coopératif ; isolation des identités et autorisation réelle restent ouvertes. D-012 inchangé, aucune VM payante, aucune clé réelle ni fusion. ST-06 PARTIEL, 13 sous-critères et gates inchangés.


**ST-06 — lab TPM logiciel (2026-12-02)** : [commit 8883d02](https://github.com/Trigenys/Virtual-Learn/commit/8883d0271b6b661356575d5a143875d86d7e05e3), script test_tpm_lab.py, CI [46867581611](https://github.com/Trigenys/Virtual-Learn/actions/runs/46867581611) SUCCESS Ubuntu, 28 s écoulées, 179 SQL/CAS + 42 TUF/intégration + 7 contrôles TPM = 228/228, audit npm 0, SBOM et rapport tpm-lab.json générés. Vrai swtpm et commandes TPM2 NV sur état temporaire, TCTI localhost explicite, test incrément/persistance/refus écriture directe, rollback reçu seul puis restauration coordonnée état swtpm et reçu, plancher externe de fixture. Pas de TPM physique, VM Windows, authentification de l'autorité ni intégration TUF/TPM démontrée. Matrice Ubuntu seule pour ce commit de lab, preuve Windows 46865337153 conservée ; aucune modification du code applicatif. Les 13 sous-critères stables et ST-06 PARTIEL restent inchangés, D-012 et D-027 applicables. Aucun service ou VM payante créé.

**Preuve TPM logiciel** : swtpm 0.10.1 / tpm2-tools 5.7. Compteur NV 1 persiste au redémarrage, incrément 1→2, écriture directe rejetée ; reçu synthétique ancien (1) refusé avec compteur conservé (2). Restauration des fichiers swtpm et du reçu (1/1) acceptée par comparaison locale seule : limite démontrée, pas un succès de protection. Plancher externe de fixture (2) refuse cette restauration. Le test ne lie pas cryptographiquement le digest au compteur, ne prouve pas l'autorité distante, la fiabilité de l'heure ni l'ancrage matériel. Prochaine cible : protocole de liaison digest/génération et preuve d'autorité authentifiée, puis lab Windows selon ressources/licence ; aucune fusion, aucun passage ST-07.

**Recherche ST-06 — 2026-12-02.** Voir [benchmark Secure State Continuity et proposition hybride](../security/ST06_TRUST_CONTINUITY_RESEARCH.md) : TUF/Uptane, Android/ChromeOS, TCG NV_Extend/NV_Certify, Memoir/Ariadne, RATS, TBS/CNG/TSS, SQLite/RAUC. Comparer ancre de digest cumulatif et compteur + reçu authentifié, journal durable et reprise vérifiée, autorité Trigenys réutilisant les primitives existantes, temps fiable et lab Windows. Recherche documentaire uniquement, non ratifiée, aucun nouveau jalon, aucune CI ni VM lancée. ST-06 PARTIEL, D-012/D-027 et les 13 intitulés restent inchangés.


**ST-06 — Cryptographic State Binding / journal de reprise (2026-12-02).** [Commit d71d47e](https://github.com/Trigenys/Virtual-Learn/commit/d71d47e965745a1335c86f743e4125f500cdbb93), [CI 46869459000](https://github.com/Trigenys/Virtual-Learn/actions/runs/46869459000) Ubuntu SUCCESS, Windows FAILURE (nettoyage fixture : WinError 32, connexions SQLite de test non fermées). Prototype distinct trust_continuity.py : reçu déterministe lié à identité/dépôt/epoch/génération/précédent/plancher et aux octets/versions des quatre rôles TUF, SQLite FULL PREPARED durable, garde coopérative, NV_EXTEND puis readback et publication atomique ; reprise sans second Extend si ancre nouvelle, ancien état exige revalidation exacte, incohérence/perte journal refusée. Cinq états réellement vérifiés par tuf-js alimentent les tests mémoire sur deux OS et swtpm réel sur Ubuntu. Le vérificateur runtime reste inchangé : les fixtures sont vérifiées avant transmission au prototype, pas encore de cache candidat intégré. Temps OS non fiable, bootstrap fixture uniquement, droits NV de production non qualifiés, pas d'autorité authentifiée ni Windows TPM natif. Pas de model checking formel livré, seulement tests de fautes ciblés. Aucune dépense VM, aucune nouvelle dépendance npm ni fusion. Les 13 sous-critères et ST-06 PARTIEL restent inchangés.
Résultats Linux vérifiés : 179 SQL/CAS + 43 TUF/intégration, 7 contrôles du compteur NV, 13 contrôles de liaison avec swtpm réel (12 scénarios + persistance au redémarrage), audit npm 0. Les 12 scénarios de liaison sont aussi exécutés dans le test TUF avec ancre mémoire ; ne pas les compter deux fois. Correctif de fixture [275e8c8](https://github.com/Trigenys/Virtual-Learn/commit/275e8c8fbcf31f9d5ecd7216c3a46b8e9272d31e) ferme explicitement les connexions via contextlib.closing avant restauration/nettoyage. [CI 46869720312](https://github.com/Trigenys/Virtual-Learn/actions/runs/46869720312) SUCCESS Linux/Windows : 179 SQL/CAS + 43 TUF/intégration = 222/222 par OS, 2 contrôles NTFS/DACL supplémentaires sur Windows, audit npm 0 par OS, 65 secondes écoulées ; pas de nouvelle exécution swtpm pour cette correction de test. Preuves vTPM Linux non assimilables à une intégration Windows native.

**ST-06 — intégration du cycle de vérification et activation (2026-12-02).** [Commit dffb7a7](https://github.com/Trigenys/Virtual-Learn/commit/dffb7a793135a455c6a273c30fed5dfab2eed529), [CI 46872370429](https://github.com/Trigenys/Virtual-Learn/actions/runs/46872370429) SUCCESS Linux/Windows : 179 SQL/CAS + 44 TUF/intégration = 223/223 par OS, 2 contrôles Windows NTFS/DACL, 7 contrôles compteur + 13 liaison NV + 9 cycle packs sur swtpm réel Ubuntu, audit npm 0 par OS, rapports JSON/SBOM générés. Le candidat opt-in ContinuityTrustSession implémente authorize utilisé par TrustedPacks ; les primitives du vrai tuf-js sont mutualisées avec le prototype existant, le subprocess ne modifie que son cache isolé, amorcé depuis les octets exacts du journal ancré. Garde SQLite pendant refresh, préparation, engagement NV/readback et publication ; verdict seulement après engagement. Une révocation valide doit être persistée même si la fermeture transitive de manifests est refusée. Refresh échoué ne modifie pas l'état actif ; ancien ancrage avec PREPARED exige revalidation exacte, nouvel ancrage publie l'état ancré avant nouvelle vérification. Tests actual Packs/CAS/SQL sur deux OS (ancre mémoire) et swtpm Ubuntu, contrôles d'échec partiel, interruptions et rollback. Pas de migration/fallback implicites ni remplacement production, enrôlement fixture et heure OS, droits NV, isolation des processus et continuité de temps non qualifiés ; attestation distante à venir. Pas de nouveau jalon ni de dépendance npm, pas de VM payante. ST-06 PARTIEL, 13 critères inchangés.

Résultat : les neuf contrôles du véritable cycle packs passent avec swtpm et avec ancre mémoire, y compris révocation d'une dépendance, échec refresh isolé, reprise PREPARED, restauration de journal. Statut global PARTIEL ; prochaine preuve : NV Certify et challenge-response avec clé d'attestation enrôlée, puis temps fiable, qualification native Windows, isolation OS et terrain.

**ST-06 — Remote Attestation / NV Certify (2026-12-02).** [618d00b](https://github.com/Trigenys/Virtual-Learn/commit/618d00b538b48dbff0d047f5f4d42509aa5b15ac), [CI 46873696700](https://github.com/Trigenys/Virtual-Learn/actions/runs/46873696700) SUCCESS Ubuntu : 179 SQL/CAS + 44 TUF/intégration (test attestation ignoré dans la passe générique, exécuté ensuite), 13/13 contrôles NV Certify dans le vrai swtpm, audit npm 0, SBOM et rapport JSON générés, 33 s écoulées. Candidat de laboratoire : vraie AK RSA2048 créée sous EK dans swtpm, enrôlement fixture préalable épinglant clé publique, qualified name et Name du template NV EXTEND. OpenSSL vérifie signature SHA256/RSA, parseur borné TPMS_ATTEST NV vérifie type, identité, nonce, index, offset et digest. Autorité SQLite indépendante du dossier de l'état client, challenge aléatoire à usage unique avec TTL serveur et contexte, transaction consommation+CAS du checkpoint+audit ; réconciliation exige chaîne continue de reçus depuis checkpoint et preuve finale. Tests avec vraies métadonnées TUF précédemment vérifiées, rejet rejeu, mauvais nonce/identité/index, altération, expiration et saut de checkpoint. CI ciblée Ubuntu seule : pas de nouvelle preuve Windows, pas de production. Enrôlement EK/AK réel, activation credential, politique d'autorisation NV, validation indépendante des métadonnées, rétention de chaîne, endpoint authentifié et réponse signée, UTC fiable et qualification Windows/matériel restent ouverts. Aucun nouveau jalon ni modification des 13 sous-critères. ST-06 PARTIEL. Aucune VM ni service payant ni fusion.

Preuves vérifiées : AK réelle de lab et index épinglé, bonne preuve acceptée, rejeu/mauvais nonce/identité/epoch/signature/contenu/index/trailing bytes rejetés, challenge valide conservé en cas de soumission invalide, chaîne de deux transitions hors ligne requise, preuve ancienne encore non consommée refusée après avance du checkpoint, expiration et audit atomique confirmés. Dernière preuve Windows 46872370429 inchangée, pas de TPM Windows natif. Prochaine cible : enrôlement avec MakeCredential/ActivateCredential et preuve de possession AK/EK, puis contrat de réconciliation authentifié, vérification des métadonnées côté autorité et checkpoint signé. La réconciliation du prototype utilise des reçus de fixtures et non encore un journal historique complet du client. Ne pas présenter la référence SQLite comme une autorité distante déployée.