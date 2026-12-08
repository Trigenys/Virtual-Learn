# ST-08 — Pression WAL : contrat commun avec DC-03

2026-12-04 — Rattachement SE-05 / #54, interface avec DC-03 / #44. Prototype consultatif, pas de nouveau scheduler ni choix de stack.

## Recherche verticale
- [SQLite WAL](https://www.sqlite.org/wal.html) : end marks des lecteurs, starvation, recyclage du fichier WAL après checkpoint.
- [sqlite3_wal_checkpoint_v2](https://www.sqlite.org/c3ref/wal_checkpoint_v2.html) : PASSIVE sans busy-handler, résultat potentiellement partiel même si busy=0 ; valeurs -1 non exploitables ; ne pas assimiler PASSIVE à une opération sans I/O. Taille allouée et dette en frames distinctes.

## Recherche horizontale
- [PostgreSQL 18, WAL](https://www.postgresql.org/docs/18/runtime-config-wal.html) : max_wal_size est une cible souple, conserver une marge indépendante. Ne pas importer le serveur.
- [RocksDB, Write Stalls](https://github.com/facebook/rocksdb/wiki/Write-Stalls/acd88059173ac0f0e723fe3dfbf35803e7129dd8) et [Low Priority Write](https://github.com/meta/rocksdb/wiki/Low-Priority-Write) : ralentir les travaux de fond en fonction de la dette, sans transposer les seuils LSM.
- [Welsh, Culler, Brewer, SEDA, SOSP 2001](https://doi.org/10.1145/502059.502057) et [Welsh/Culler, USITS 2003](https://www.usenix.org/legacy/publications/library/proceedings/usits03/tech/full_papers/welsh/welsh_html/usits.html) : admission par étape, surcharge adaptative. Adapter au stockage local ; pas de rejet silencieux ni perte de travaux élèves.

## Recherche interne / RAIDER
PR #85, head 41f091b08e9a019d32575b1f368e6e42b6f8b2ae, inspection dc03_wal.py et dc03_runtime.py : Checkpoint(journal,busy,log_frames,copied_frames,elapsed_ms), reader_status, read deadline, checkpoint_if_idle, maintenance_tick cadencé et réserve libre. Preuve historique CI 47215362174 sur 7ab5e74 et DB06 c9a16a03 : 71 PASS / 3 N/A. PR #85 ouverte, non intégrée à #99, gates inchangés. Adopt après intégration coordonnée. Ne pas dupliquer owner/queue/maintenance ni lancer checkpoint depuis ZipAdmission sous _operation. Le producer DC-03 devra ajouter l'epoch d'owner et horodatage monotone au résultat, invalider après restauration/changement de propriétaire et après mutation pertinente ; contrat proposé, pas de branchement réalisé.

## Politique candidate (pure)
storage_wal_pressure.py : calcul consultatif pour opérations différables uniquement, seuils et âge max explicites sans valeur de production, aucun changement des allowances.
1. Vérifier headroom global observé et cap WAL avec croissance prévue (pas de double addition).
2. Observation absente, périmée, future ou d'une autre génération : UNKNOWN ; aucune permission implicite, demander nouvelle mesure au propriétaire existant.
3. Journal DELETE : pas de dette WAL ; le contrôle de capacité reste applicable.
4. WAL : dette = log_frames - copied_frames. Busy ou dette >= stop : DEFER. Dette >= notice : MAINTENANCE. Sinon READY. READY n'est pas une autorisation d'écriture. Ne pas conclure à l'identité d'un lecteur depuis une dette.
5. Le writer existant doit arbitrer la file, la pression, les opérations prioritaires et les erreurs. Aucun sommeil/retry, aucun checkpoint destructif ni fermeture forcée d'un lecteur. Ne jamais utiliser cette politique pour supprimer/refuser silencieusement les travaux non remis. Aucun mécanisme de réservation physique.

Les seuils restent des paramètres de recherche, pas une calibration. L'âge seul ne garantit pas la fraîcheur après une mutation ; échantillon et génération fournis par owner de confiance. La dette est en frames et dépend de la taille de page ; calibration par profil avant emploi. La vérification conservatrice de croissance ne crédite pas l'espace WAL recyclable. Les résultats restent consultatifs ; pas de binding à DC-03, TUF, writer SQL global ou UI.

## Preuves
Local Linux x86_64 6.18.64, Python 3.13.5 / SQLite 3.46.1 : python -m unittest -v test_storage_wal_pressure, 7/7 OK en 0,015 s. Deux blobs vérifiés : code b8ebb89a91e387b35f5aecaea3e9510ec265c0da, test 58561b29d08e61b5f085bf3e15a9456a7cee5954. DB jetable réelle, 16 updates, lecteur épinglé, décision DEFER, lecteur libéré, PASSIVE 16/16, fichier WAL inchangé à 65952 octets, décision READY, valeur 16 et integrity_check OK. Test unitaire isolé, pas de test DC03 ou ZIP/TUF intégré, ni Windows. Seuils des tests 2/8 frames et âge 100 ns artificiels. CI c0e951a : 9 failures / 1 skipped ; impact sans étape, cause non démontrée. Pas de fusion #99 ni fermeture #54.

Next : intégration de l'observation au contrat DC-03 après revue, calibration multi-page et charge de lecture/écriture avec vrai Packs.stage, qualification ENOSPC/EIO sur laboratoire autorisé ; conserver travaux compression glTF/KTX2/meshopt/Draco dans ST-08. Gates ST-06/07/08 et D-027 inchangés.

## Charge mixte mesurée
Voir [ST08_MIXED_WORKLOAD.md](ST08_MIXED_WORKLOAD.md). 18 cas Linux, vrai registre et catalogue, saves synthétiques. 42/42 checkpoints planifiés complets sans charge mixte, 40/42 mixte lecteur court, 0/42 mixte lecteur épinglé ; dette finale pinned résorbée dans 6/6 cas après libération. Aucune modification du scheduler, seuil non fixé. Résultats descriptifs seulement.
