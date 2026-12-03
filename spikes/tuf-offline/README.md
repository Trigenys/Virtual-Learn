# ST-06 — preuve de concept TUF hors ligne (2 décembre 2026)

**EXPÉRIMENTAL — non qualifié.** Cette preuve de concept est isolée de l'application et de son gestionnaire de packs. Elle n'ajoute aucune dépendance de production. Roadmap canonique [PR #39](https://github.com/Trigenys/Virtual-Learn/pull/39) toujours en revue ; progression ST-06 uniquement, sans changer ses critères.

## Recherche et réutilisation

- [Python-TUF](https://github.com/theupdateframework/python-tuf) (MIT ou Apache-2.0) : implémentation de référence, client Updater avec fetcher injectable, bien adapté aux prototypes Python actuels. Le [correctif GHSA-qp9x-wp8f-qgjj](https://github.com/theupdateframework/python-tuf/security/advisories/GHSA-qp9x-wp8f-qgjj) est inclus à partir de 7.0.0 et particulièrement pertinent pour Windows. Ne pas sélectionner une version antérieure ; vérifier la version maintenue et l'ensemble des dépendances/advisories avant qualification.
- [tuf-js](https://github.com/theupdateframework/tuf-js) (MIT) : client TUF JavaScript maintenu par l'équipe Package Security de GitHub. Candidat si environnement JS/Node retenu ; les versions récentes ont des exigences Node à vérifier. Version locale 3.0.1 déjà incluse dans npm 10.9.2 ; utilisée uniquement pour ce test isolé. Ce n'est ni une recommandation de version de production, ni une absence de CVE démontrée.
- [go-tuf](https://github.com/theupdateframework/go-tuf) : candidat pour composant natif autonome si le POC moteur le justifie ; coût de distribution et maintenance supplémentaires, pas de sidecar décidé. [Spécification TUF](https://theupdateframework.github.io/specification/latest/).
- Interne : MPD §14, LocalCAS, pack_lifecycle.py et vérificateur AppFactory trusted-release existants. Réutiliser le port de confiance et la séparation des clés ; ne pas confondre signature d'une revue de release ou entitlement avec une racine TUF. Une signature détachée seule ne fournit pas les protections de TUF.

Tentative locale d'installation de tuf==7.0.1 et securesystemslib[crypto] dans un venv : pip retourne « No matching distribution found » ; téléchargement direct du wheel officiel 7.0.0 échoué. Aucune version Python-TUF exécutée. Le test utilise la bibliothèque TUF réelle fournie par le npm local, sans téléchargement ni réseau. Aucun paquet d'une source non vérifiée, aucune clé de production.

## Implémentation de la preuve

Le script offline_tuf.test.cjs utilise le véritable Updater et BaseFetcher de tuf-js, et la canonicalisation fournie par sa dépendance officielle. Les clés Ed25519 sont éphémères, générées par node:crypto. Les quatre rôles root, timestamp, snapshot et targets sont séparés ; root exige 2 signatures sur 3. Le bootstrap de confiance est écrit dans un répertoire indépendant des métadonnées importées. Le fetcher lit uniquement une Map de bytes synthétiques, avec des noms exacts et une limite de taille ; il ne déclenche aucune requête réseau. Les métadonnées vérifiées sont persistées dans un répertoire temporaire local de confiance, avec consistent_snapshot. Le test vérifie les octets exacts d'un manifeste candidat, pas une installation effective ni la validité scientifique du contenu. Le code accède à un module interne dist/error.js pour les erreurs de fixture, donc le harnais est spécifique à la version 3.0.1 et ne constitue pas une API runtime.

## Exécution constatée

Linux x86_64, Node v22.16.0, npm 10.9.2, OpenSSL 3.0.16, tuf-js 3.0.1. Commande depuis le dépôt avec ce même environnement :

```sh
TUF_MODULE="$(npm root -g)/npm/node_modules/tuf-js" node --test spikes/tuf-offline/offline_tuf.test.cjs
```

**14/14 réussis**, 0 échec, 0 ignoré ; durée de suite 367.649 ms (pas benchmark cible). Blob Git du fichier exécuté et relu : `9023756b4fef02ba1ee817e65675f93e7add56c0`.
1. Racine distincte et metadata signées vérifient les octets exacts.
2. Cible modifiée rejetée.
3. Mauvais signataire targets rejeté.
4. Timestamp expiré rejeté.
5. Targets expiré rejeté.
6. Snapshot mélangé avec une autre version rejeté.
7. Rollback metadata rejeté après validation v2 avec cache persistant.
8. Rotation root valide, seuils ancien et nouveau respectés.
9. Rotation sans seuil ancien rejetée.
10. Rotation sans seuil nouveau rejetée.
11. Cible inconnue non autorisée.
12. Snapshot absent sur le média : échec fermé.
13. Téléchargement d'une cible correcte via le fetcher local.
14. Téléchargement d'une cible corrompue rejeté.

Suite SQL 178/178 antérieure rapportée dans MPD §14, **non rejouée aujourd'hui** ; ne pas annoncer une suite unique de 192 tests exécutés. Pas de CI déclenchée volontairement, pas de déploiement ni de dépenses.

## Gate ST-06 restant

- Reproduire les tests sur version maintenue, dépendances épinglées avec intégrité, SBOM et revue CVE/licences. Vérifier les plateformes cibles, performances et API stables.
- Construire un adaptateur runtime de confiance selon la stack ratifiée, brancher à la vérification de pack existante sans contournement, authentifier chaque manifeste de la fermeture transitive par sa propre cible TUF exacte (pas uniquement le parent), vérifier octets et digests CAS avant activation. Le harnais ne branche pas pack_lifecycle.py, ne signe ni ne valide les dépendances réelles ou les assets 3D.
- Politique de racines et clés hors dépôt, rôle/rotation/révocation, temps fiable (horloge reculée, absence de temps de confiance), protection ACL/persistance durable des metadata, restauration de cache antérieur, panne et stockage borné. Pas de garantie anti-rollback après restauration du répertoire de confiance ou modification d'horloge. L'expiration est testée avec l'horloge de la machine, pas une source d'heure fiable. Aucun vrai support USB, archive hostile ni test Windows.
- Expiration de nouvelles métadonnées doit bloquer une nouvelle installation non vérifiable. Continuité de travail avec un pack déjà autorisé : politique séparée, à ratifier, ne pas supprimer les travaux des élèves. Ne pas désactiver les contrôles TUF pour le mode hors ligne.
- Garder ST-06 PARTIEL ; poursuivre l'intégration réelle avant de passer à ST-07. PR #39 attend toujours revue, aucune fusion implicite. Les 34 critères et 12 sous-jalons restent identiques.


## ST-06 — intégration du gestionnaire de packs (2026-12-02, incrément suivant)
Le précédent POC isolé est conservé ; **le branchement au gestionnaire existant est désormais expérimenté de bout en bout**, sans choisir la stack finale. Recherche complémentaire : npm présente tuf-js 6.0.0 comme latest (https://www.npmjs.com/package/tuf-js?activeTab=versions), Python-TUF 7.0.1 apparaît dans les releases officielles (https://github.com/theupdateframework/python-tuf/releases). Installer/qualifier une version maintenue reste bloqué localement : DNS du registre npm et de GitHub indisponible (curl et git ls-remote échouent). Aucun package téléchargé, aucune absence de CVE affirmée. Le test utilise toujours tuf-js 3.0.1 livré avec npm ; aucune nouvelle dépendance runtime décidée. Réutilisation des ports existants, aucune autre cryptographie TUF maison.

### Branchement réalisé
- trust_session.cjs : session du vrai client TUF avec un refresh, vérification individuelle par cible immuable manifests/<sha256>.json de tous les manifests proposés via leur flux exact. Métadonnées fournies en Map bornée (64 noms allowlist, 256 Kio par objet, agrégat 8 Mio, max 257 manifests, requête CLI 12 Mio) ; jamais de conversion de noms en chemin arbitraire ni fallback réseau. Métadonnées racine amorcées séparément par opérateur de confiance, cache préexistant, racine absente => échec, aucune délégation prévue dans ce prototype. Le module interne d'erreur reste spécifique à la version testée.
- trusted_pack_session.py : TrustSession lance le vérificateur sélectionné via chemin de configuration de confiance, timeout 30s, réponse exacte sur tous les digests ; TrustedPacks récupère la fermeture des dépendances déjà installées depuis SQLite et vérifie tous les manifests dans un seul snapshot avant de déléguer au Packs.stage/activate existant. Celui-ci vérifie encore hashes, conflits de versions, assets CAS et transactions. Aucune autorisation persistée ou transférée à une autre opération ; vérification renouvelée pour activation, y compris si déjà active. Le callback historique de Packs reste disponible aux anciennes fixtures ; ne pas utiliser Packs directement comme entrée de production. La frontière IPC n'est pas un mécanisme d'authentification d'un processus hostile : binaire/script/cache/db/CAS privés et writer de confiance sont prérequis. Pas de sidecar permanent ni de nouveau service réseau.
- Trust cache : root.json et trust-clock.json préprovisionnés ; contrôle des fichiers réguliers et bornes, verrou mkdir de la session, contrôle du recul de l'horloge OS par high-water mark local, écriture fichier temporaire fsync puis rename. Échec fermé si état absent ou verrou occupé. Une avance erronée de l'horloge peut bloquer les mises à jour jusqu'à correction autorisée. Pas de source de temps fiable, anti-rollback matériel, protection contre restauration coordonnée d'un ancien cache/clock, fsync des répertoires, verrou d'installation global entre la fin de vérification et l'activation, ACL Windows/NTFS ou procédure de récupération d'un lock orphelin après kill. Concurrence de plusieurs writers non autorisée ; un verrou de cache ne suffit pas à prouver l'isolation de toute l'installation. Pas de prétention de sécurité de production.

### Preuves effectivement exécutées
Linux, Node 22.16.0, npm 10.9.2, OpenSSL 3.0.16, Python 3.13.5, SQLite 3.46.1, tuf-js 3.0.1.
```sh
TUF_MODULE="$(npm root -g)/npm/node_modules/tuf-js" node --test spikes/tuf-offline/test_trust_session.cjs
```
**14/14**, 0 échec/0 skip, 3244 ms pour la suite locale (pas benchmark). 13 tests trust : vérification du lot, dépendance transitive non autorisée, bytes modifiés, rollback metadata, expiration, horloge reculée/état absent, root absent même fourni par média, verrou second writer, nom traversant, doublon/oversize, retrait d'une dépendance dans snapshot v2. 14e test = intégration Python/Node avec réels modules pack_lifecycle.py et local_cas.py, DDL content_releases + 013/014, CAS physique en répertoire temporaire et base SQLite fichier ; stage de trois packs, dépendances exactes, idempotence/dédup, rollback activation injecté, CAS corrompu => activation rejetée, activation normale, retrait du manifeste feuille => nouvelle activation rejetée, ancien snapshot rejeté et FK/integrity_check OK. Le pack déjà actif est conservé, politique de révocation d'usage en cours non décidée.
Environnement restauré sans checkout local complet ; sources pack_lifecycle.py (86b3a832ef2667c80bd0bd44c290a01c99e808b3), local_cas.py (7aae41ec7836157704863bba315adc5281c63f86), 013 (e1a12d44fe1adbee969b65b1233b7af014ce8777), 014 (d0d4cdc155171237cb137c00e44e98117d3d00c7) reconstituées depuis GitHub et parité des blobs confirmée. Pour 001, seul le DDL content_releases exact est chargé ; exchange_spike.py local contient les fonctions decode/transaction recopiées telles que consultées, mais pas le fichier entier. La commande sur checkout complet utilisera les modules réels. **Pas de suite SQL globale rejouée, ni de retest de l'ancien POC 14/14 aujourd'hui dans cette intervention.** Les quatre nouveaux fichiers ont une parité Git exacte : trust_session.cjs 72de89b9996400426dac1dc12e3c03602c156015 ; trusted_pack_session.py 1bbec49cb2de3e9a85e76acc06bf69ae71bd2e35 ; integration_pack.py 27c2ed3e7fa56b70bd26f1e4e0aed670d8474070 ; test_trust_session.cjs 28b9cc2183a87fad953f83dbedcf47a4a18a7233.

### État du jalon
ST-06 PARTIEL, prototype d'intégration désormais réalisé, bloqueurs précis (1) accès à un registre/runner permettant installation de version maintenue et verrouillage/SBOM/CVE, (2) stack/driver et matériel/OS cible pour adoption, (3) politique de bootstrap, temps de confiance, clés/restore et verrou de writer global, tests et revue. Aucun besoin de refaire la comparaison des bibliothèques ni l'intégration de fixture. Réexécuter sur checkout complet et version maintenue, corriger l'adaptateur version-spécifique si nécessaire. PR #39 non fusionnée, D-027 reste applicable. Les travaux ST-07 indépendants peuvent être préparés seulement si séquencement explicitement autorisé avec ST-06 restant ouvert ; aucune qualification ni dérogation automatique. Aucun nouvel ID de jalon, clé réelle, dépendance payante, CI ou déploiement.


## CI migration — 2026-12-02
Run 46846958341: npm installation of 6.0.0 succeeded, 178/178 SQL tests passed on Linux and Windows, TUF failed at BaseFetcher because Node Readable has no getReader; audit also failed (exact advisory not yet inspected). Upstream switched to native fetch in 5.0.0; the tagged 6.0.3 source declares WHATWG ReadableStream for BaseFetcher.fetch, while TargetFile.verify still takes a Node Readable. Adapt only the two offline fetchers via Readable.toWeb; do not change target hash verification, fail-closed behavior or offline allowlists. Candidate pinned to 6.0.3 (released 2026-11-19; includes models 5.0.3, updated minimatch and earlier metadata validation fixes). Sources: https://github.com/theupdateframework/tuf-js/blob/tuf-js%406.0.3/packages/client/src/fetcher.ts ; https://github.com/theupdateframework/tuf-js/blob/tuf-js%406.0.3/packages/models/src/file.ts ; https://github.com/theupdateframework/tuf-js/releases/tag/tuf-js%406.0.3 ; https://nodejs.org/api/stream.html . Audit now prints the JSON report without swallowing its exit code. Qualification pending CI; no production dependency or milestone validation implied.


## ST-06 — locked dependencies and trust resilience (2026-12-02)
CI run https://github.com/Trigenys/Virtual-Learn/actions/runs/46850960312 succeeded: 178 SQL + 28 TUF tests per OS, npm audit zero on both, wall clock 48s. The two retained artifacts had byte-identical package manifests and lockfile SHA256 299189730ec7187591c760745a8b2e2b5f49886c535486dbaf9c1c670137f3de. Preserve the exact experimental lock and use npm ci; generate CycloneDX SBOM with native npm sbom (https://docs.npmjs.com/cli/commands/npm-sbom/), no third-party generator dependency. New CI evidence pending.
Trust hardening: separately provisioned sibling receipt binds exact cached root/timestamp/snapshot/targets bytes; verify before refresh, fsync files and POSIX directory, atomic receipt replacement after successful TUF refresh even if requested manifest later fails. Missing/changed receipt, partial restore or interrupted refresh changing files => fail closed; no automatic rollback, reseal or stale lock breaking. Recovery requires trusted operator to restore exact last accepted files matching the independently retained receipt; otherwise halt and use an approved new trust bootstrap procedure. Receipt is not a signature or an external monotonic anchor: restoring both receipt and cache/clock can still roll back, malicious writer/ACL, Windows directory durability, trusted time, key policy, actual power loss, native stack and hardware remain open. No deletion of active packs or student data. Cooperative locks across canonical SQLite file, CAS root and trust cache cover complete TrustedPacks stage/activate call, including verification and commit. Direct legacy Packs/CAS writers are not mediated; all future import/GC/recovery entry points must honor the same lock. No automatic orphan recovery. New negative tests for receipt, partial restore, missing metadata and separate-process DB contention; no production qualification until CI and remaining gates.


## ST-06 closure candidate — recovery and trust boundary
See [TRUST_AND_RECOVERY_POLICY.md](TRUST_AND_RECOVERY_POLICY.md). Receipt schema v2 atomically binds metadata digests and clock floor; obsolete separate clock file is not consulted. Legacy experimental receipt v1 is deliberately rejected, no automatic migration or trust reset. Restore primitive requires externally retained current receipt SHA256, validates complete bounded backup before writes, refuses root replacement and active verifier, never reseals. Runtime remains dependent on trusted OS time and private paths; external freshness anchor is required for coordinated rollback protection, not supplied by this prototype. Real process-kill orphan test added, operator-only maintenance procedure. CI pending; no production keys/ACL/physical qualification or stack ratification. No milestone changes.


## ST-06 — ancrage normal, récupération de writer et médiation (2026-12-02)
Réutilisation SQLite intégrée Node/Python, aucun package ajouté. Autorité SQLite distincte du cache, préprovisionnée, mise à jour conditionnelle du digest avant chaque nouveau receipt ; échec fermé en cas de mismatch ou d'interruption. Tests nouveaux : restauration coordonnée du cache+receipt dans le flux normal, autorité absente, commit interrompu simulé. Writer : garde transactionnelle SQLite + marqueur, récupération privilégiée documentée/auditée, refus si writer actif ou marqueur de vérificateur présent. Protection de la connexion SQL gérée et CAS lié, test de mutation directe refusée. Pas de garantie sur accès hors processus ni rollback de l'autorité elle-même ; ancre indépendante et temps fiable de production restent à qualifier. Politique clé/horloge non ratifiée, matériel réel non disponible. CI à confirmer.

ACL/path qualification: reject regular-file hardlinks, symlink/reparse objects and junction directories at CAS entry points, reject linked trust metadata. Windows-only CI executes actual NTFS junction rejection and isolated DACL creation, inheritance and unauthorized-principal detection. No assertion of effective permissions under school pupil identities, hostile same-identity writers, or physical power loss. Microsoft icacls/ACL semantics: https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/icacls ; Python lstat reparse attributes: https://docs.python.org/3.13/library/os.html . CI pending.


## ST-06 — récupération du vérificateur Node et orientation hybride
Accord cofondatrice sur le principe hybride, ratification commune restante. Garde SQLite persistante Node pour opérations normales et maintenance, récupération privilégiée journalisée après contrôle de l'ancre et des métadonnées, wrapper Python acquiert toutes les gardes parent, marqueur laissé si échec. Nouveaux tests kill réel du vérificateur, refus du vivant, échec d'audit, état corrompu. Voir politique et protocole lab ; CI pending. Pas de déploiement, TPM ou autorité distante prétendus opérationnels.

## ST-06 — lab preflight and parent/child interruption
CI ciblée réutilisée. Test réel de mort du parent Python puis du vérificateur Node, refus de récupération durant vie enfant, wrapper de maintenance et reprise TUF. Smoke QEMU bloc synthétique uniquement, pas de guest Windows ; disponibilité consignée dans lab-preflight.json. Aucun coût de VM ni changement de lockfile. Qualification CI à confirmer.

## ST-06 — Cryptographic State Binding / NV Extend candidate
See QUALIFICATION_LAB.md. New isolated receipt/SQLite PREPARED protocol and real NV_EXTEND test with exact signed metadata previously accepted by tuf-js. The existing verifier remains unchanged; no automatic TPM adoption. Model/fault injection and real tool evidence pending. Remaining: integration of verification into isolated candidate cache, production authorization policy/attestation, independent authority, trusted time, native Windows and physical target. No new milestone.
