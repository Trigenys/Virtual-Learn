# ST-11 — Cohérence sauvegarde DB/CAS/manifestes (prototype, 2026-12-08)

Issue #57, accord borné de démarrage ST11 reçu. Branche empilée sur #104 d3d37b74. Qualification composée et SQL précédentes SUCCESS, SR03 ACTION_REQUIRED #105 non résolu. Aucun changement de baseline, fusion, déploiement, purge ST10 ou décision D027.

## RAIDER
DB06 migration_runner._backup et migration_durability réutilisés : copie SQLite online, mode DELETE autonome, integrity_check/version, publication sans écrasement et synchronisation. ST06 authority_backup.py distinct : inventaire/backup/encryption/upload de l'autorité ; ne pas assimiler à une sauvegarde applicative. Réutilisation de DC03 maintenance/InstallationOwner, inventory ST08, parseur manifest, fingerprint et limites ST10. Pas de nouveau scheduler ni dépendance.

## Contrat candidat
- Source quiescente sous owner ; destination séparée, privée, préprovisionnée avec marker DC03, vide sinon, sous second owner. Volume distinct exigé par défaut via st_dev ; mode même volume explicite pour fixtures, ne démontre pas support distinct. Une différence de volume logique n'est pas une indépendance matérielle. Windows fixed-volume contract DC03, ACL racine/marker ; ACL de chaque descendant et support amovible non qualifiés.
- Copie DB06, historique/identité profil/version et FK/integrity ; comparaison des registres, manifests exacts et SHA256, identité pack/version/sequence, arêtes dépendances et descripteurs/tailles CAS. Copie vérifiée de chaque asset enregistré, y compris non atteint ; aucun effacement des objets source. Pas de copie des orphelins non enregistrés, cache, trust, sauvegardes historiques, exports externes ou staging. Manifestes exacts conservés dans DB, pas de réauthentification de signatures ou de réactivation.
- 128 Mio DB+assets, 4 Mio record, contrôle de réserve destination 4 Kio et préflight, valeurs de laboratoire non ratifiées, pas de réservation physique ou plafond dur intra-backup SQLite. Source inventory avant lecture. Publication completion.json uniquement après copie/contrôle ; pas d'écrasement, aucune promotion des destinations partielles. Les résidus restent pour diagnostic. Verify reouvre la DB autonome et recalcule hash DB/CAS et cohérence. Le record n'est ni signé ni une preuve d'origine contre modification coordonnée.
- Plaintext de laboratoire uniquement, pas de backup utilisateur réel. GPG DB06 et authority à réutiliser lors du prochain incrément pour l'ensemble cohérent ; clés, rétention, stockage externe, restauration sur nouveau root, admission et réconciliation ST10, preuve de reprise, RPO/RTO et coupure électrique restent ouverts.

## Qualification prévue
Tests WAL/DELETE : vraie DB06 migrée, pack de fixture actif, CAS réel, copie vérifiée, registre et état métier, concurrence owner, refus destination non vide/même volume par défaut, copie interrompue sans completion et altération même taille refusée. Gate composée existante et tmpfs Linux existante pour preuve de volume logique distinct (source tmpfs, destination runner), pas de nouveau laboratoire. Résultats à relever dans #57. Pas de restauration dans cet incrément.


## Revue de sortie P1 — R4 (2026-12-08)

Cette section supersède les indications historiques « qualification prévue », « restauration non implémentée » et « chiffrement à faire » ci-dessus. Les observations initiales sont conservées. Critère canonique #57 : « SQLite backup prototype ; cohérence DB+CAS+manifestes, chiffrement/ACL selon risque, intégrité et restauration testée sur support distinct. » Aucun changement de critère, de baseline v1.1 ou de D-027. PR #106 draft, empilée sur #104, non intégrée.

### Contrat effectivement livré

- R0 : sauvegarde cohérente DB06/DC03, tous les assets enregistrés, manifestes exacts contenus dans SQLite, vérification des relations et du catalogue. Destination neuve sous owner ; completion.json après vérifications.
- R1 : restauration candidate autonome DELETE dans une nouvelle racine, sans marker d'admission dans le candidat. Digest attendu du reçu, admission ST08, contrôles SQLite/CAS/manifeste et réconciliation ST10. Pas de remplacement de l'installation source, activation, adoption du trust, purge ou crédit quota.
- R2 : enveloppe OpenPGP portant sur la totalité du backup vérifié, réutilisation DB06 _encrypt/_gpg, trousseau public seul au chiffrement, clé privée de fixture séparée. ZIP_STORED borné, noms de sortie dérivés du contrat plutôt que de chemins arbitraires. Reçu et digest attendus fournis par un registre de confiance à qualifier ; chiffrement seul ne prouve ni origine ni fraîcheur. Le backup source en clair reste conservé. Staging privé, nettoyage normal non assimilé à un effacement sécurisé.
- R3 : helpers communs pour création privée des fichiers et descendants restaurés, DACL Windows héritée puis contrôlée et modes POSIX restrictifs ; diagnostic inspect_interrupted sous owner, inventaire borné et refus des permissions non conformes. Résidus non promus ni supprimés, retry uniquement sur nouvelle destination. Pas de reprise in-place. Les arrêts sont réels à des frontières contrôlées avant publication (fsync du temporaire dans la fixture).

### Registre des preuves exécutées

Révision code de sortie 0dc6ac4b4a0352ff28b02e7ec8430d3d22686421 ; CI PR checkout composé a9c92b5f509a1aaf7846632e5de28dbd9b2bc780. Sources vérifiées dans les deux logs : storage_consistent_backup.py blob 30bca4102dfd16e99d98a7d1ff1a8b6b9d2b83dc, SHA256 1042703eb1e0a3b12fa874b2969c8adebac9d1b36005c290cb08a94143b5e0d9 ; storage_sealed_backup.py blob 5048da03ab1f54d953b2868b575b6391b6b10a6d, SHA256 7027235879c45d40d506ad63e57828faf94d858d35a485b04e1e6a1dc964737c. Références composées DC03 41f091b08e9a019d32575b1f368e6e42b6f8b2ae et DB06 0c7e75007d8d5cb377e0689a9c2101765fd18d9a. Commandes existantes : python -P -m unittest -v dc03_storage_integration_test test_derived_cache ; complément Linux PackIntegration et BackupIntegration sur tmpfs dédié. Python 3.13.18 Linux, 3.13.17 Windows.

| Incrément | Preuve | Résultat et limites |
|---|---|---|
| R0 | [48041080556](https://github.com/Trigenys/Virtual-Learn/actions/runs/48041080556) | 29/29 par OS ; six sauvegardes plain dont deux volume logique distinct Linux. |
| R1 | [48042357878](https://github.com/Trigenys/Virtual-Learn/actions/runs/48042357878) | 29/29 par OS ; six restaurations plain dont deux volume logique distinct, snapshot après changement source, activation interdite. |
| R2 | [48045615982](https://github.com/Trigenys/Virtual-Learn/actions/runs/48045615982) | 30/30 par OS ; quatre allers-retours OpenPGP WAL/DELETE, refus trousseau privé côté backup, absence clé privée côté restore, ACL et ciphertext altéré. Première CI 48045343200 Windows en échec DACL, corrigée sans assouplissement. |
| R3 | [48046827283](https://github.com/Trigenys/Virtual-Learn/actions/runs/48046827283) | 30/30 par OS, quatre complémentaires Linux dont deux ST08 ENOSPC. Six sauvegardes/restaurations plain, quatre cas OpenPGP, huit arrêts réels et nouvelles tentatives (deux par cas). Première CI 48046656963 Linux en échec mode shard CAS, Windows annulée malgré tests OK ; corrigée. |
| SQL / sécurité | [DT01](https://github.com/Trigenys/Virtual-Learn/actions/runs/48046827811), [SR03](https://github.com/Trigenys/Virtual-Learn/actions/runs/48046827982) | DT01 SUCCESS ; SR03 FAILURE, #105 ouvert. Pas de conclusion sécurité globale verte. |

Les nombres ne sont pas cumulés comme tests indépendants : les suites rejouent les mêmes oracles. Logs finaux [Linux 147410119784](https://github.com/Trigenys/Virtual-Learn/actions/runs/48046827283/job/147410119784), [Windows 147410119447](https://github.com/Trigenys/Virtual-Learn/actions/runs/48046827283/job/147410119447). Volumes distincts observés uniquement plain sous Linux (tmpfs/volume runner), pas support physique indépendant, pas combinaison chiffrée + volume distinct. Les huit interruptions sont sur même volume.

### Mesures et qualification résiduelle

Mesures R3 par perf_counter_ns existant, une observation par mode/OS : retry seal / restore + vérification, Linux WAL 19.636180 / 34.063556 ms, DELETE 18.940177 / 33.808872 ms ; Windows WAL 172.730900 / 199.389000 ms, DELETE 170.333000 / 188.124200 ms. Aucun percentile, pas de RTO opérationnel. Une ligne commise après le snapshot absente du candidat mais présente dans source : perte logique d'une ligne de fixture, pas RPO temporel. Les durées de tests et fenêtres calendaires APL ne sont pas effort actif.

Délimitation de la couverture, sans ajouter de critères canoniques :
- Cohérence/integrité : démontrées en laboratoire A, WAL/DELETE, données synthétiques ; pas couverture de toutes données externes, profils peuplés S/T, historique backups, trust, exports ni réauthentification.
- Chiffrement/ACL selon risque : démonstration de laboratoire, clés de test et propriétaire coopératif. Pas de gestion opérationnelle du cycle de vie des clés, reçus authentifiés, nettoyage sécurisé, ACL contre administrateur. Inspect_interrupted vérifie taille/inventaire/permissions, non identité cryptographique de chaque résidu. La confidentialité des résidus en clair dépend de la protection du volume et de sa garde.
- Support distinct : volume logique Linux qualifié, indépendance matérielle et support cible non démontrés. Limites de taille et réserve de labo, préflight sans réservation dure. Coupure électrique et interruption post-publication non qualifiées. La combinaison chiffrée + support distinct n'est pas prouvée.
- Intégration : stack cible, qualification sécurité et revue conjointe, fusion et preuve terrain restent ouvertes. ST10 ne peut pas inférer de l'existence de ce prototype la complétude des pins externes/chiffrés ; aucun déblocage de purge.

### APL / décision de sortie

[Baseline v0](https://github.com/Trigenys/Virtual-Learn/issues/57#issuecomment-7514077310) 20/40/80 h-agent lot complet ; [P1](https://github.com/Trigenys/Virtual-Learn/issues/57#issuecomment-7514331433) 7/14/28 h-agent prototype restant. [R1](https://github.com/Trigenys/Virtual-Learn/issues/57#issuecomment-7514392756), [R2](https://github.com/Trigenys/Virtual-Learn/issues/57#issuecomment-7514852583), [R3](https://github.com/Trigenys/Virtual-Learn/issues/57#issuecomment-7515029904) ; revue R4 rattachée à #57. Pas de nouveau mesureur ni workflow, pas de recalibration sur des unités incompatibles. Les intervalles entre sessions ne sont pas affectés à l'effort actif.

Décision technique candidate : travaux expérimentaux P1 consolidés ; R4 documenté et soumis à revue indépendante/acceptation, pas d'acceptation auto. G0 acquis pour prototype, G1 baseline de travail documentée, G2 faisabilité démontrée dans périmètre candidat, G3/G4 bloqués pour livraison canonique. ST11 PARTIEL, 0/1 critère canonique accepté. #57 reste ouverte et case non cochée. Ne pas répéter les campagnes sans besoin ; lever #105, statuer sur la qualification cible/support, revoir sous D-027 avant intégration. ST12 non démarré par cette revue.
