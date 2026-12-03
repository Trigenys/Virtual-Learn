# DC-01 — Qualification du driver SQLite natif

Statut : DOC proposé, 2026-12-03. Refs #44. D-015 et D-027 non remplacés. DC-01 ne sera VALIDÉ qu'après choix commun et preuve dans les artefacts cibles. Aucun package, runtime ou service ajouté.

## 1. Reuse-first / hypothèses

- Adopt : architecture données V3 (SQLite embarqué candidat, une DB locale par installation, aucun fichier DB sur LAN), budgets E2E et SEC-04/12. Le runner DB-06 (#60), les index/benchmarks (#64) et le spike #37 restent sous responsabilité de leurs contributeurs ; ne pas copier leurs fichiers. Profils A/S/T et migrations restent ceux du contrat existant.
- Adopt : [TEOS database-migration-data-integrity](https://github.com/Trigenys/trigenys-engineering-os/blob/main/skills/database-migration-data-integrity/SKILL.md), [AppFactory component-watch](https://github.com/Trigenys/appfactory/blob/main/docs/security-component-watch.md) et inventaire SR-03 (#63). L'inventaire déclaré et le SBOM doivent inclure le binding et la bibliothèque native effectivement distribuée, pas seulement le package de haut niveau.
- Learn : utiliser les bindings éprouvés plutôt qu'un FFI maison ; réutiliser fixtures et contrat de persistance. Aucun service distant, DB secondaire ou coût récurrent.
- D-012 : Windows 10 x64, 4 Go, double cœur, HDD possible, 30 FPS. Vérifier édition/build/ESU et support effectif de la chaîne de packaging, pas seulement présence d'un binaire x64. Linux x64 pour headless/CI si supporté ; Android hors POC (D-029). Les licences et coûts de distribution doivent être confirmés dans le lockfile et les notices exactes, ainsi que les conditions de l'éditeur du moteur. Les bibliothèques ouvertes ne garantissent pas un coût total nul.

## 2. Seuil de sécurité et provenance

SQLite upstream 3.54.1 (2026-10-16) est la version de référence observée le 2026-12-03 ; le seuil candidat >=3.54.1 reprend #62/SR-03, pas une règle universelle de sécurité. WAL-reset est corrigé en 3.51.3 et suivants et backporté en 3.50.7/3.44.6 ; cela ne corrige pas nécessairement les autres avis. Aucun ancien backport n'est accepté par simple comparaison de chaînes. Une dérogation exigerait preuve de correctifs de tous avis applicables et approbation commune. Avant livraison, reconsulter upstream, OSV/NVD, les avis du binding, du runtime et de l'OS. Ne pas assimiler version >= seuil à absence de CVE.

Collecter dans le processus distribué (pas CLI système ni package.json seul) : version du runtime et binding, sqlite_version(), sqlite_source_id(), PRAGMA compile_options, ABI/arch, origine et SHA-256 du binaire ou de l'artefact statiquement lié, lockfile, SBOM et scan daté. Comparer à une identité approuvée de build ; empêcher fallback silencieux vers une DLL système/ancienne ou un chemin contrôlé par l'utilisateur. L'identité déclarée par SQL ne remplace pas la vérification de provenance. Si contrôle indisponible/écart inexpliqué, bloquer l'ouverture en écriture des données métier, proposer diagnostic/reprise sans modifier la DB. Ne pas effacer les travaux.

## 3. Matrice de présélection (pas de scores inventés)

| Famille / candidat | Atouts | Risque / preuve obligatoire | Licence / coût à vérifier | Position |
|---|---|---|---|---|
| Babylon.js + Tauri, Rust rusqlite (bundled) | Binding natif dans le backend Rust, SQLite contrôlable au build, API SQL-first | Vérifier libsqlite3-sys réellement résolu, Windows x64 et WebView2 offline, thread dédié, IPC typé, pas de SQL exposé au renderer | MIT pour rusqlite/libsqlite3-sys ; notices des features et wrapper | À comparer si Tauri retenu |
| Tauri SQL / SQLx | Plugin maintenu, intégration SQLite existante | Pool et privilèges du frontend : préférer commandes métier narrow ; contrôler version native, affinité transaction/connexion, pas de permissions SQL génériques. Vérifier ABI et licence du lockfile | MIT/Apache selon composant à confirmer | Alternative si invariants démontrés |
| Babylon.js + Electron, better-sqlite3 | SQL-first, worker threads, API sync simple | ABI Electron, rebuild/prebuild exact, empreinte du module natif, process principal ou worker isolé, IPC borné, mémoire réelle de la process-tree | MIT ; runtime Chromium/Node et packaging | À comparer si Electron retenu |
| Node:sqlite (Node 24) | Pas d'addon supplémentaire, DatabaseSync, intégré au runtime | API release candidate sur 24.22.1 ; contrôler version SQLite intégrée, runtime exact réellement embarqué, worker hors UI. Ne pas présumer disponible dans Electron | Licence runtime Node et notices tierces | Alternative si runtime compatible |
| Unity/C#, Microsoft.Data.Sqlite + SQLitePCLRaw | SQL-first, choix du bundle natif ; possible mapping léger Dapper | Compatibilité réelle Unity/Mono ou IL2CPP/AOT et stripping, DLL Windows x64, initialisation native, aucune garantie à partir de compatibilité .NET seule ; async ADO.NET est synchrone | Licences MIT des projets à confirmer pour versions/bundles ; conditions Unity séparées | À comparer si Unity retenu |
| Python sqlite3 | Déjà présent dans les spikes, référence de comportement | Version dépend du build Python/OS, pas un choix de runtime produit. Ne pas ajouter un sidecar Python | PSF + notices SQLite | Oracle de test seulement |

SQLite WASM/OPFS, SQLCipher ou un serveur DB ne sont pas des alternatives transparentes : exigences de durabilité, chiffrement, VFS et coût distincts. SQLCipher à évaluer sous SR-01 après threat model ; aucune crypto maison. SQLite natif en domaine public ; vérifier obligations des distributions et bundles.

## 4. Gates éliminatoires communs à D-015 / DT-04

- G1 provenance/version : identité native, provenance et vulnérabilités évaluées sur chaque artefact installé. Aucun résultat de scan inventé. Tester mismatch de version/source ID/binaire et refus d'écriture sans ouverture de base réelle.
- G2 capacité : paramètres SQL liés (BLOB16 UUID, UTF-8/BLOB, entiers 64 bits sans conversion JS en double non sûre), contraintes FK par connexion, STRICT, JSON, CTE/fenêtres, UPSERT, erreurs natives distinctes, backup cohérent et migrations #60. Tester données synthétiques et transactions d'échec ; vérifier schema/pragma avec les vrais profils après intégration #37/#60.
- G3 sécurité : extension dynamique interdite par défaut (y compris SQL load_extension), trusted_schema=OFF et defensive mode si disponibles et compatibles ; tester rejet et compatibilité triggers/vues avant promotion. Paramétrer valeurs, allowlist identifiants ; aucun SQL brut depuis UI, pack, réseau ou SchoolOS. ACL, chemin privé, pas de base partagée LAN ; vérifier permissions et protection contre substitution. Pas de déduction de chiffrement depuis SQLite.
- G4 fonctionnement : connexion writer hors rendu, lecteurs courts, BEGIN IMMEDIATE pour commandes qui écrivent, busy_timeout borné, erreurs BUSY/BUSY_SNAPSHOT/LOCKED distinctes, retry transaction entier seulement si autorisé (DC-03/04). WAL et synchronous FULL selon politique d'installation #60 ; ne pas basculer automatiquement le journal. Readback par connexion ; PRAGMA ignoré/inconnu = échec. Pas d'ACK avant commit.
- G5 packaging : installer hors ligne sur Windows x64 cible, démarrer sans SDK/outils développeur, tester actualisation et rollback sans downgrade DB. Mesurer sur PC cible D-012 et Linux CI (si applicable). Conserver rapports anonymisés, version OS/build, CPU/RAM/disque, tailles, RSS/working set process-tree, p95/p99, frame pacing et échecs. >=3 essais identiques avec dataset/fixtures communs. Cibles E2E existantes, non nouvelles.
- G6 acceptation : aucun gate obligatoire rouge ou inconnu ; approbation D-027. Les compromis performance/coût ne compensent pas une faille de sécurité. Si plusieurs passent, comparer effort de maintenance, support sur parc réel, taille et ressources mesurées, cohérence D-015. Ne choisir aucun moteur sur ce document.

## 5. Diagnostic réellement exécuté (environnement local de travail)

Commande reproductible, stdlib, base mémoire uniquement, aucune dépendance :

```sh
python -c "import sqlite3,sys,platform; print(sys.version.split()[0],platform.system(),platform.machine()); c=sqlite3.connect(':memory:'); print(c.execute('select sqlite_version(),sqlite_source_id()').fetchone()); print([x[0] for x in c.execute('pragma compile_options') if x[0].startswith(('THREADSAFE','OMIT_','ENABLE_LOAD_EXTENSION'))]); print(c.execute(\"select json_valid('{}'), row_number() over ()\").fetchone()); c.execute('create table t(id integer primary key) strict'); print('STRICT OK'); c.close()"
```

Exécution 2026-12-03 : Python 3.13.5 Linux x86_64 ; SQLite 3.46.1 ; source ID 2024-08-13 09:16:08 c9c2ab54ba1f5f46360f1b4f35d849cd3f080e6fc2b6c60e91b16c63f69aalt1 ; options sélectionnées ENABLE_LOAD_EXTENSION, THREADSAFE=1 ; JSON et fenêtre (1,1) ; STRICT OK. Diagnostic fonctionnel seulement. G1 non satisfait (version inférieure au seuil, aucun dossier de backport) ; présence de l'option ENABLE_LOAD_EXTENSION ne prouve pas que l'extension est autorisée à l'exécution. Le test ne qualifie ni binding futur ni WAL, Windows, packaging ou performances. Aucune ouverture d'une DB métier. Pas de CI factice.

## 6. Sources primaires consultées le 2026-12-03

- SQLite : https://sqlite.org/wal.html ; https://www3.sqlite.org/releaselog/3_54_1.html ; https://www.sqlite.org/pragma.html ; https://www.sqlite.org/compile.html ; https://sqlite.org/c3ref/c_dbconfig_defensive.html
- Rust : https://docs.rs/crate/rusqlite/latest ; https://github.com/tauri-apps/plugins-workspace/blob/v2/plugins/sql/README.md
- Node : https://nodejs.org/download/release/v24.22.1/docs/api/sqlite.html ; https://github.com/WiseLibs/better-sqlite3 ; https://www.electronjs.org/docs/latest/tutorial/using-native-node-modules
- .NET : https://learn.microsoft.com/en-us/dotnet/standard/data/sqlite/custom-versions ; https://learn.microsoft.com/en-us/dotnet/standard/data/sqlite/async

## 7. Suite

DC-01 DOC (proposé) ; bloqué pour qualification finale par D-015, builds cibles et mesures D-012. Préparer DC-02 agnostique sur branche distincte, utiliser ces gates et #60 sans en modifier les fichiers. Les critères ST-06 et l'ordre canonique restent inchangés ; ce travail indépendant de conception n'autorise ni ST-07 ni backend métier. DT-04/06 reprendront les preuves runtime et terrain. Aucun critère coché.
