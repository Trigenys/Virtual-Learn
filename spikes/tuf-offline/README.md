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
