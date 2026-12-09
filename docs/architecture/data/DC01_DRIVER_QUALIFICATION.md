# DC-01 — Qualification du driver SQLite natif

Statut : PROTO sur diagnostic natif, 2026-12-03. Refs #44. D-015 et D-027 non remplacés. DC-01 ne sera VALIDÉ qu'après choix commun et preuve dans les artefacts cibles. Aucun package, runtime ou service ajouté.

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

DC-01 PROTO sur diagnostic natif ; bloqué pour qualification finale par D-015, builds cibles et mesures D-012. Préparer DC-02 agnostique sur branche distincte, utiliser ces gates et #60 sans en modifier les fichiers. Les critères ST-06 et l'ordre canonique restent inchangés ; ce travail indépendant de conception n'autorise ni ST-07 ni backend métier. DT-04/06 reprendront les preuves runtime et terrain. Aucun critère coché.

## 8. Découplage rendu/persistance — recherche complémentaire

Le moteur de rendu ne détermine pas intrinsèquement le SGBD. Trois architectures à distinguer :
- Contrat commun + adaptateur natif par stack : mêmes invariants, SQL et fixtures, choix du binding après le POC. Coût de portage à mesurer ; pas deux backends produit permanents.
- Bibliothèque Rust commune avec ABI C : réutilisation possible, mais ajout d'une frontière FFI, gestion de durée de vie et ownership, build x64/IL2CPP, versionnage ABI et tests cross-language.
- Bibliothèque C/C++ commune : interop Unity et Rust/JS via bindings, mais gestion mémoire/erreurs et maintenance d'une couche native à assumer. Pas de FFI maison justifié pour accéder seulement à SQLite.

Unity documente les plugins natifs desktop ; Microsoft recommande de séparer core Rust et glue FFI. McCormack, Sunshine, Aldrich (ICSE 2025, https://arxiv.org/abs/2404.11671) ont détecté 46 comportements indéfinis ou indésirables dans 37 bibliothèques, via exécution conjointe Rust/LLVM. Le mémoire TU Delft 2025 (https://repository.tudelft.nl/record/uuid%3Adffbff9e-6bbc-491a-a00e-8754ce0fdd77) étend la détection via tests par propriétés. Pages et résumés consultés, pas reproduction ni lecture intégrale. Une ABI commune n'est donc pas une économie automatique. Si une mesure démontre son intérêt, isoler glue/core, types taille fixe, ownership explicite, aucune exception/panic à travers ABI, buffers bornés, test de mauvais handles/longueurs et fuzzing des frontières. Sources : https://microsoft.github.io/rust-guidelines/guidelines/ffi/ ; https://docs.unity3d.com/Manual/PluginsForDesktop.html ; https://www.sqlite.org/c3ref/open.html ; https://www.sqlite.org/c3ref/libversion.html.

Recommandation non ratifiée : contrat commun et tests réutilisables en premier ; aucune bibliothèque Rust/C++ produit imposée, aucun sidecar. Une sonde native C sans FFI applicative mesure les capacités du SQLite effectivement lié et réutilise directement l'API upstream. Le choix final et le packaging restent à qualifier, pas besoin de suspendre la conception indépendante.

## 9. Sonde native exécutée

`spikes/sqlite-core/dc01_native_probe.c` : source autonome, base mémoire, zéro DB métier, build C11 via compilateur/headers présents sur l'environnement de travail. Commande :

```sh
cc -std=c11 -Wall -Wextra -Werror spikes/sqlite-core/dc01_native_probe.c $(pkg-config --cflags --libs sqlite3) -o /tmp/dc01_native_probe
/tmp/dc01_native_probe
/tmp/dc01_native_probe wrong
```

2026-12-03 : GCC Debian 14.2.0, SQLite 3.46.1 ; code blob d4701b0ac617602528a52dba5d68fb3662f5ae29 (SHA256 20819e1e7c3900f4370a5f5bc39c619a4817d1a48f17a0e923dab636ae2366e9). Compilation stricte réussie. Neuf contrôles PASS : concordance header/runtime, mode natif RW, FK, defensive, trusted_schema OFF, extensions OFF (configuration), JSON/fenêtre/STRICT, liaison int64/BLOB16, fermeture. Le seuil 3.54.1 échoue ; source ID absent, puis source ID volontairement erroné refusé ; les deux exécutions retournent 2 / NOT_QUALIFIED. Aucun contournement du seuil. Le numéro de version de référence 3.54.1 est confirmé par https://www.sqlite.org/releaselog/3_54_1.html (16 oct. 2026). Un retour 0 ne couvrirait que les capacités locales et l'identité attendue ; provenance du binaire, scan CVE, ABI de l'application, Windows et durabilité restent nécessaires. Ne pas utiliser cette sonde comme attestation de production. Pas de CI ajoutée, ni dépendance de production.

DC-01 : PROTO sur diagnostic natif ; qualification finale ouverte. Ne pas avancer DC-03 avant consolidation de DC-02. Aucun changement de D-015, D-027 ni des gates.

## 10. Réconciliation du candidat natif — 2026-12-09

La proposition #92 (`21b2f6c7`) a porté les contrôles d'identité native et d'ouverture dans Rust/rusqlite, sans choix définitif du moteur. La sonde C historique reste inchangée et NOT_QUALIFIED sur 3.46.1. Ne pas confondre son diagnostic avec le candidat SQLite 3.54.1. Les preuves composées #108 (`929af8d9`, [99 PASS](https://github.com/Trigenys/Virtual-Learn/actions/runs/48255278530)) et #109 (`afa2029f`, [145 PASS](https://github.com/Trigenys/Virtual-Learn/actions/runs/48264180416)) portent sur les bases DB06 A/S/T et les transactions/adaptateurs du laboratoire. Elles ne constituent pas une qualification du binaire distribué ni une preuve de l'absence de vulnérabilités. SR03 reste FAIL ; DT01 #92 a échoué avant régression SQL. Les six gates G1–G6 sont maintenus, avec sélection commune D-027, provenance/SBOM, intégration moteur, qualification matérielle D-012 et revue indépendante encore ouvertes. Statut candidat PROTO uniquement. Les travaux ST et SR de main ne sont pas modifiés par cette réconciliation.
