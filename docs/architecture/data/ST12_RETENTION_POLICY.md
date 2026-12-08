# ST-12 — Rétention P-03, inventaire candidat (2026-12-08)

Issue #58. Accord borné de poursuivre les travaux indépendants reçu. PR empilée sur #106, départ 2abf3fb20a568ec698dcb78982a7091960715cb7 ; composition et DT01 SUCCESS, SR03 FAILURE #105 ouvert. Critère canonique inchangé, pas de fusion, purge, export réel, activation ou ratification.

## Réutilisation et source de vérité

P-03 dans [OPERATIONAL_DATA_POLICIES.md](OPERATIONAL_DATA_POLICIES.md), blob 5e427c33387f2b80bbf29ff32638718f01748af7 (V3.2, PROPOSÉ, D027) ; P-01, P-02 et P-07, INV-15/34/36, dictionnaire M/W/K/C/O/E ; D030 à confirmer. Registre réel policy_versions (SQL 001) immuable, scoped et versionné, sans preuve d'approbation suffisante. Pas de nouveau registre persistant ni migration. Le module storage_retention_audit.py expose une version de lecture P-03/V3.2/candidate-1 et une empreinte de représentation. Celle-ci ne ratifie ni ne signe la politique. Les paramètres restent indicatifs, aucune horloge ni TTL destructif. Aucun avis juridique ; la loi citée dans P-03 doit être qualifiée séparément avec un juriste et l'établissement.

## Contrat et protection

- Non remis, pending, ACK absent/ambigu : conserver. Remise confirmée : conserver aussi, réception technique ne prouve ni archivage ni réconciliation. Aucun TTL automatique.
- Enseignant : toutes remises reçues, évaluations, résultats et historique de sélection sont conservés, même retrait de la sélection officielle. Pas de mutation des preuves.
- Checkpoints, preuves, rapports, outbox/inbox, reçus, politiques : comptage, pas de sélection d'objets à purger. Pas de lecture/export du payload ou d'identifiants élèves dans le rapport. Bornes 100000 observations cumulées (catégories chevauchantes, pas nombre de personnes ni délai dur).
- Raccordement lecture réelle : DC03 owner, DB06 vérification historique/profil/version, SQLite query_only dans transaction ; le scan bas niveau suppose un snapshot de confiance. Les clés et identités de politiques restent dans la base ; aucune approbation inférée. Les scopes d'accès métier, legal holds et pins externes ne sont pas qualifiés. ST10/ST11 non autorisants.
- Sortie retain-all, complete=false, delete_authorized=false, export_authorized=false, quota_release_authorized=false. Diagnostic agrégé, pas journal d'audit métier durable, pas de preuve de couverture exhaustive. Les catégories non observées restent protégées par absence d'API destructive.

## Qualification prévue

Réutiliser fixtures Portable S/T : travail non remis, remise pending, reçu/ACK réel de fixture, sélection officielle, résultats finalisés, retrait de sélection sans perte d'historique, déterminisme et refus hors transaction lecture. Composed gate : bases A/S/T v9 WAL/DELETE, propriétaire exclusif, intégrité/FK, sans données métier pour les six sous-cas par OS. DT01 couvre les fixtures métier S/T. Aucun nouveau workflow ni dépendance. Relever résultats exacts sur #58.

## Suite

1. Matrice d'autorisation par catégorie et scope, décisions versionnées avec preuve et revue D027 (aucune durée ratifiée par le présent prototype).
2. Export autorisé de fixture, minimisation, audit et conservation des preuves ; relecture du contrat P-01/P-02.
3. Ledger de décisions de suppression/réapplication après restore ST11, simulation et réconciliation ST10 ; préserver pending/officiel et refus hors autorité. Ne pas modifier les triggers protecteurs ni activer la purge effective sans preuve et autorisation.
4. Qualification résiduelle juridique, stack, sécurité #105, preuve et revue conjointes. ST12 n'est pas VALIDÉ.


## R1 — Matrice d'autorité candidate (APL-VL-ST12-R1-001)

Prévision prospective confirmée dans [#58](https://github.com/Trigenys/Virtual-Learn/issues/58#issuecomment-7515684582) avant édition : départ 2026-12-08T11:37:40Z, SHA 480b3faa, 4/8/16 min calendaires et 1/2/4 h-agent séparées. Périmètre strict : matrice et tests de décision. Aucun export, ledger, restauration ou purge.

Version P-03/authority/candidate-1, représentation canonique et empreinte liée à la représentation de P-03/V3.2/candidate-1. Les 20 règles sont des **propositions de demandes de revue**, pas des droits d'exécution :

- Élève : demande de revue d'export des propres travaux, remises et preuves dans son affectation ; aucune suppression ni droit sur les notes officielles par cette matrice.
- Enseignant : demande de revue d'export pour les travaux et dossiers officiels de l'affectation autorisée ; pas de purge directe.
- Responsable de rétention (rôle métier candidat à définir/ratifier, distinct de l'administrateur technique) : demande de revue de purge des catégories prévues, archivage officiel, compactage ledger de séance, rotation backup ; pas de purge de travaux non remis/non confirmés.
- Opérateur : demande de revue de rotation des logs, restauration et GC sur l'installation autorisée ; aucun droit pédagogique implicite.
- Scope exact (kind, installation-id, object-id), identifiants opaques BLOB16 ; installation, session et affectation ne s'héritent pas automatiquement. Le modèle compare des assertions synthétiques, ne prouve pas l'authentification, appartenance scolaire, affectation personnelle, ownership ou délégation. Un scope d'affectation partagé ne suffit pas à autoriser l'accès d'un élève aux données d'un autre. Le rôle admin générique n'a aucune règle implicite.
- Une demande de revue destructrice est incompatible si travail non remis/pending, protection signalée ou hold. Un hold absent fourni par le caller n'est pas une preuve d'absence. Les preuves officielles restent protégées ; une revue de purge éventuelle exige politique adoptée, autorité compétente et justification/archivage/audit. L'âge, réception ACK, hash ou correspondance de scopes ne constituent jamais une autorisation.
- Politique et matrice doivent correspondre aux empreintes attendues ; un statut RATIFIED/APPROVED déclaré par l'appelant est refusé. Pas de vérificateur de ratification ni de rôle/scopes réel ajouté. Toute exécution retourne DENY, même une demande de revue compatible. Aucun identifiant de scope ni payload dans la décision. Pas de migration, registre d'autorité parallèle, export ou mutation.
- Tests ajoutés à la gate composée existante : règles explicites, refus par défaut, changement installation/objet/type de scope, identités invalides, politique/matrice périmées, fausse ratification, hold, protections, séparation de rôles et absence d'autorisation sur l'ensemble des règles. Résultats à relever dans #58, sans recalcul rétroactif de la prévision.


## R2 — Projection minimisée de fixture (APL-VL-ST12-R2-001)

[Prévision prospective #58](https://github.com/Trigenys/Virtual-Learn/issues/58#issuecomment-7515870935) : départ 2026-12-08T11:45:41Z, head bb1bf13d, 3/6/12 min calendaires et effort séparé 1/2/4 h-agent. Périmètre strictement synthétique.

Version P-03/export-fixture/1 : catalogue fermé de cinq catégories (non remis, pending, confirmé, dossier officiel, preuve scientifique). L'appelant ne fournit aucun payload, connexion DB, chemin ou destination. Projection d'une sélection explicite de 1 à 3 champs de métadonnées fixes (état, nombres de révisions/preuves/évaluations selon catégorie) ; refus doublons, champs inconnus, joker et champs sensibles. Les champs privés synthétiques (nom, identité externe, texte, preuve brute, score, secret) ne sortent jamais. Ce n'est pas un export complet de dossier scolaire ni une anonymisation démontrée.

Les identités et scopes sont des constantes de fixture, sans rapport avec une personne réelle. La matrice R1 est réutilisée pour la demande de revue ; la projection refuse aussi le pair appartenant à la même affectation, faute d'identité sujet de fixture correspondante. Le rôle enseignant de fixture peut demander la projection officielle ; étudiant ne le peut pas. Aucun droit opérationnel ajouté.

Reçu diagnostique déterministe : empreinte de représentation politique/matrice, résultat, motifs fermés, nombre de champs, empreinte de la demande canonique (identité/requête/scope/selection synthétiques) et de la projection, checksum du reçu. Refus : projection absente, pas de digest de demande/payload ni echo des entrées invalides ; reçu non durable et non signé. Pas de preuve de fraîcheur, anti-rejeu, authenticité ou journal de traitement réglementaire. Les hash de données réelles ne seraient pas une preuve d'anonymisation. Tout reçu garde synthetic_only=true, export_authorized=false, delete_authorized=false, quota_release_authorized=false. Aucun canal de publication, enregistrement disque, export opérationnel, purge, ledger ou restore.

Qualification via test_export_fixture dans la gate composée existante : allowlist par catégorie, minimisation, refus rôle/sujet/scope/version/statut/champs, déterminisme et liaison des empreintes. Résultats et mesures réelles dans #58, sans nouveau mesureur ni changement de critère canonique.


## R3 — Journal synthétique et réapplication diagnostique (APL-VL-ST12-R3-001)

[Baseline prospective](https://github.com/Trigenys/Virtual-Learn/issues/58#issuecomment-7516156431), départ 2026-12-08T11:57:47Z, head 6360bd08, 4/7/14 min calendaires, effort séparé 2/4/8 h-agent.

P-03/suppression-fixture/1 : journal indépendant du snapshot, racine privée préprovisionnée et owner DC03, maximum 64 événements de 4096 octets, publication DB06 sans écrasement et admission ST08. Événements synthétiques seulement (quatre sujets numérotés fixes), demande de revue/hold/annulation, version politique/matrice et snapshot liés, numéro strict et hash précédent. Vérification des octets canoniques et ancre attendue (nombre, digest terminal) conservée par l'appelant hors du snapshot et du journal ; ce n'est ni une signature, ni un mécanisme de conservation de l'ancre, ni une protection contre un opérateur qui contrôle journal et ancre. Une ancre ancienne ne permet pas de reprendre un journal plus récent. Fichier temporaire ou inconnu bloque, jamais promu ou effacé ; réconciliation purement diagnostique, pas de récupération automatique du cas publication réussie mais ancre externe non mise à jour.

Restauration : réutilise la fixture ST11 WAL/DELETE, y ajoute une table synthétique dédiée avant backup (aucune migration canonique). Journal indépendant alimenté après restauration ; vérification du backup attendu, du reçu de restauration attendu, des octets DB et de la réconciliation ST10 actuelle, owner des trois racines, candidat non activable. Catalogue strict de quatre enregistrements, un confirmé et réconcilié, un pending, un dossier officiel, un confirmé non réconcilié. Les demandes post-snapshot sont rejouées en mémoire ; un hold est collant, annulation retire la demande. Seul un confirmé réconcilié sans hold peut apparaître dans la liste simulée. Aucune ligne supprimée ou masquée dans la DB, aucun crédit quota, aucun nouveau droit. L'historique de décisions est synthétique et non ratifié. L'exercice ne constitue pas un registre juridique, une vraie procédure de suppression ni une barrière d'admission sur une installation réelle.

Tests : même réconciliation répétée, refus ancre ancienne, troncature, modification d'un événement, reçu incorrect, propriétaire concurrent et échec injecté avant publication ; les quatre sujets restent en DB, octets DB inchangés, intégrité/FK, marker absent. Les campagnes ST11 plain existantes permettent aussi d'exercer le volume distinct logique Linux. L'arrêt brutal du processus de ce ledger et son cycle de rétention, signature/ancre de confiance, identité/autorité réelle, legal holds et replay complet opérationnel restent à qualifier. Aucun export ni purge effective, aucun nouveau mesureur/workflow. Résultats exacts à enregistrer dans #58.


## R4 — Revue de sortie expérimentale (2026-12-08)

Les sections historiques de préparation ci-dessus sont conservées ; les résultats exécutés suivants les complètent. Critère canonique #58 inchangé : « Politiques P-03 versionnées et approuvées, données officielles/non remises conservées, purge/export/audit/restore et réapplication des suppressions ; aucune durée candidate traitée comme obligation légale. »

### Preuves vérifiées

- R0 : [composition 48049442906](https://github.com/Trigenys/Virtual-Learn/actions/runs/48049442906), 31/31 par OS, 12 sous-cas A/S/T WAL/DELETE ; [DT01 48049444465](https://github.com/Trigenys/Virtual-Learn/actions/runs/48049444465) 349/349 par OS, fixtures métier S/T (non remis, pending, ACK, officiel, résultats finalisés après retrait de sélection). A peuplé non qualifié.
- R1 : [48051794320](https://github.com/Trigenys/Virtual-Learn/actions/runs/48051794320), 32/32 par OS, 20 règles de demande de revue ; aucune autorité effective.
- R2 : [48053095953](https://github.com/Trigenys/Virtual-Learn/actions/runs/48053095953), 33/33 par OS, cinq catégories de projection synthétique et reçu diagnostique non signé/non durable.
- R3 : [48055099479](https://github.com/Trigenys/Virtual-Learn/actions/runs/48055099479), head 5ee5779bec1e1b62a2084d148ac33be04d606f52, [Linux](https://github.com/Trigenys/Virtual-Learn/actions/runs/48055099479/job/147438516177) 33/33 (5.113 s) + 4/4 (0.885 s), [Windows](https://github.com/Trigenys/Virtual-Learn/actions/runs/48055099479/job/147438515621) 33/33 (24.250 s). Six marqueurs REPLAY_FIXTURE_PASS, deux sur volume logique distinct Linux ; marqueurs authority/export et douze sous-cas profils confirmés de nouveau. Module storage_retention_audit.py blob 8c27359cba0970fcb83a269984ab8300d423ec3c, SHA256 36099453627706d9969a0524fe1468f30145b4c70cd6269c5005d38a74a46d26 identique dans les deux logs. Références composées DC03 41f091b08e9a019d32575b1f368e6e42b6f8b2ae, DB06 0c7e75007d8d5cb377e0689a9c2101765fd18d9a. Python 3.13.18 Linux / 3.13.17 Windows. [DT01 48055100070](https://github.com/Trigenys/Virtual-Learn/actions/runs/48055100070) SUCCESS ; [SR03 48055099905](https://github.com/Trigenys/Virtual-Learn/actions/runs/48055099905) FAILURE, #105 ouverte.
- Les suites rejouées ne sont pas cumulées comme preuves indépendantes. R3 interruption injectée avant publication, pas arrêt brutal réel du ledger ; les arrêts réels ST11 ne sont pas transposables à ce ledger.

### Correspondance au critère de sortie

| Exigence existante | Preuve candidate | Reste ouvert |
|---|---|---|
| P-03 versionnées et approuvées | Représentation versionnée, digest et matrice, refus d'une ratification déclarée | Approbation D027, établissement/juriste, preuve d'autorité réelle, adoption et cycle de politique |
| Données officielles/non remises conservées | Inventaire read-only et fixtures S/T, résultats historiques, hold et pending | Couverture réelle, A peuplé, autorité des holds et références externes |
| Purge/export/audit | Simulation de revue, projection fermée, reçu diagnostique et journal de décisions synthétiques | Autorisation métier et légale, export opérationnel et archivage, audit durable, exécution de purge et preuve de résultat ; aucun effacement activé |
| Restore et réapplication | Six réconciliations de candidat ST11, comparaison DB/receipt/backup, ré-audit ST10 et replay idempotent sans mutation | Ancre authentifiée hors sauvegarde, gestion atomique de l'avance ancre/journal, reprise de publication, réapplication opérationnelle, admission avant activation, cycle de rétention des backups |
| Durées candidates non légales | Aucun TTL destructif, distinction PROPOSED | Qualification juridique et paramétrage ratifié |

Aucun critère supplémentaire ni modification de baseline. Périmètre expérimental R0–R3 consolidé, R4 soumis à revue indépendante ; ST12 PARTIEL proposé sur #107, 0/1 critère canonique accepté. Pas de preuve de suppression effective ; pas d'acceptation automatique ni de passage de la gate backend.

### APL

Trois observations comparables (départ déclaré→dernière preuve composée) : [R1](https://github.com/Trigenys/Virtual-Learn/issues/58#issuecomment-7515747474) 141.9775 s / 480 s ; [R2](https://github.com/Trigenys/Virtual-Learn/issues/58#issuecomment-7515934933) 138.3651648 s / 360 s ; [R3](https://github.com/Trigenys/Virtual-Learn/issues/58#issuecomment-7516235199) 164.7308453 s / 420 s. Total fenêtres disjointes 445.0735101 s / 1260 s, ratio descriptif 0.35323, erreur relative signée moyenne -64.26 %, 0/3 dans plages de jugement (non probabilistes). Même chantier et forte réutilisation ; pas de coefficient généralisable, pas de mesure d'effort. [R4 baseline documentaire](https://github.com/Trigenys/Virtual-Learn/issues/58#issuecomment-7518490788) endpoint dernier commit documentaire vérifié, distinct des trois paires, CI éventuelle séparée. Aucun nouveau mesureur ni recalibration rétrospective.

### Suite

Clôture des travaux expérimentaux ST08–ST12, pas du chantier canonique. Revue indépendante de #107, décisions D027 et résolution #105 avant intégration ; consolider les dépendances de #99 → #103 → #104 → #106 → #107 dans cet ordre avec contrôles après chaque intégration, sans fusion implicite. Ne pas répéter les campagnes acquises ; concentrer les nouveaux travaux sur les gates résiduelles ST06/07, qualification cible et gouvernance P03. Vérifier les autres domaines Database & Storage avant ouverture du backend métier.
