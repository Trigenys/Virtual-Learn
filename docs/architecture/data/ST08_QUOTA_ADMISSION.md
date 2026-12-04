# ST-08 — Compression et quotas globaux : admission de stockage (prototype)

Rattachement #54, SE-05. Reprise bornée autorisée par la cofondatrice le 2026-12-04 ; ST-06/07 restent ouverts, gates et critères inchangés. ZIP32 référence du laboratoire ; aucun couplage Tholos, moteur ou choix de stack.

## Recherche / RAIDER
- Réutiliser `Limits` et `archive_snapshot` (limites d'entrée/expansion/temps), `LocalCAS` (digest, copie privée, rename) et `TrustedPacks._operation` (writer). Ne pas introduire un deuxième coordinateur.
- [SQLite limits](https://www.sqlite.org/limits.html), [PRAGMA](https://www.sqlite.org/pragma.html), [WAL](https://www.sqlite.org/wal.html) : max_page_count borne le fichier principal, journal_size_limit tronque lors de certaines transitions, ne borne pas le pic WAL. Lecteurs longs et checkpoints comptent ; pas de troncature manuelle du WAL.
- [Python shutil.disk_usage](https://docs.python.org/3/library/shutil.html#shutil.disk_usage) fournit l'espace libre observé, pas une réservation. [fallocate(2)](https://man7.org/linux/man-pages/man2/fallocate.2.html) décrit réservation de plages Linux, non portable telle quelle. Décision : pas de dépendance nouvelle, pas de promesse de réservation physique avant qualification NTFS/Linux.
- RESOURCE_BUDGETS.md propose des budgets de footprint, pas des quotas ratifiés. Aucun nombre de production imposé ici.

## Contrat candidat
Vecteur disjoint de bytes logiques : DB, WAL, journal/SHM, CAS, staging, cache, backups, autres. Une seule portée volume dans ce prototype. Taille entière bornée, pas de bool/float, pas de double comptage. Le futur inventaire doit inclure orphelins et fichiers temporaires, et exclure liens, traversées hors racine et sous-volumes non comptabilisés. Quota global indépendant des plafonds de catégorie. Réserve : free observé >= réserve + croissance non matérialisée déjà accordée + croissance demandée. Tous les contrôles doivent passer ; refus sans mutation ni éviction destructive. Compter une croissance seulement une fois, distinguer matérialisé et réservé.

Plan ZIP conservateur : taille snapshot + manifeste + objets uniques décodés + plus gros objet scratch CAS en staging, plus tous les objets uniques pour croissance CAS (aucun crédit de déduplication physique non vérifié), plus allowances explicites DB/WAL/journal. Surestime volontairement phases non simultanées ; sera affiné après mesure. Le plan ne remplace ni les limites de décompression ni l'autorisation TUF. En cas de disque plein, aucun contournement ou suppression des travaux non remis.

## Preuves et prochain incrément
`storage_quota.py` est une décision pure, non branchée au chemin d'écriture. Sept tests de frontières et refus dans `test_storage_quota.py`, CI SQL existante requise. Pas de mesure exécutée à la création. Ensuite inventaire borné de racines privées et preuve de même volume, raccordement sous writer et contrôle des écritures réelles, couverture backups/cache/DB/WAL, concurrence et crash ; puis comparaison glTF/KTX2/meshopt/Draco avec oracles scientifiques. Pas de quota global effectif ni de validation ST-08, aucun passage ST-09.
