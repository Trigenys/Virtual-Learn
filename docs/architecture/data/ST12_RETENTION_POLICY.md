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
